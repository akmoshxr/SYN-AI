"""Краткий смысловой аудит с привязкой замечаний к исходным фрагментам."""

from typing import Literal
from pydantic import BaseModel, Field
from .core import parse
from .analysis import enrich, local_audit
from .runner import provider
from .review import verify
from .structured import ask_object, finding_schema


class Finding(BaseModel):
    ids: list[str] = Field(min_length=1)
    type: str = Field(min_length=1)
    severity: Literal["critical", "high", "medium", "low"]
    reason: str = Field(min_length=1)
    question: str = Field(min_length=1)


class Response(BaseModel):
    findings: list[Finding]


def express(path):
    data = local_audit(
        path,
        "Экспресс-аудит завершён. Для решения о готовности требуется полная матрица качества.",
    )
    llm = provider()
    rows = {r["id"]: r["quote"] for r in data["requirements"]}
    print("Модель проверяет согласованность требований…", flush=True)
    reply = ask_object(llm,
        "Проведи короткое ревью финансового ТЗ. Верни до 8 наиболее существенных замечаний. "
        "Для каждого укажи точные ID из входа, объясни наблюдаемую проблему и задай вопрос. "
        "Проверяй противоречия, непроверяемость и согласованность API. Ответ по-русски. "
        'JSON {"findings":[{"ids":["R001"],"type":"тип","severity":"critical|high|medium|low",'
        '"reason":"основание по цитатам","question":"уточняющий вопрос"}]}. Если замечаний нет, верни пустой список.',
        rows, finding_schema(list(rows)),
    )
    findings = Response.model_validate(reply).findings
    if any(not set(f.ids) <= rows.keys() for f in findings):
        raise ValueError("Модель указала неизвестный источник.")
    data["global"] = verify([f.model_dump() for f in findings], data["requirements"], llm, parse(path))
    data["model"] = llm.model
    data["mode"] = "express"
    return enrich(data, path)
