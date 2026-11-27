"""Сопоставление наблюдаемых состояний продажи после явно названного события."""
import re
from itertools import combinations
from .replay import replay_findings

# Full sentences only. Unrecognised qualifiers, exceptions or time offsets
# are left to semantic review. Only immediate availability is compared.
STATE = re.compile(
    r"(?P<when>(?:после|при) [\w -]+?)\s*,?\s+(?P<entity>[а-яё-]+) "
    r"(?P<outcome>(?P<yes>(?:немедленно|сразу) (?:возвращается|поступает) в продажу|"
    r"(?:сразу|немедленно) доступ(?:ен|на|но|ны|ным|ной|ными) для покупки)|"
    r"(?:оста[её]тся )?недоступ(?:ен|на|но|ны|ным|ной|ными) для покупки"
    r"(?P<audience> другим(?:и)? клиент(?:ам|ами))?(?: (?:ещ[её]|в течение) (?:сутки|суток|часа|[1-9]\d* (?:часов|минут)))?)"
    r"[.!]?", re.I)
PREFIX = re.compile(r"^(?:[-*]\s*)?(?:\*\*)?[A-ZА-Я]+[-–]\d+(?:\*\*)?[.:]?\s*", re.I)


def state_comparisons(rows, blocks=None):
    states = []
    for row in rows:
        match = STATE.fullmatch(PREFIX.sub("", row["quote"]).strip())
        if match:
            states.append((row, match))
    assessed = set()
    findings = []
    for (left, a), (right, b) in combinations(states, 2):
        if left.get("section", "") != right.get("section", "") or a["entity"].casefold() != b["entity"].casefold():
            continue
        pair = [left["id"], right["id"]]
        assessed.add(frozenset(pair))
        if a["when"].casefold() != b["when"].casefold() or bool(a["yes"]) == bool(b["yes"]):
            continue
        if a["audience"] != b["audience"]:
            assessed.discard(frozenset(pair))
            continue
        reason = (f"Оба правила применяются при одном событии: «{a['when']}». "
                  f"Первое задаёт состояние «{a['entity']} {a['outcome']}», "
                  f"второе — «{b['entity']} {b['outcome']}». "
                  "При попытке покупки сразу после события требуется одновременно открыть и ограничить продажу.")
        findings.append(dict(ids=pair, type="Доступность покупки", severity="high",
                             verdict="supported", method="event_state_rule", reason=reason,
                             anchors=[dict(id=r["id"], condition=m["when"], action=m["outcome"])
                                      for r, m in ((left, a), (right, b))],
                             question=f"Должна ли быть доступна покупка сразу после события «{a['when']}»?",
                             steps=[a["when"], "Попытаться купить объект сразу после события.",
                                    f"{a['outcome']} / {b['outcome']}"]))
    for finding in replay_findings(rows, PREFIX, blocks):
        assessed.add(frozenset(finding["ids"]))
        findings.append(finding)
    return assessed, findings
