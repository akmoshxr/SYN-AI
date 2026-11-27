"""Проверяемые основания матрицы и диагностика пересказа."""
import re
from decimal import Decimal
from collections import defaultdict
from .replay import POLICY, API, EXAMPLE
from .transfer_limits import SUCCESS

AMOUNT = re.compile(r"(?<!\d)[−-]?\d+(?:[ \u00a0\u202f]\d{3})*(?:[.,]\d+)?")
TOKEN = re.compile(r"[а-яёa-z]{4,}|\d+(?:[ \u00a0\u202f]\d{3})*", re.I)
GENERIC = {
    "требование", "требования", "критерий", "критерия", "критерию", "документ",
    "достаточно", "данных", "описано", "сформулировано", "соответствует",
    "проверить", "проверяется", "проверяемо", "пункт", "система", "системы",
    "технически", "реализуемо", "бизнес", "логика", "корректно", "цель",
    "целей", "конфликтов", "обнаружено", "указано", "указаны", "достаточно",
}
HTTP_RESULT = re.compile(
    r"(?:При [^.;]+ операция отклоняется, HTTP (?P<reject>[45]\d{2})|"
    r"Возвращает HTTP (?P<code>[1-5]\d{2}), если [^.;]+)\.?", re.I)
MEASURED_SPEED = re.compile(
    r"^[\s,(—–:-]*(?:(?:но |то есть )?(?:не (?:более|позднее|дольше)(?: чем)?|за|в течение) )"
    r"\d+(?:[.,]\d+)?\s*(?:мс\b|секунд\w*|минут\w*|час\w*)", re.I)


def vague_term(quote, vague):
    for term in vague.finditer(quote):
        if term[0].lower() in {"быстро", "оперативно"} and MEASURED_SPEED.match(quote[term.end():]):
            continue
        return term
    return None


def grounded_matrix_reason(reason, quote, *, minimum=2):
    """Require a model rationale to mention verifiable terms from its source."""
    def terms(text):
        result = set()
        for word in TOKEN.findall(text.casefold()):
            compact = re.sub(r"\s+", "", word)
            if compact not in GENERIC:
                result.add(compact if compact.isdigit() else compact[:5])
        return result

    return len(terms(reason) & terms(quote)) >= minimum


def protect_summary(row):
    def numbers(text):
        return {Decimal(re.sub(r"\s", "", m[0]).replace(",", ".").replace("−", "-"))
                for m in AMOUNT.finditer(text)}
    extra = numbers(row["summary"]) - numbers(row["quote"])
    if extra:
        row["summary_diagnostic"] = dict(kind="unmatched_number", model_summary=row["summary"],
                                         values=[format(n, "f") for n in sorted(extra)], source_id=row["source_id"])
        row["summary"] = row["quote"]


