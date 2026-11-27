"""Проверка разрешения каждой суммы интервала при явно действующем лимите."""

import re
from collections import Counter
from z3 import Context, Real, Solver, sat, unsat

# Поддерживаются только условия, не сужающие сам числовой интервал.
PERMISSION = re.compile(
    r"(?:Система|Сервис) долж(?:на|ен) разрешать (?:любой|каждый) перевод на сумму "
    r"от (?P<lo>[0-9]+(?: [0-9]{3})*) до (?P<hi>[0-9]+(?: [0-9]{3})*) "
    r"(?:KZT|₸|тенге) включительно"
    r"(?: при (?P<guard>достаточном (?:доступном )?остатке"
    r"(?: и соблюдении остальных условий авторизации и состояния счетов)?))?"
    r"; ограничени(?:я|е) (?P<ref>[A-ZА-Я]+[-–][0-9]+) "
    r"(?:при этом )?(?:также )?действу(?:ют|ет)\.?$", re.I
)


def range_permissions(rows, bounds, prefix):
    counts = Counter(row.get("original_id") for row in rows)
    sources = {row["id"]: row for row in rows}
    by_label = {sources[b["id"]].get("original_id"): b for b in bounds}
    rules, proofs = [], []
    for row in rows:
        statement = " ".join(prefix.sub("", row["quote"], count=1).split())
        match = PERMISSION.fullmatch(statement)
        if not match:
            continue
        reference = match["ref"]
        limit = by_label.get(reference)
        if counts[reference] != 1 or not limit:
            continue
        if (limit["subject"] not in {"сумма одного перевода", "сумма перевода", "сумма любого перевода"}
                or limit["unit"] != "KZT" or limit["section"] != row.get("section", "")):
            continue
        lo, hi = (int(match[k].replace(" ", "")) for k in ("lo", "hi"))
        if lo > hi:
            continue
        guard = match["guard"] or ""
        rules.append(dict(id=row["id"], lower=lo, upper=hi, unit="KZT",
                          guard=guard, applies_with=limit["id"], quantifier="all"))
        ctx = Context()
        x = Real("amount", ctx=ctx)
        solver = Solver(ctx=ctx)
        upper = limit["operator"] == "≤"
        # The most restrictive endpoint suffices for a monotone, inclusive bound.
        boundary = hi if upper else lo
        solver.assert_and_track(x <= limit["value"] if upper else x >= limit["value"], limit["id"])
        solver.assert_and_track(x == boundary, row["id"])
        status = solver.check()
        rule = f"для каждой суммы x от {lo} до {hi} требуется разрешить перевод"
        proofs.append(dict(
            ids=[limit["id"], row["id"]], result={str(sat): "SAT", str(unsat): "UNSAT"}.get(str(status), "UNKNOWN"),
            unit="KZT", constraints=[f"x {limit['operator']} {limit['value']}", rule],
            core=[str(i) for i in solver.unsat_core()] if status == unsat else [],
            boundary=boundary, guard=("при " + guard) if guard else "",
            witness=str(solver.model()[x]) if status == sat else None,
        ))
    return rules, proofs
