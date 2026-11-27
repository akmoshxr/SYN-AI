"""Воспроизводимые проверки и единая модель результата."""

import hashlib
import re
import subprocess
from collections import Counter, defaultdict
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path

from z3 import Context, Real, Solver, unsat

from . import __version__
from .core import CRITERIA, parse
from .logic import conditional_checks
from .evidence_quality import protect_summary, apply_source_checks, link_conflicts, vague_term
from .transfer_limits import limit_findings
from .range_permission import range_permissions
from .state_review import state_comparisons
from .api_contract import api_contract_findings
from .anchors import SOURCE_ID, attach_standalone_source_ids

IDENT = re.compile(r"^(?:[-*]\s*)?(?:\*\*)?([A-ZА-Я]{1,8}[-–]\d+)\b", re.I)
PREFIX = re.compile(
    r"^(?:[-*]\s*)?(?:\*\*)?(?:[A-ZА-Я]{1,8}[-–]\d+[.:]?|\d+\.)?(?:\*\*)?\s*", re.I
)
NUMBER = r"\d+(?:[ \u00a0\u202f]\d{3})*"
BOUND = re.compile(
    rf"(Минимальн(?:ая|ое|ый)|Максимальн(?:ая|ое|ый))\s+(.+?)\s+(?:составляет\s+|[—–:=]\s*)?({NUMBER})\s*(₸|тенге|KZT|часов|секунд|операций)(?:\s+включительно)?[.!]?$",
    re.I,
)
VAGUE = re.compile(
    r"\b(быстро|удобн\w*|современн\w*|абсолютно безопасн\w*|оперативно)\b", re.I
)


def local_requirements(blocks):
    blocks, attached_ids = attach_standalone_source_ids(blocks)
    rows = []
    section = ""
    for b in blocks:
        section = b.get("section", section)
        for line in b["text"].splitlines():
            q = line.strip()
            if q.startswith("#") or q == section:
                section = q.strip("# ")
                continue
            if (
                not q
                or q.startswith(("---", "```"))
                or not re.search(r"[а-яa-z0-9]", q, re.I)
            ):
                continue
            if SOURCE_ID.fullmatch(q):
                continue
            ident = IDENT.match(q)
            rows.append(
                dict(
                    id=f"R{len(rows) + 1:03}",
                    original_id=ident[1] if ident else attached_ids.get(b["id"], ""),
                    source_id=b["id"],
                    location=b["location"],
                    section=section,
                    quote=q,
                    summary=q,
                )
            )
    return rows


def local_audit(path, reason="Выбран локальный режим"):
    rows = local_requirements(parse(path))
    if not rows:
        raise ValueError("Не найдено фрагментов для проверки")
    matrix = []
    for r in rows:
        vague = vague_term(r["quote"], VAGUE)
        for criterion in CRITERIA:
            status, note = "unsupported", "Для оценки требуется смысловой анализ."
            if criterion == "прослеживаемость":
                status, note = "pass", "Фрагмент найден в указанном месте."
            elif vague and criterion == "проверяемость":
                status, note = (
                    "defect",
                    f"Для выражения «{vague[0]}» требуется измеримый критерий.",
                )
            matrix.append(
                dict(id=r["id"], criterion=criterion, status=status, reason=note)
            )
    return dict(
        document=Path(path).name,
        date=datetime.now(timezone.utc).isoformat(),
        model="локальные правила",
        version=__version__,
        requirements=rows,
        individual=matrix,
        **{"global": []},
        incomplete_reason=reason,
    )


def shared_subject(a, b):
    if a == b:
        return True
    for general, specific in ((a, b), (b, a)):
        parts = general.split(" любого ")
        if (
            len(parts) == 2
            and specific.startswith(parts[0] + " ")
            and specific.endswith(" " + parts[1])
        ):
            return True
    return False


