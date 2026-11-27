"""Сопоставление суммы успешного перевода и явного исключения в API с бизнес-лимитами."""
from collections import Counter
import re
from .replay import transfer_contracts

NUM = r"[0-9]+(?: [0-9]{3})*"
MONEY = r"(?:KZT|тенге|₸)"
SUCCESS = re.compile(
    rf"При остатке (?P<balance>{NUM}) {MONEY} перевод на (?P<amount>{NUM}) {MONEY} "
    r"между собственными активными счетами авторизованного клиента должен быть успешным\.?", re.I)
API_HEAD = (
    rf"Максимальная сумма amountTiyn составляет (?P<tiyn>{NUM}) тиынов "
    rf"\((?P<amount>{NUM}) {MONEY}\); сервер обязан принимать суммы до этого максимума "
    )
REF = r"(?P<label>[A-ZА-Я]+[-–]\d+)"
API_EXCEPTION = re.compile(API_HEAD + r"при соблюдении прочих условий, кроме ограничения " + REF + r"\.?", re.I)
API_SHARED = re.compile(API_HEAD + r"при соблюдении всех остальных условий, включая ограничение " + REF
                        + rf"\. Переводы свыше (?P<reject>{NUM}) {MONEY} отклоняются\.?", re.I)


def number(text):
    return int("".join(text.split()))


def limit_findings(rows, bounds, blocks, prefix):
    lookup = {r["id"]:r for r in rows}
    labels = Counter(r.get("original_id") for r in rows)
    limits = [b for b in bounds if b.get("subject") in {"сумма одного перевода", "сумма перевода", "сумма любого перевода"}
              and b.get("unit") == "KZT" and b.get("operator") in {"≥","≤"}
              and re.fullmatch(r"(?:\d+\.\s*)?Функциональные требования", b["section"], re.I)]
    routes, contracts = transfer_contracts(blocks)
    transfer_routes = set().union(*contracts.values())
    findings, checks = [], []
    for row in rows:
        statement = " ".join(prefix.sub("", row["quote"], count=1).split())
        success = SUCCESS.fullmatch(statement)
        exception = API_EXCEPTION.fullmatch(statement)
        if success and re.fullmatch(r"(?:\d+\.\s*)?Критерии при[её]мки", row["section"], re.I):
            amount = number(success["amount"])
            if amount > number(success["balance"]):
                continue
            for bound in limits:
                value, operator = bound["value"], bound["operator"]
                if (amount < value if operator == "≥" else amount > value):
                    findings.append(dict(ids=[bound["id"],row["id"]], type="Граница в критерии приёмки",
                        severity="high", verdict="supported", method="acceptance_limit",
                        reason=f"Критерий ожидает успешный перевод {amount} ₸ при достаточном остатке. Для такого перевода требуется сумма {operator} {value} ₸.",
                        question="Следует изменить тестовую сумму или ожидаемый результат операции?",
                        steps=[f"Установить остаток {number(success['balance'])} ₸.", f"Запросить перевод {amount} ₸.", "Сравнить ожидаемый успех с ограничением суммы."]))
        shared = API_SHARED.fullmatch(statement)
        if shared and routes.get(row["source_id"]) in transfer_routes:
            label = shared["label"]
            for bound in limits:
                if labels[label] != 1 or lookup[bound["id"]].get("original_id") != label or bound["operator"] != "≤":
                    continue
                maximum = bound["value"]
                amounts = [number(shared[k]) for k in ("tiyn", "amount", "reject")]
                matches = amounts == [100 * maximum, maximum, maximum]
                reason = (f"Бизнес-лимит {maximum} ₸; в API указано {amounts[0]} тиынов "
                          f"({amounts[1]} ₸), отклонение свыше {amounts[2]} ₸.")
                pair = [bound["id"], row["id"]]
                checks.append(dict(ids=pair, status="pass" if matches else "defect", reason=reason))
                if not matches:
                    findings.append(dict(ids=pair, type="Единый лимит API", severity="high",
                                         verdict="supported", method="shared_limit", reason=reason,
                                         question="Как привести сумму в тиынах и сумму отказа к общему лимиту?"))
        if exception and routes.get(row["source_id"]) in transfer_routes:
            amount = number(exception["amount"])
            label = exception["label"]
            if labels[label] != 1 or number(exception["tiyn"]) != 100 * amount:
                continue
            for bound in limits:
                if (lookup[bound["id"]].get("original_id") == label and bound["operator"] == "≤"
                        and bound["value"] != amount):
                    findings.append(dict(ids=[bound["id"], row["id"]], type="Область действия лимита API",
                        severity="medium", verdict="uncertain", method="api_limit_exception",
                        reason=f"Общий максимум — {bound['value']} ₸. API указывает {amount} ₸ и явно исключает {label}.",
                        question=f"Действует ли общий максимум {bound['value']} ₸ для API или согласовано отдельное исключение до {amount} ₸?",
                        options=[]))
    return findings, checks
