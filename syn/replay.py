"""Сравнение повторных операций по ключу, эффекту и общему моменту времени."""
from dataclasses import dataclass
from itertools import combinations
import re

DURATION = r"(?P<count>[1-9]\d*) (?P<unit>час(?:а|ов)?|минут(?:ы|у|а)?)"
WINDOW = rf"в течение {DURATION} после (?:первого )?успешного выполнения"
EFFECT = r"(?P<effect>(?P<negative>не )?должен создавать (?P<object>новое списание|новое начисление))"
KEY = r"с тем же (?P<key>идентификатором операции|requestId)"
REQUEST = rf"(?:каждый )?повторный запрос {KEY}"
GUARD = r"(?:, если (?P<balance>остаток достаточен|остаток недостаточен))?"
POLICY = [re.compile(REQUEST + " " + body + GUARD + r"\.?", re.I)
          for body in (WINDOW + " " + EFFECT, EFFECT + " " + WINDOW)]
RETURN = r"(?P<returned>возвращает исходный (?P<result>[a-zA-Z][a-zA-Z0-9_]*))"
NO_WRITE = r"(?P<effect>без нового списания|, новое списание отсутствует)"
API = re.compile(rf"при повторном успешном запросе {KEY} в пределах {DURATION} API {RETURN}\s*{NO_WRITE}{GUARD}\.?", re.I)
EXAMPLE = re.compile(rf"повтор успешного запроса {KEY} спустя {DURATION} {RETURN}\s*{NO_WRITE}{GUARD}\.?", re.I)


@dataclass
class Rule:
    row: dict
    kind: str
    match: re.Match

    @property
    def seconds(self):
        return int(self.match["count"]) * (3600 if self.match["unit"].lower().startswith("час") else 60)

    @property
    def forbidden(self):
        return self.kind != "policy" or bool(self.match["negative"])

    @property
    def effect(self):
        if self.kind == "policy":
            return self.match["effect"]
        return self.match[0][self.match.start("returned"):self.match.end("effect")]


def overlap(a, b):
    if a.kind == "example" or b.kind == "example":
        point, window = (a, b) if a.kind == "example" else (b, a)
        # A point on an unspecified inclusive/exclusive boundary is inconclusive.
        return point.seconds if point.seconds < window.seconds else None
    return min(a.seconds, b.seconds) // 2


def transfer_contracts(blocks):
    """Associate each source with its enclosing HTTP endpoint in document order."""
    routes = {}
    contracts = {}
    route = None
    previous_section = None
    for block in blocks:
        section = block.get("section", "")
        if section != previous_section:
            route = None
        previous_section = section
        text = block.get("text", block.get("quote", "")).strip()
        heading = text.lstrip("# ").strip()
        if re.fullmatch(r"(?:POST|GET|PUT|PATCH|DELETE) /\S+", heading):
            route = heading
        elif re.fullmatch(r"(?:POST|GET|PUT|PATCH|DELETE) /\S+", section):
            route = section
        routes[block.get("source_id", block.get("id"))] = route
        if route and route.startswith("POST ") and re.match(r"созда[её]т перевод\.", text, re.I):
            key = re.search(r"тело запроса содержит [^.]*\brequestId\b", text, re.I)
            result = re.search(r"при успехе возвращает [^.]*? и (\w+)\.", text, re.I)
            if key and result:
                contracts.setdefault(result[1], set()).add(route)
    return routes, contracts


def cross_layer_scope(policy, observation, routes, contracts):
    section = policy.row.get("section", "")
    if not re.fullmatch(r"(?:\d+\.\s*)?Функциональные требования", section, re.I):
        return False
    compatible = contracts.get(observation.match["result"], set())
    if len(compatible) != 1:
        return False
    if observation.kind == "api":
        return routes.get(observation.row.get("source_id")) in compatible
    return bool(re.fullmatch(r"(?:\d+\.\s*)?Критерии при[её]мки", observation.row.get("section", ""), re.I))


def replay_findings(rows, strip_label, blocks=None):
    rules = []
    routes, contracts = transfer_contracts(rows if blocks is None else blocks)
    for row in rows:
        statement = strip_label.sub("", row["quote"]).strip()
        for kind, pattern in [*(("policy", p) for p in POLICY), ("api", API), ("example", EXAMPLE)]:
            match = pattern.fullmatch(statement)
            if match:
                rules.append(Rule(row, kind, match))
                break

    findings = []
    for a, b in combinations(rules, 2):
        if a.forbidden == b.forbidden:
            continue
        policy, other = (b, a) if a.forbidden else (a, b)
        if other.kind == "policy":
            if (a.row.get("section") != b.row.get("section")
                    or any(a.match[k].casefold() != b.match[k].casefold() for k in ("key", "object"))):
                continue
        elif (policy.match["object"].casefold() != "новое списание"
              or not cross_layer_scope(policy, other, routes, contracts)):
            continue
        guards = {r.match["balance"].casefold() for r in (a, b) if r.match["balance"]}
        seconds = overlap(a, b)
        if len(guards) > 1 or seconds is None:
            continue
        scenario = f"Через {seconds} с после первой успешной операции поступает запрос с тем же идентификатором"
        if guards:
            scenario += ", " + next(iter(guards))
        descriptions = [f"По {r.row.get('original_id') or r.row['id']} — «{r.effect}»" for r in (a, b)]
        reason = scenario + ". " + ". ".join(descriptions) + "."
        findings.append(dict(ids=[a.row["id"], b.row["id"]], type="Повторная операция",
                             method="replay_rule", verdict="supported", severity="high", reason=reason,
                             question=f"Должен ли повторный запрос создавать {policy.match['object']}?",
                             steps=["Выполнить первую операцию успешно.", scenario + ".",
                                    "Сравнить предписанные эффекты повторного запроса."]))
    return findings
