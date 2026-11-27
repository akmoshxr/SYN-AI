"""Русский отчёт для аналитика и владельца продукта."""

from collections import Counter


def cell(text):
    return str(text or "—").replace("|", "\\|").replace("\n", " ")


STATUS = {
    "pass": "Соответствует",
    "question": "Уточнить",
    "na": "Неприменимо",
    "defect": "Возможный дефект",
    "unsupported": "Недостаточно данных",
}
READINESS = {
    "READY": "Можно начинать разработку и тестирование",
    "NOT READY": "Нужно устранить противоречия",
    "REVIEW REQUIRED": "Нужно разобрать замечания",
    "INCOMPLETE": "Проверка не завершена",
}
FORMAL_RESULT = {
    "SAT": "Условия совместимы",
    "UNSAT": "Обнаружено противоречие",
}
SEVERITY = {
    "critical": "критический",
    "high": "высокий",
    "medium": "средний",
    "low": "низкий",
}
ORDER = {s: i for i, s in enumerate(SEVERITY)}


BASIS = {
    "model": "Оценка модели", "numeric_bound": "Числовая граница",
    "evidence_gate": "Проверка обоснования",
    "source_check": "Проверка цитаты", "wording_check": "Проверка формулировки",
    "linked_findings": "Связанные замечания", "replay_outcome": "Повтор операции",
    "http_result": "HTTP-ответ", "acceptance_outcome": "Критерий приёмки",
}


def diagnostic_lines(a):
    diagnostics = a.get("analysis_diagnostics", [])
    if not diagnostics:
        return []
    lines = ["", "## Проверка пересказов модели", ""]
    for d in diagnostics:
        lines.append(f"- {d['id']} · {d['source_id']}. В пересказе появились числа "
                     f"{', '.join(d['values'])}. В реестре использован исходный текст.")
    return lines


