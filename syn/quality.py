"""Компактная матричная оценка локальной моделью с привязкой причин к цитатам."""
import logging
import re

from .structured import array, record


def assess_local(llm, batch, criteria, context):
    sources = {row["id"]: row for row in batch}
    code_to_status = {"P": "pass", "Q": "question", "D": "defect", "A": "na", "U": "unsupported"}
    cells = {
        (rid, criterion): {
            "id": rid,
            "criterion": criterion,
            "status": "unsupported",
            "reason": "Оценка не получена.",
        }
        for rid in sources for criterion in criteria
    }
    valid_issues = set()

    def request(rows, attempt=0):
        ids = [row["id"] for row in rows]
        subset = {row["id"]: row for row in rows}
        compact_row = record({
            "id": {"type": "string", "enum": ids},
            "status_codes": {"type": "string", "minLength": len(criteria), "maxLength": len(criteria)},
        })
        issue = record({
            "id": {"type": "string", "enum": ids},
            "criterion": {"type": "string", "enum": criteria},
            "status": {"type": "string", "enum": ["question", "defect"]},
            "reason": {"type": "string"},
        })
        schema = record({
            "assessments": {"type": "array", "items": compact_row, "maxItems": len(ids)},
            "issues": {"type": "array", "items": issue, "maxItems": min(12, len(ids) * len(criteria))},
        })
        try:
            response = llm.ask(
                "Оцени каждый пункт ТЗ по всем критериям. Верни status_codes: ровно "
                "по одному символу на критерий в данном порядке: P=соответствует, "
                "Q=уточнить, D=дефект, A=не применимо, U=нет надёжного вывода. "
                "Проверь все критерии, включая необходимость, реализуемость и корректность, "
                "используя только пункт и контекст документа. Код P допустим только при "
                "конкретном текстовом основании; не используй общие фразы вроде «всё чётко» "
                "или «конфликтов нет». Без явной цели не ставь P по необходимости и корректности; "
                "без ограничений — по реализуемости; без сравнимого правила — по согласованности. "
                "Если вывод нельзя обосновать по документу, ставь U и назови недостающие сведения в reason; не пропускай "
                "критерий. Добавь issues только для Q/D с краткой причиной, подтверждаемой "
                "цитатой. Не додумывай отсутствующие сведения. Ответ по-русски.",
                {
                    "criteria_in_order": criteria,
                    "requirements": {rid: row["quote"] for rid, row in subset.items()},
                    "context": [block["text"] for block in context],
                },
                schema=schema,
                max_tokens=min(2200, max(1400, len(ids) * 140)),
            )
        except Exception:
            logging.warning("Matrix assessment request failed for %s", ids, exc_info=True)
            response = {}

        received = set()
        assessments = response.get("assessments", []) if isinstance(response, dict) else []
        issues = response.get("issues", []) if isinstance(response, dict) else []
        if not isinstance(assessments, list):
            assessments = []
        if not isinstance(issues, list):
            issues = []
        for row in assessments:
            if not isinstance(row, dict):
                continue
            rid, codes = row.get("id"), row.get("status_codes")
            if rid not in subset or not isinstance(codes, str) or len(codes) != len(criteria):
                continue
            if any(code not in code_to_status for code in codes):
                continue
            received.add(rid)
            for criterion, code in zip(criteria, codes):
                status = code_to_status[code]
                reason = (
                    f"Модель не выявила проблемы по критерию «{criterion}»." if status == "pass"
                    else "Критерий неприменим к этому требованию." if status == "na"
                    else "В документе не указана цель или обоснование требования." if status == "unsupported" and criterion == "необходимость"
                    else "Не указаны ограничения среды или ресурсов для проверки выполнимости." if status == "unsupported" and criterion == "реализуемость"
                    else "В тексте и контексте документа недостаточно данных для надёжного вывода." if status == "unsupported"
                    else "Надёжный вывод не получен."
                )
                cells[(rid, criterion)].update(status=status, reason=reason, basis="model")

        for item in issues:
            if not isinstance(item, dict):
                continue
            rid, criterion = item.get("id"), item.get("criterion")
            key = (rid, criterion)
            if key not in cells or item.get("status") != cells[key]["status"] or not isinstance(item.get("reason"), str):
                continue
            reason = item["reason"].strip()
            words = set(re.findall(r"[а-яё]{4,}", reason.casefold()))
            quote_words = set(re.findall(r"[а-яё]{4,}", subset[rid]["quote"].casefold()))
            if len(words) >= 2 and words.intersection(quote_words):
                cells[key]["reason"] = reason
                cells[key]["evidence_quote"] = subset[rid]["quote"]
                valid_issues.add(key)
            else:
                cells[key].update(status="unsupported", reason="Причину нельзя связать с исходной формулировкой.")

        missing = [row for row in rows if row["id"] not in received]
        if missing:
            if len(missing) > 1:
                middle = len(missing) // 2
                request(missing[:middle], attempt + 1)
                request(missing[middle:], attempt + 1)
            elif attempt < 2:
                request(missing, attempt + 1)
            else:
                rid = missing[0]["id"]
                logging.warning("Leaving requirement %s unassessed after retries", rid)
                for criterion in criteria:
                    cells[(rid, criterion)].update(
                        status="unsupported",
                        reason="Модель не смогла надёжно оценить этот пункт после повторных попыток; нужна ручная проверка.",
                    )

    request(batch)

    for (rid, criterion), cell in cells.items():
        if cell["status"] in {"question", "defect"} and (rid, criterion) not in valid_issues:
            cell.update(status="unsupported", reason="Причину нельзя связать с исходной формулировкой.")
        if cell["status"] in {"pass", "question", "defect"}:
            cell.setdefault("evidence_quote", sources[rid]["quote"])
    return list(cells.values())