def formal_checks(rows):
    bounds, checks = [], []
    for row in rows:
        q = PREFIX.sub("", row["quote"], count=1).strip()
        match = BOUND.fullmatch(q)
        if not match:
            continue
        direction, subject, number, unit = match.groups()
        value = int("".join(number.split()))
        subject = subject.casefold().strip()
        unit = "KZT" if unit.lower() in ("тенге", "kzt", "₸") else unit.lower()
        bounds.append(
            dict(
                id=row["id"],
                subject=subject,
                unit=unit,
                value=value,
                operator="≥" if direction.lower().startswith("мин") else "≤",
                section=row.get("section", ""),
            )
        )
    for a, b in combinations(bounds, 2):
        if (a["unit"], a["section"]) != (b["unit"], b["section"]):
            continue
        # Universal transfer limit also applies to a specified subclass of transfers.
        if not shared_subject(a["subject"], b["subject"]):
            continue
        if a["operator"] == b["operator"]:
            continue
        ctx = Context()
        x = Real("x", ctx=ctx)
        solver = Solver(ctx=ctx)
        for rule in (a, b):
            solver.assert_and_track(
                x >= rule["value"] if rule["operator"] == "≥" else x <= rule["value"],
                rule["id"],
            )
        conflict = solver.check() == unsat
        checks.append(
            dict(
                ids=[a["id"], b["id"]],
                result="UNSAT" if conflict else "SAT",
                unit=a["unit"],
                constraints=[f"x {i['operator']} {i['value']}" for i in (a, b)],
                core=[str(i) for i in solver.unsat_core()] if conflict else [],
                witness=None if conflict else str(solver.model()[x]),
                boundary=next(i["value"] for i in (a, b) if i["operator"] == "≥"),
            )
        )
    conditions, conditional_results = conditional_checks(
        (r["id"], r.get("section", ""), PREFIX.sub("", r["quote"], count=1).strip())
        for r in rows
    )
    permissions, range_results = range_permissions(rows, bounds, PREFIX)
    return bounds + conditions + permissions, checks + conditional_results + range_results