def render(a):
    rows = a["requirements"]
    lookup = {r["id"]: r for r in rows}
    ranked = sorted(a["defects"], key=lambda d: ORDER[d["severity"]])
    if a.get("mode") == "express":
        lines = [
            "# SYN.AI · Экспресс-аудит",
            "",
            f"**{a['document']}**",
            "",
            f"Замечаний для разбора: {len(ranked)}. Обработано фрагментов: {len(rows)}.",
            "",
            f"Модель: {a['model']} · {a['date']}",
            "",
        ]
        for d in ranked:
            lines.extend(
                [
                    f"## {d['id']} · {d['type']}",
                    "",
                    d["reason"],
                    "",
                    f"Вопрос для согласования: {d['question']}",
                    "",
                ]
            )
            lines.extend(
                f"> {e['id']}, {e['location']} · {e['quote']}\n" for e in d["evidence"]
            )
        lines.extend(diagnostic_lines(a))
        lines.extend(["", a["incomplete_reason"], "", f"SHA-256: {a['sha256']}"])
        return "\n".join(lines) + "\n"
    summary = a["summary"]
    lines = [
        "# SYN.AI · Отчёт о проверке требований",
        "",
        f"**{a['document']} · {READINESS.get(summary['readiness'], 'Результат проверки')}**",
        "",
        "## 1. Паспорт прогона",
        "",
        f"- Документ: {a['document']}",
        f"- Начало или дата результата (UTC): {a['date']}",
        f"- Модель: {a['model']}",
        f"- Версия агента: {a['version']} · {a['commit']}",
        f"- SHA-256: {a['sha256']}",
        "",
        "## 2. Реестр требований",
        "",
        "| ID | Исходный ID | Формулировка | Источник |",
        "|---|---|---|---|",
    ]
    lines.extend(
        f"| {r['id']} | {cell(r['original_id'])} | {cell(r['summary'])} | {cell(r['location'])} |"
        for r in rows
    )
    lines += diagnostic_lines(a)
    lines += ["", "## 3. Индивидуальная проверка"]
    matrix = {}
    by_criterion = {}
    for item in a["individual"]:
        matrix.setdefault(item["id"], []).append(item)
        by_criterion.setdefault(item["criterion"], Counter())[item["status"]] += 1
    lines.extend(["", "| Критерий | Соответствует | Уточнить | Возможный дефект | Неприменимо | Недостаточно данных |",
                  "|---|---:|---:|---:|---:|---:|"])
    for criterion, counts in by_criterion.items():
        values = [str(counts[k]) for k in ("pass", "question", "defect", "na", "unsupported")]
        lines.append("| " + " | ".join([cell(criterion), *values]) + " |")
    for r in rows:
        lines += [
            "",
            f"### {r['id']} · {r['location']}",
            "",
            f"> {r['quote']}",
            "",
            "| Критерий | Оценка | Метод | Обоснование |",
            "|---|---|---|---|",
        ]
        lines.extend(
            f"| {cell(i['criterion'])} | {STATUS[i['status']]} | {BASIS.get(i.get('basis'), '—')} | {cell(i['reason'])} |"
            for i in matrix[r["id"]]
        )
    lines += ["", "## 4. Глобальная проверка", ""]
    if not a["global"]:
        lines.append(
            "Глобальных замечаний в этом прогоне нет."
            if not a.get("incomplete_reason")
            else "Смысловая проверка набора не выполнена."
        )
    for f in a["global"]:
        if f.get("verdict") in {"unsupported", "uncertain"}:
            lines += ["", "### Требуется проверка аналитика", "",
                      f.get("question") or "Уточните связь между исходными фрагментами."]
        else:
            lines += ["", f"### {f['type']} · {SEVERITY[f['severity']]}", "", f["reason"]]
        for rid in f["ids"]:
            r = lookup[rid]
            lines += ["", f"> {rid}, {r['location']} · {r['quote']}"]
    lines += [
        "",
        "## 5. Формальная проверка",
        "",
        f"Распознано правил: {len(a['formal_rules'])}. Проверено пар: {len(a['formal_checks'])}.",
    ]
    for check in a.get("api_limit_checks", []):
        status = "согласовано" if check["status"] == "pass" else "расхождение"
        lines.append(f"- Единый лимит API ({status}): {check['reason']}")
    for c in a["formal_checks"]:
        lines += [
            "",
            f"- {', '.join(c['ids'])} · {FORMAL_RESULT.get(c['result'], 'Результат не определён')} · {', '.join(c['constraints'])} {c['unit']}",
        ]
        if c.get("guard"):
            lines.append("  - Условие применения: " + c["guard"])
        if c["core"]:
            for rid in c["ids"]:
                row = lookup[rid]
                lines.append(f"  - {row['location']} · «{row['quote']}»")
            lines.append("  - Несовместимое подмножество: " + ", ".join(c["core"]))
        elif c.get("witness") is not None:
            lines.append("  - Допустимое значение: " + c["witness"])
    lines += ["", "## 6. Контрпримеры и сценарии", ""]
    for s in a["scenarios"]:
        lines += ["", ", ".join(s["ids"])] + [
            f"{n}. {step}" for n, step in enumerate(s["steps"], 1)
        ]
    if not a["scenarios"]:
        lines.append("Подходящих сценариев не построено.")
    lines += [
        "",
        "## 7. Сводка замечаний",
        "",
        f"- Требований: {len(rows)}",
        f"- Оценок в матрице: {len(a['individual'])}",
        f"- Карточек замечаний: {len(ranked)}",
        f"- Подтверждено Z3 в проверенной модели: {summary['by_status'].get('verified_defect', 0)}",
        f"- Кандидатов: {summary['by_status'].get('potential_defect', 0)}",
        "- Критические карточки: "
        + (", ".join(d["id"] for d in ranked if d["severity"] == "critical") or "нет"),
        "",
        "Несколько карточек могут описывать одну причину.",
        "",
        "## 8. Уточняющие вопросы",
        "",
    ]
    for d in ranked:
        lines.append(f"- {d['id']} · {', '.join(d['ids'])} · {d['question']}")
        lines.extend("  - " + option for option in d.get("options", []))
    for i in a["individual"]:
        if i["status"] == "question":
            lines.append(f"- {i['id']} · {i['criterion']} · {i['reason']}")
    lines += ["", "## 9. Приоритет исправлений", ""]
    for d in ranked:
        lines.append(
            f"- {d['id']} · {SEVERITY[d['severity']]} · {', '.join(d['ids'])}: {d['reason']}"
        )
    if not ranked:
        lines.append("Исправления по зарегистрированным замечаниям отсутствуют.")
    lines += [
        "",
        "## 10. Заключение",
        "",
        READINESS.get(summary["readiness"], "Результат проверки"),
        "",
        {
            "READY": "В пределах выполненных проверок можно начинать разработку и тестирование.",
            "NOT READY": "Перед разработкой согласуйте несовместимые ограничения и повторно проверьте новую версию.",
            "REVIEW REQUIRED": "Перед разработкой и тестированием разберите замечания и согласуйте открытые вопросы.",
            "INCOMPLETE": "Для решения о готовности требуется завершить смысловой анализ.",
        }[summary["readiness"]],
    ]
    if a.get("incomplete_reason"):
        lines += ["", a["incomplete_reason"]]
    return "\n".join(lines) + "\n"
