"""Ограниченная грамматика правил, рассчитанная на точную привязку к источнику."""

import re
from itertools import combinations

from z3 import Bool, Context, Solver, unsat

CONDITIONAL = re.compile(
    r"При (.+?) (система|сервис|банк) (долж(?:ен|на)|не долж(?:ен|на)) (.+?)\.?$", re.I
)


def conditional_checks(entries):
    rules = []
    checks = []
    for rid, scope, text in entries:
        match = CONDITIONAL.fullmatch(text)
        if not match:
            continue
        condition, actor, modal, action = match.groups()
        rules.append(
            dict(
                id=rid,
                subject=action,
                condition=condition,
                actor=actor,
                section=scope,
                operator="обязательно"
                if not modal.lower().startswith("не")
                else "запрещено",
            )
        )
    for a, b in combinations(rules, 2):
        if any(
            a[k].casefold() != b[k].casefold()
            for k in ("section", "condition", "actor", "subject")
        ):
            continue
        ctx = Context()
        action = Bool("action", ctx=ctx)
        solver = Solver(ctx=ctx)
        for r in (a, b):
            solver.assert_and_track(
                action if r["operator"] == "обязательно" else ~action, r["id"]
            )
        conflict = solver.check() == unsat
        checks.append(
            dict(
                ids=[a["id"], b["id"]],
                result="UNSAT" if conflict else "SAT",
                unit="",
                constraints=[r["operator"] + ": " + r["subject"] for r in (a, b)],
                core=[str(i) for i in solver.unsat_core()] if conflict else [],
                condition=a["condition"],
                witness=None if conflict else str(solver.model()[action]),
            )
        )
    return rules, checks