def enrich(result, path):
    rows = result["requirements"]
    blocks = {b["id"]: b for b in parse(path)}
    semantic_flags = []
    for r in rows:
        b = blocks[r["source_id"]]
        if " ".join(r["quote"].split()) not in " ".join(b["text"].split()):
            raise ValueError("Источник цитаты изменился")
        r.setdefault("section", b.get("section", ""))
        if "positions" in b:
            r["source_positions"] = b["positions"]
        if b["location"].startswith("стр. "):
            pages = b["location"][5:].split("–")
            r.update(page=int(pages[0]), end_page=int(pages[-1]))
        protect_summary(r)
    result["analysis_diagnostics"] = [dict(id=r["id"], **r["summary_diagnostic"])
                                      for r in rows if "summary_diagnostic" in r]

    # Only prove rules when the complete source statement has the supported grammar.
    formal_rows = [
        r
        for r in rows
        if PREFIX.sub("", r["quote"], count=1).strip()
        in [
            PREFIX.sub("", line.strip(), count=1).strip()
            for line in blocks[r["source_id"]]["text"].splitlines()
        ]
    ]
    bounds, checks = formal_checks(formal_rows)
    limit_notes, result["api_limit_checks"] = limit_findings(formal_rows, bounds, blocks.values(), PREFIX)
    semantic_flags.extend(limit_notes)
    defects = []
    scenarios = []
    for row in rows:
        if not str(row.get("original_id", "")).startswith("AC-"):
            continue
        summary = row.get("summary", "")
        match = re.match(r"Условия:\s*(.*?);\s*действие:\s*(.*?);\s*ожидаемый результат:\s*(.*)$", summary, re.I)
        if match:
            scenarios.append(dict(
                ids=[row["id"]],
                type="acceptance",
                steps=["Исходные условия: " + match[1], "Действие: " + match[2], "Ожидаемый результат: " + match[3]],
            ))
    for c in checks:
        if c["result"] == "UNSAT":
            reason = (
                "Несовместимые правила в общей области действия: "
                + ", ".join(c["constraints"])
                + " "
                + c["unit"]
            )
            defects.append(
                dict(
                    ids=c["ids"],
                    type="Условие" if "condition" in c else "Диапазон",
                    status="verified_defect",
                    severity="critical",
                    method="Z3",
                    reason=reason,
                    question="Какую границу или исключение нужно закрепить для этой операции?",
                    impact="В модели нет допустимого значения.",
                )
            )
            scenarios.append(
                dict(
                    ids=c["ids"],
                    steps=[
                        *([f"Обеспечить выполнение условия: {c['guard']}."] if c.get("guard") else []),
                        ("Воспроизвести условие: " + c["condition"])
                        if "condition" in c
                        else f"Выбрать значение {c['boundary']} {c['unit']}.",
                        "Применить оба правила: " + ", ".join(c["constraints"]),
                        "Хотя бы одно требование нарушено.",
                    ],
                )
            )
    if result.get("model") == "локальные правила":
        _, state_findings = state_comparisons(rows, blocks.values())
        semantic_flags.extend(state_findings)
    semantic_flags.extend(api_contract_findings(rows))
    for finding in result["global"]:
        finding.setdefault("method", "LLM")
    for finding in semantic_flags:
        finding.setdefault("method", "Rule Engine")
    result["global"] = list(result["global"]) + semantic_flags
    for f in result["global"]:
        if f.get("verdict") in {"unsupported", "uncertain"}:
            continue
        defects.append(dict(f, status="potential_defect"))
        if f.get("steps"):
            scenarios.append(dict(ids=f["ids"], steps=f["steps"]))
    apply_source_checks(result["individual"], rows, bounds, PREFIX, VAGUE)
    matrix_issues = defaultdict(list)
    for i in result["individual"]:
        i.setdefault("basis", "model")
        if i["status"] == "defect":
            matrix_issues[i["id"]].append(i)
    severity_rank = {"low": 0, "medium": 1, "high": 2, "critical": 3}
    for requirement_id, items in matrix_issues.items():
        criteria = list(dict.fromkeys(item["criterion"] for item in items))
        criteria_label = ", ".join(criteria)
        reasons = list(dict.fromkeys(item["reason"].strip() for item in items))
        defects.append(
            dict(
                ids=[requirement_id],
                type="Группа замечаний по качеству",
                criterion=criteria_label,
                criteria=criteria,
                severity=max(("medium", *(item.get("severity", "medium") for item in items)),
                             key=severity_rank.get),
                status="potential_defect",
                method="Rule Engine" if result.get("model") == "локальные правила" else "LLM",
                reason="; ".join(reasons),
                question=(f"Сверьте оценки по критериям: {criteria_label}. "
                          "Подтвердите каждое замечание или уточните формулировку пункта, "
                          "затем повторите аудит."),
            )
        )
    lookup = {r["id"]: r for r in rows}
    unique = {}
    for d in defects:
        key = (d["status"], tuple(sorted(set(d["ids"]))), d["reason"].strip().casefold())
        unique.setdefault(key, d)
    defects = list(unique.values())
    for idx, d in enumerate(defects, 1):
        d["id"] = f"DEF-{idx:03}"
        d["evidence"] = [
            {k: lookup[r][k] for k in ("id", "location", "quote")} for r in d["ids"]
        ]
    link_conflicts(result["individual"], defects)
    partial = any(i["status"] == "unsupported" for i in result["individual"])
    readiness = (
        "INCOMPLETE"
        if result.get("incomplete_reason")
        else "NOT READY"
        if any(c["result"] == "UNSAT" for c in checks)
        else "REVIEW REQUIRED"
        if defects or any(f.get("verdict") == "uncertain" for f in result["global"])
        or partial
        or any(i["status"] == "question" for i in result["individual"])
        else "READY"
    )
    rev = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"],
        cwd=Path(__file__).parent,
        capture_output=True,
        text=True,
    )
    result["clarifications"] = [
        dict(defect_id=d["id"], ids=d["ids"], question=d["question"], options=d.get("options", []))
        for d in defects
    ]
    result["clarifications"] += [dict(ids=f["ids"], question=f["question"], options=f.get("options", []))
                                 for f in result["global"] if f.get("verdict") == "uncertain"]
    result["clarifications"] += [
        dict(ids=[i["id"]], question=i["reason"], options=[])
        for i in result["individual"]
        if i["status"] == "question" and not i.get("defect_ids")
    ]
    result.update(
        formal_rules=bounds,
        formal_checks=checks,
        scenarios=scenarios,
        defects=defects,
        commit=rev.stdout.strip() or "рабочая копия",
        sha256=hashlib.sha256(Path(path).read_bytes()).hexdigest(),
        summary=dict(
            total_requirements=len(rows),
            total_defects=len(defects),
            readiness=readiness,
            by_status=dict(Counter(d["status"] for d in defects)),
        ),
    )
    from .models import AuditResult, SourceRequirement
    result["requirements"] = [SourceRequirement.model_validate(row).model_dump() for row in rows]
    for cell in result["individual"]:
        source = lookup[cell["id"]]
        cell["source_id"] = source["source_id"]
    incomplete = result.get("incomplete_reason") or partial or any(
        finding.get("verdict") == "unsupported" for finding in result["global"]
    )
    if incomplete:
        result["summary"]["readiness"] = "INCOMPLETE"
    result.update(
        metadata=dict(schema_version=1, agent_version=result["version"], model=result["model"],
                      created_at=result["date"], commit=result["commit"]),
        source_tables=[table for b in blocks.values() for table in b.get("tables", [])],
        quality_matrix=result["individual"], global_checks=result["global"],
        formal_proofs=result["formal_checks"], proposed_changes=[],
        versions=[dict(sha256=result["sha256"], document=result["document"])],
        execution_status="partial" if incomplete else "completed",
    )
    AuditResult.model_validate(result)
    return result
