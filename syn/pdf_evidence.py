"""Attach strictly source-grounded PDF coordinates to audit evidence."""

import re
from pathlib import Path

import pymupdf


PAGE_RANGE = re.compile(r"стр\.\s*(\d+)(?:\s*[–-]\s*(\d+))?", re.I)


def _cited_pages(location, page_count):
    match = PAGE_RANGE.search(location or "")
    if not match:
        return []
    first = int(match.group(1))
    last = int(match.group(2) or first)
    if first < 1 or last < first or last > page_count or last - first > 5:
        return []
    return range(first - 1, last)


def _boxes_for_quote(doc, quote, location):
    if not quote or len(quote) > 12000:
        return []
    boxes = []
    for page_index in _cited_pages(location, doc.page_count):
        page = doc[page_index]
        try:
            rectangles = page.search_for(quote)
        except (ValueError, RuntimeError):
            rectangles = []
        for rect in rectangles:
            # PyMuPDF text coordinates are top-left based. Apply page rotation so
            # the normalized rectangles match the visible PDF.js page orientation.
            visible = rect * page.rotation_matrix if page.rotation else rect
            width, height = page.rect.width, page.rect.height
            if width <= 0 or height <= 0:
                continue
            x0 = max(0.0, min(1.0, visible.x0 / width))
            y0 = max(0.0, min(1.0, visible.y0 / height))
            x1 = max(x0, min(1.0, visible.x1 / width))
            y1 = max(y0, min(1.0, visible.y1 / height))
            boxes.append({
                "page_number": page_index + 1,
                "x": round(x0, 6), "y": round(y0, 6),
                "width": round(x1 - x0, 6), "height": round(y1 - y0, 6),
            })
    return boxes


def attach_pdf_evidence(path, result):
    """Add page and rectangle metadata; unmatched citations stay unhighlighted."""
    if Path(path).suffix.lower() != ".pdf":
        return result
    requirements = {row["id"]: row for row in result.get("requirements", [])}
    matrix = result.get("quality_matrix", result.get("individual", []))
    checks = result.get("formal_checks", [])
    pdf_evidence = []
    with pymupdf.open(path) as doc:
        affected_ids = {
            requirement_id
            for item in [*result.get("defects", []), *result.get("clarifications", [])]
            for requirement_id in item.get("ids", [])
        }
        for requirement_id, requirement in requirements.items():
            quote = requirement.get("exact_quote") or requirement.get("quote", "")
            location = requirement.get("location", "")
            boxes = _boxes_for_quote(doc, quote, location)
            cells = [cell for cell in matrix if cell.get("id") == requirement_id]
            pdf_evidence.append({
                "id": requirement_id,
                "requirement_id": requirement_id,
                "defect_id": None,
                "page_number": boxes[0]["page_number"] if boxes else None,
                "exact_quote": quote,
                "quote": quote,
                "location": location,
                "bounding_boxes": boxes,
                "severity": None,
                "criterion": ", ".join(dict.fromkeys(cell.get("criterion", "") for cell in cells if cell.get("criterion"))) or None,
                "method": "Source match",
                "kind": "requirement",
                "status": "linked_to_finding" if requirement_id in affected_ids else "scanned",
                "reason": "Источник требования найден в исходном PDF." if boxes else "Точная координата источника не подтверждена.",
            })
        for defect in result.get("defects", []):
            ids = set(defect.get("ids", []))
            linked_cells = [
                cell for cell in matrix
                if cell.get("id") in ids and defect.get("id") in cell.get("defect_ids", [])
            ]
            criterion = defect.get("criterion") or defect.get("type")
            if linked_cells:
                criterion = linked_cells[0].get("criterion", criterion)
            is_z3 = any(
                check.get("result") == "UNSAT" and set(check.get("ids", [])) == ids
                for check in checks
            )
            method = defect.get("method") or ("Z3" if is_z3 else "LLM")
            for evidence in defect.get("evidence", []):
                requirement_id = evidence.get("requirement_id") or evidence.get("id")
                quote = evidence.get("exact_quote") or evidence.get("quote", "")
                source = requirements.get(requirement_id, {})
                boxes = _boxes_for_quote(doc, quote, evidence.get("location", source.get("location", "")))
                evidence.update(
                    requirement_id=requirement_id,
                    defect_id=defect.get("id"),
                    page_number=boxes[0]["page_number"] if boxes else None,
                    exact_quote=quote,
                    bounding_boxes=boxes,
                    severity=defect.get("severity"),
                    criterion=criterion,
                    method=method,
                )
                pdf_evidence.append({
                    **evidence,
                    "kind": "defect",
                    "status": defect.get("status"),
                    "reason": defect.get("reason", ""),
                })
        for clarification in result.get("clarifications", []):
            defect_id = clarification.get("defect_id")
            defect = next((d for d in result.get("defects", []) if d.get("id") == defect_id), {})
            for requirement_id in clarification.get("ids", []):
                source = requirements.get(requirement_id, {})
                quote = source.get("quote", "")
                boxes = _boxes_for_quote(doc, quote, source.get("location", ""))
                record = {
                    "id": requirement_id, "requirement_id": requirement_id,
                    "defect_id": defect_id, "page_number": boxes[0]["page_number"] if boxes else None,
                    "exact_quote": quote, "quote": quote, "location": source.get("location", ""),
                    "bounding_boxes": boxes, "severity": defect.get("severity", "medium"),
                    "criterion": defect.get("criterion") or defect.get("type") or "Уточнение",
                    "method": defect.get("method", "Rule Engine"),
                    "kind": "clarification", "status": "question",
                    "reason": clarification.get("question", "Нужно уточнение"),
                }
                pdf_evidence.append(record)
    result["pdf_evidence"] = pdf_evidence
    result["pdf_evidence_version"] = 1
    return result

