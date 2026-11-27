"""Второе чтение исходных фрагментов и уточнение последствий для заказчика."""


import re
from .state_review import state_comparisons
from .structured import ask_object, review_schema


def grounded_reason(reason, rows):
    # Require at least one substantive source term from each referenced fragment.
    words = set(re.findall(r"[а-яёa-z]{4,}", reason.casefold()))
    return len(words) >= 5 and all(
        words.intersection(re.findall(r"[а-яёa-z]{4,}", r["quote"].casefold()))
        for r in rows
    )


def verify(findings, requirements, llm, blocks=None, progress=None):
    progress = progress or (lambda completed, total: None)
    assessed, reviewed = state_comparisons(requirements, blocks)
    findings = [f for f in findings if frozenset(f["ids"]) not in assessed]
    batches = list(range(0, len(findings), 6))
    for batch_index, start in enumerate(batches, 1):
        batch = findings[start : start + 6]
        for attempt in range(2):
            try:
                reviewed.extend(verify_batch(batch, requirements, llm))
                progress(batch_index, len(batches))
                break
            except (ValueError, TypeError, KeyError) as error:
                if attempt:
                    reviewed.extend(
                        {**f, "verdict": "unsupported", "review_error": str(error)}
                        for f in batch
                    )
                    progress(batch_index, len(batches))
    return reviewed


def verify_batch(findings, requirements, llm):
    lookup = {r["id"]: r for r in requirements}
    reviewed = []
    for start in range(0, len(findings), 6):
        batch = findings[start : start + 6]
        tasks = [
            dict(index=n, finding=f, sources=[lookup[i] for i in f["ids"]])
            for n, f in enumerate(batch)
        ]
        prompt = (
            "Перепроверь каждое замечание по цитатам, значениям, условиям и исключениям. "
            "Для противоречия объясни, в какой общей ситуации какие конкретные действия несовместимы. "
            "Разные события или непересекающиеся условия сами по себе совместимы. "
            "Для supported верни anchors — по каждому ID один объект с id, condition и action. "
            "condition и action должны быть дословными подстроками этой цитаты. При отсутствии явного условия верни пустую строку. "
            "Учитывай весь контекст документа. Отвергни замечание, если цитаты его не поддерживают. "
            "Если возможны разные трактовки, спроси заказчика. Все поля reason, question, steps и options "
            "сформулируй только по-русски. Верни JSON "
            '{"reviews":[{"index":0,"verdict":"supported|uncertain|reject","reason":"обоснование",'
            '"question":"конкретный вопрос","steps":["условие","событие","наблюдаемая проблема"],'
            '"options":["вариант и последствия","другой вариант и последствия"]}]}. '
            "Для неприменимого сценария верни пустой список. Не придумывай факты."
        )
        used_ids = {rid for task in tasks for rid in task["finding"]["ids"]}
        context = [
            {"id": row["id"], "section": row.get("section", ""),
             "summary": (row.get("summary") or row["quote"])[:160]}
            for row in requirements if row["id"] not in used_ids
        ]
        payload = {"tasks": tasks, "other_requirements": context}
        schema = review_schema(len(tasks), lookup)
        if getattr(llm, "supports_json_schema", False):
            answer = llm.ask(prompt, payload, schema=schema, max_tokens=1500)
        else:
            answer = ask_object(llm, prompt, payload, schema)
        items = answer.get("reviews")
        if not isinstance(items, list) or len(items) != len(tasks):
            raise ValueError("Вторая проверка вернула неполный ответ")
        seen = set()
        for item in items:
            n = item["index"]
            if (
                type(n) != int
                or not 0 <= n < len(batch)
                or n in seen
                or item["verdict"] not in ("supported", "uncertain", "reject")
            ):
                raise ValueError("Некорректная ссылка второй проверки")
            seen.add(n)
            if item["verdict"] == "reject":
                continue
            if not item.get("question"):
                item["question"] = batch[n]["question"]
            for key in ("reason", "question"):
                if not isinstance(item.get(key), str) or not item[key].strip():
                    raise ValueError("Отсутствует обоснование второй проверки")
            for key in ("steps", "options"):
                if not isinstance(item.get(key), list) or not all(
                    isinstance(x, str) for x in item[key]
                ):
                    raise ValueError("Некорректная структура сценария")
            if item["verdict"] == "supported":
                sources = {row["id"]: row for row in tasks[n]["sources"]}
                anchors = item.get("anchors")
                valid = isinstance(anchors, list) and len(anchors) == len(sources)
                checked = {}
                for anchor in anchors if valid else ():
                    if not isinstance(anchor, dict) or not isinstance(anchor.get("id"), str):
                        break
                    rid = anchor["id"]
                    condition, action = anchor.get("condition"), anchor.get("action")
                    if (rid not in sources or not isinstance(condition, str)
                            or not isinstance(action, str) or not action.strip()
                            or condition not in sources[rid]["quote"] or action not in sources[rid]["quote"]):
                        break
                    checked[rid] = dict(id=rid, condition=condition, action=action)
                if checked.keys() != sources.keys() or not grounded_reason(item["reason"], sources.values()):
                    item.update(verdict="unsupported", steps=[], options=[])
                else:
                    item["anchors"] = list(checked.values())
                    conditions = {" ".join(a["condition"].casefold().split()) for a in checked.values()}
                    # Different explicit triggers do not establish a shared scenario.
                    # Keep such a proposal as a question; a reviewer can establish overlap.
                    if len(conditions) > 1 and "" not in conditions:
                        item.update(verdict="uncertain", steps=[])
            source_finding = batch[n]
            if item["verdict"] == "unsupported":
                item["reason"] = "Вывод нельзя подтвердить приведёнными цитатами; требуется ручная проверка аналитика."
                item["question"] = "Какие конкретные фрагменты документа подтверждают это замечание?"
                source_finding["severity"] = "low"
            elif item["verdict"] == "uncertain":
                source_finding["severity"] = min(
                    (source_finding["severity"], "medium"),
                    key=("critical", "high", "medium", "low").index,
                )
                if re.search(r"подтвержд|доказан|обнаружен", item["reason"], re.I):
                    item["reason"] = "Возможная проблема требует подтверждения: " + item["reason"]
            if item["verdict"] != "reject":
                reviewed.append(
                    {
                        **source_finding,
                        "anchors": item.get("anchors", []) if item["verdict"] == "supported" else [],
                        **{
                            k: item[k]
                            for k in (
                                "reason",
                                "question",
                                "steps",
                                "options",
                                "verdict",
                            )
                        },
                    }
                )
    return reviewed
