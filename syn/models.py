"""Контракт между моделью, движком правил, интерфейсом и файлами отчёта."""

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class ExtractedRequirement(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    original_id: str | None = None
    source_id: str = Field(min_length=1)
    quote: str = Field(min_length=1)
    summary: str = Field(min_length=1)
    actor: str | None = None
    entity: str | None = None
    action: str | None = None
    trigger: str | None = None
    exception: str | None = None
    time_scope: str | None = None
    type: str | None = None
    constraints: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)


class Extraction(BaseModel):
    requirements: list[ExtractedRequirement]


class SourceRequirement(ExtractedRequirement):
    model_config = ConfigDict(extra="allow", strict=True)
    id: str
    original_id: str | None = None
    source_id: str
    location: str = Field(min_length=1)
    quote: str = Field(min_length=1)
    summary: str = Field(min_length=1)


class Assessment(BaseModel):
    id: str
    criterion: str
    basis: str | None = None
    evidence_quote: str | None = None
    defect_ids: list[str] = Field(default_factory=list)
    source_id: str
    status: Literal["pass", "question", "defect", "na", "unsupported"]
    reason: str = Field(min_length=1)


class Evidence(BaseModel):
    id: str
    location: str
    quote: str
    requirement_id: str | None = None
    defect_id: str | None = None
    page_number: int | None = None
    exact_quote: str | None = None
    bounding_boxes: list[dict] = Field(default_factory=list)
    severity: str | None = None
    criterion: str | None = None
    method: str | None = None


class Defect(BaseModel):
    id: str
    ids: list[str] = Field(min_length=1)
    evidence: list[Evidence] = Field(min_length=1)
    severity: Literal["critical", "high", "medium", "low"]
    status: Literal["potential_defect", "verified_defect"]
    reason: str
    question: str


class AuditResult(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True)
    global_findings: list[dict] = Field(alias="global")
    formal_checks: list[dict]
    requirements: list[SourceRequirement] = Field(min_length=1)
    document: str
    metadata: dict
    quality_matrix: list[Assessment]
    global_checks: list[dict]
    formal_proofs: list[dict]
    scenarios: list[dict]
    clarifications: list[dict]
    proposed_changes: list[dict]
    versions: list[dict]
    summary: dict
    execution_status: Literal["partial", "completed"]
    individual: list[Assessment]
    defects: list[Defect]
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")

    @model_validator(mode="after")
    def check_references(self):
        lookup = {row.id: row for row in self.requirements}
        if len(lookup) != len(self.requirements):
            raise ValueError("Повторяющиеся идентификаторы требований")
        if any(row.id not in lookup for row in self.individual):
            raise ValueError("Оценка ссылается на неизвестное требование")
        from .core import CRITERIA
        keys = [(r.id, r.criterion) for r in self.quality_matrix]
        expected = {(rid, c) for rid in lookup for c in CRITERIA}
        if len(keys) != len(expected) or set(keys) != expected or self.individual != self.quality_matrix:
            raise ValueError("Некорректное покрытие матрицы качества")
        if any(r.source_id != lookup[r.id].source_id for r in self.quality_matrix):
            raise ValueError("Источник оценки расходится с реестром")
        if self.formal_proofs != self.formal_checks or self.global_checks != self.global_findings:
            raise ValueError("Разделы отчёта расходятся")
        for row in self.formal_proofs + self.global_checks + self.scenarios + self.clarifications:
            if not row.get("ids") or not set(row["ids"]) <= lookup.keys():
                raise ValueError("Неизвестная ссылка на требование")
        if self.summary["total_requirements"] != len(lookup) or self.summary["total_defects"] != len(self.defects):
            raise ValueError("Сводка расходится с реестром")
        defect_links = {d.id: set(d.ids) for d in self.defects}
        for cell in self.quality_matrix:
            if cell.evidence_quote is not None and (
                not cell.evidence_quote.strip() or cell.evidence_quote not in lookup[cell.id].quote
            ):
                raise ValueError("Цитата оценки не соответствует источнику")
            if any(cell.id not in defect_links.get(did, set()) for did in cell.defect_ids):
                raise ValueError("Оценка ссылается на чужое замечание")
        for defect in self.defects:
            if set(defect.ids) != {e.id for e in defect.evidence}:
                raise ValueError("Список доказательств не совпадает с источниками")
            for e in defect.evidence:
                if e.id not in lookup or (
                    lookup[e.id].quote,
                    lookup[e.id].location,
                ) != (e.quote, e.location):
                    raise ValueError("Источник карточки не подтверждён")
        return self
