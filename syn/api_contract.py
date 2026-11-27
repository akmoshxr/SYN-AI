"""Rule based checks for API details that must agree across document sections."""


def api_contract_findings(rows):
    api_rows = [r for r in rows if "rest api" in r.get("section_path", "").casefold()]
    if not api_rows:
        return []

    def find(predicate):
        return next((r for r in api_rows if predicate(
            (r.get("original_id") or "").casefold(),
            (r.get("summary") or r.get("quote") or "").casefold(),
            r.get("section", "").casefold(),
        )), None)

    description = find(lambda key, text, section: key == "api-description")
    method = find(lambda key, text, section: key == "api-rest-type")
    url = find(lambda key, text, section: key == "api-request-url")
    integration = next((r for r in rows if "дочерн" in r.get("quote", "").casefold()
                        and "документ" in r.get("quote", "").casefold()), None)
    mutation = next((r for r in api_rows if "заменить настройку" in r.get("quote", "").casefold()), None)
    read_save = bool(description and "чтение порога" in description.get("quote", "").casefold())
    findings = []

    def add(anchors, kind, reason, question, severity="medium"):
        ids = list(dict.fromkeys(r["id"] for r in anchors if r))
        if not ids:
            return
        findings.append(dict(
            ids=ids,
            type=kind,
            severity=severity,
            verdict="uncertain",
            method="Rule Engine",
            reason=reason,
            question=question,
        ))

    if method and mutation and method.get("summary", "").strip().casefold().endswith("get"):
        add([method, mutation], "Метод изменения настройки",
            "В спецификации GET используется для операции, которая заменяет настройку и изменяет состояние.",
            "Подтвердите, что для сохранения настройки действительно нужен GET, или укажите метод изменения ресурса.")

    if read_save and url and integration:
        add([description, url, integration], "Неполное описание чтения настройки",
            "Основная часть требует читать и сохранять настройки; в API описан URL /saveLimit, но отдельный способ чтения не указан.",
            "Как приложение должно получить текущий порог и состояние уведомления: через этот же метод или отдельный endpoint?")

    if url and "prod" in url.get("summary", "").casefold() and "—" in url.get("summary", ""):
        add([url], "Не задан Production URL",
            "Для Production в поле URL стоит прочерк, поэтому endpoint для рабочего окружения не определён.",
            "Укажите Production URL или подтвердите, что адрес будет предоставлен отдельной спецификацией.", "low")

    response_status = next((r for r in api_rows if "если результат 200 или 201" in r.get("quote", "").casefold()), None)
    if response_status:
        has_201 = any(r.get("original_id") == "HTTP-201" for r in api_rows)
        has_error_body = any(r.get("original_id") == "API-ERROR-EXAMPLE" for r in api_rows)
        if not has_201:
            add([response_status], "Не описан HTTP 201",
                "В правилах ответа код 201 объявлен успешным, но отдельное описание или пример для него отсутствует.",
                "Нужно ли возвращать 201; если да, зафиксируйте его тело и условия использования.", "low")
        if has_error_body:
            add([response_status], "Не указан HTTP-код ошибки",
                "Для тела с result=ERROR не указан HTTP-код; при этом правила считают 200 и 201 успешными.",
                "Какой HTTP-код и формат ответа должен возвращаться вместе с result=ERROR?")

    month_rule = next((r for r in rows if r.get("original_id", "").casefold() == "ф-2"
                       and "по дате совершения покупки" in r.get("quote", "").casefold()), None)
    month_case = next((r for r in rows if r.get("original_id") == "AC-2"), None)
    months = {
        "январ": "январь", "феврал": "февраль", "март": "март", "апрел": "апрель",
        "мая": "май", "июн": "июнь", "июл": "июль", "август": "август",
        "сентябр": "сентябрь", "октябр": "октябрь", "ноябр": "ноябрь", "декабр": "декабрь",
    }
    if month_rule and month_case:
        purchase = next((name for stem, name in months.items()
                         if stem in month_case.get("quote", "").casefold()), None)
        expected = next((name for stem, name in months.items()
                         if stem in month_case.get("summary", "").casefold().split("ожидаемый результат:")[-1]), None)
        if purchase and expected and purchase != expected:
            findings.append(dict(
                ids=[month_rule["id"], month_case["id"]],
                type="Месяц учёта в критерии приёмки",
                severity="high",
                verdict="supported",
                method="Rule Engine",
                reason=f"Ф-2 относит расход к месяцу покупки ({purchase}); AC-2 ожидает увеличение счётчика за {expected}.",
                question="Уточните дату совершения покупки и ожидаемый месяц счётчика. Если покупка совершена в январе, в критерии должен увеличиться январский счётчик.",
                steps=[
                    "Взять покупку 31 января в 23:58 на 4 000 ₸.",
                    "Зафиксировать проведение 1 февраля в 00:03 по Алматы.",
                    "Сверить месяц счётчика с Ф-2 и ожидаемым результатом AC-2.",
                ],
            ))

    return findings