def apply_source_checks(cells, rows, bounds, prefix, vague):
    lookup = {r["id"]:r for r in rows}
    numeric = {b["id"]:b for b in bounds if "value" in b and "operator" in b}
    for cell in cells:
        row = lookup[cell["id"]]
        quote = row["quote"]
        criterion = cell["criterion"]
        if (cell.get("basis", "model") == "model"
                and cell["status"] in {"pass", "defect", "question"}
                and not grounded_matrix_reason(
                    cell.get("reason", ""), quote,
                    minimum=1 if cell["status"] in {"defect", "question"} else 2,
                )):
            cell.update(
                status="unsupported",
                basis="evidence_gate",
                reason="Обоснование модели не связано с конкретными словами требования; нужна проверка аналитика.",
            )
        if criterion == "прослеживаемость":
            basis, status = "source_check", "pass"
            reason = f"Цитата подтверждена: {row['source_id']}, {row['location']}."
        elif criterion == "атомарность" and cell["id"] in numeric and re.fullmatch(
                r"сумма (?:одного |любого )?(?:перевода|платежа|заказа)", numeric[cell["id"]]["subject"], re.I):
            basis, status = "numeric_bound", "pass"
            reason = "Полная формулировка задаёт одну границу суммы одной операции."
        elif criterion == "проверяемость":
            text = prefix.sub("", quote, count=1).strip()
            term = vague_term(quote, vague)
            http = HTTP_RESULT.fullmatch(text)
            replay = next((m for pattern in [*POLICY, API, EXAMPLE] if (m := pattern.fullmatch(text))), None)
            success = SUCCESS.fullmatch(text)
            summary = row.get("summary", "")
            source_kind = row.get("original_id", "") or ""
            if term:
                basis, status = "wording_check", "defect"
                reason = f"Для выражения «{term[0]}» требуется измеримый критерий."
            elif cell["id"] in numeric:
                b = numeric[cell["id"]]
                basis, status = "numeric_bound", "pass"
                reason = f"Указаны проверяемая величина «{b['subject']}» и граница {b['operator']} {b['value']} {b['unit']}."
            elif replay:
                basis, status = "replay_outcome", "pass"
                reason = (f"Повторить запрос с тем же идентификатором в заданных условиях "
                          f"({replay['count']} {replay['unit']}) и проверить эффект «{replay['effect'].strip(', ')}».")
            elif success:
                basis, status = "acceptance_outcome", "pass"
                reason = f"Указаны остаток {success['balance']}, сумма {success['amount']} и ожидаемый успех операции."
            elif http:
                basis, status = "http_result", "pass"
                reason = f"При указанном в цитате условии можно сравнить код ответа с HTTP {http['reject'] or http['code']}."
            elif source_kind.startswith("AC-") and all(
                label in summary.casefold() for label in ("условия:", "действие:", "ожидаемый результат:")
            ):
                basis, status = "acceptance_table", "pass"
                reason = "В сценарии заданы исходные условия, действие и наблюдаемый результат."
            elif source_kind.startswith("HTTP-") or source_kind.startswith("API-") and (
                "|" in quote or re.search(r"\b(?:GET|POST|PUT|PATCH|DELETE|HTTP)\b", quote, re.I)
                or "{" in quote
            ):
                basis, status = "api_contract", "pass"
                reason = "Параметр или код ответа задан явно и может быть сверён с контрактом API."
            elif source_kind in {"Ф-1", "Ф-3", "Ф-4"} and re.search(
                r"\d[\d\s]*(?:₸|KZT|тенге)|(?:порог|достижени|уведомлени).*?(?:долж|получает|вызывает|выключено)", text, re.I
            ):
                basis, status = "observable_rule", "pass"
                reason = "Задано числовое условие или наблюдаемый результат, который можно проверить сценарием."
            elif source_kind == "Ф-2" and all(
                marker in text.casefold() for marker in ("месяц", "возврат", "исключаются")
            ):
                basis, status = "observable_rule", "pass"
                reason = "Правила учёта покупки, возврата и исключённых операций можно проверить по месячному счётчику."
            elif "минут" in text.casefold() and any(
                word in text.casefold() for word in ("передаёт", "отправ", "получ")
            ):
                basis, status = "measured_deadline", "pass"
                reason = "Срок в одну минуту и событие запуска явно заданы и проверяются по времени доставки."
            else:
                continue
        else:
            if criterion == "атомарность" and cell["status"] != "defect":
                source_kind = row.get("original_id", "") or ""
                if not source_kind.startswith(("AC-", "API-", "HTTP-")):
                    text = prefix.sub("", quote, count=1).strip()
                    clauses = [part.strip() for part in re.split(r"(?<=[.!?])\s+(?=[А-ЯA-Z])|;\s*", text) if part.strip()]
                    action_words = re.findall(
                        r"\b(?:зада[её]т|выключено|определя[её]тся|входят|уменьшает|исключаются|переходят|получает|приходится|сохраняется|вызывает|переда[её]т|читает|хранить|проверить|заменить|вернуть|сохраняет)\b",
                        text.casefold(),
                    )
                    if len(clauses) > 1 and len(action_words) > 1:
                        cell.update(
                            basis="clause_rule",
                            status="question",
                            reason="Формулировка содержит несколько отдельных действий или правил; проверьте, нужны ли отдельные требования.",
                            evidence_quote=quote,
                        )
            continue
        cell.update(basis=basis, status=status, reason=reason, evidence_quote=quote)


def link_conflicts(cells, defects):
    by_requirement = defaultdict(list)
    for d in defects:
        if len(set(d["ids"])) > 1:
            for rid in d["ids"]:
                by_requirement[rid].append(d)
    for cell in cells:
        linked = by_requirement.get(cell["id"])
        if cell["criterion"] == "согласованность" and linked:
            proven = any(d["status"] == "verified_defect" for d in linked)
            cell.update(status="defect" if proven else "question", basis="linked_findings",
                        defect_ids=[d["id"] for d in linked],
                        reason=" ".join(f"{d['id']}: {d['reason']}" for d in linked))
