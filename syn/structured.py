"""Ограничения JSON при генерации на локальной модели. Сервер всё равно валидирует ответ."""


def ask_object(llm, prompt, payload, schema):
    if getattr(llm, "supports_json_schema", False):
        return llm.ask(prompt, payload, schema=schema)
    return llm.ask(prompt, payload)


def record(properties):
    return dict(type="object", properties=properties, required=list(properties),
                additionalProperties=False)


def array(items):
    return dict(type="array", items=items)


def selection_schema(ids):
    # Free-form semantic attributes remain optional. The only crucial choice is a source.
    row = record(dict(source_id={"type":"string", "enum":ids}, summary={"type":"string"}))
    for field in ("actor", "entity", "action", "trigger", "exception", "time_scope", "type"):
        row["properties"][field] = {"type":["string", "null"]}
    for field in ("constraints", "dependencies"):
        row["properties"][field] = array({"type":"string"})
    return record(dict(requirements=dict(array(row), maxItems=len(ids))))


def finding_schema(ids):
    string = {"type":"string"}
    finding = record({
        "ids": dict(array({"type": "string", "enum": ids}), minItems=min(2, len(ids)), maxItems=min(4, len(ids))),
        "type": string,
        "severity": {"type": "string", "enum": ["critical", "high", "medium", "low"]},
        "reason": string,
        "question": string,
    })
    # Keep the semantic pass bounded; deterministic checks and the requirement
    # matrix cover the remaining surface without asking the small local model
    # to generate an unbounded list.
    return record(dict(findings=dict(array(finding), maxItems=min(4, max(4, 2 * len(ids))))))


def review_schema(count, ids):
    string = {"type": "string"}
    anchor = record(dict(id={"type":"string", "enum":list(ids)}, condition=string, action=string))
    review = record(dict(index={"type":"integer", "minimum":0, "maximum":count-1},
                         verdict={"type":"string", "enum":["supported","uncertain","reject"]},
                         reason=string, question=string, steps=array(string), options=array(string),
                         anchors=array(anchor)))
    return record(dict(reviews=dict(array(review), minItems=count, maxItems=count)))
