"""Параллельное извлечение требований с цитатами из исходных фрагментов."""
import re
from concurrent.futures import ThreadPoolExecutor, as_completed

from .evidence_quality import protect_summary
from .structured import ask_object, selection_schema
from .models import ExtractedRequirement
from .concurrency import audit_worker_count
from .anchors import attach_standalone_source_ids

LABEL = re.compile(r"^(?:[-*]\s*)?(?:\*\*)?([A-ZА-Я]{1,8}[-–]\d+)\b", re.I)
HTTP_LABEL = re.compile(r"^(?:\*\*)?(\d{3})[.)]", re.I)


def _original_label(text):
    match = LABEL.match(text)
    if match:
        return match[1]
    status = HTTP_LABEL.match(text.lstrip("-* "))
    return f"HTTP-{status[1]}" if status else None


def _table_cells(text):
    if not text.strip().startswith("|"):
        return None
    return [cell.strip().strip("`") for cell in text.strip().strip("|").split("|")]


def _markdown_sources(blocks):
    """Select requirement-bearing Markdown sections and normalize table rows."""
    table_kind = None
    table_indexes = {}
    result = []
    for block in blocks:
        text = block["text"].strip()
        lower = text.casefold()
        cells = _table_cells(text)
        if cells is not None:
            if all(re.fullmatch(r":?-{2,}:?", cell.replace(" ", "")) for cell in cells):
                continue
            if "исходные условия" in lower and "ожидаемый результат" in lower:
                table_kind = "acceptance"
                table_indexes[table_kind] = 0
                continue
            if "parameter" in lower and "db field" in lower:
                table_kind = "api_request" if "mandatory" in lower or "size" in lower else "api_response"
                table_indexes[table_kind] = 0
                continue
            if "поле" in lower and "значение" in lower:
                table_kind = "api_metadata" if "часть b" in block.get("section_path", "").casefold() else None
                table_indexes["api_metadata"] = 0
                continue
            if table_kind:
                index = table_indexes.get(table_kind, 0) + 1
                table_indexes[table_kind] = index
                if table_kind == "acceptance" and len(cells) >= 3:
                    summary = f"Условия: {cells[0]}; действие: {cells[1]}; ожидаемый результат: {cells[2]}"
                    original_id = f"AC-{index}"
                elif table_kind in {"api_request", "api_response"} and len(cells) >= 3:
                    summary = "; ".join(value for value in cells if value)
                    original_id = f"API-{cells[0]}" if cells[0] else f"API-{index}"
                elif table_kind == "api_metadata" and len(cells) >= 2:
                    key, value = cells[0].strip("* "), cells[1]
                    if key.casefold() not in {"description", "rest type", "authorization", "url type", "request url"}:
                        continue
                    summary = f"{key}: {value or 'не указано'}"
                    original_id = "API-" + re.sub(r"[^A-Za-z0-9]+", "-", key).strip("-").upper()
                else:
                    continue
                result.append(dict(block, extraction_method="table_rule", original_id=original_id,
                                   summary=summary))
            continue

        table_kind = None
        if text.startswith(("#", "---", "```")):
            continue
        section_path = block.get("section_path", block.get("section", "")).casefold()
        lower_section = block.get("section", "").casefold()
        if any(token in section_path for token in ("ревью требований", "блок согласующих", "общие сведения")):
            continue
        if any(token in lower for token in ("заполняются тестировщиками", "не используются.", "учебный контур")):
            continue
        relevant_section = any(token in section_path for token in (
            "функциональные требования", "нефункциональные требования", "требования к данным",
            "требования к интеграции", "логика работы метода", "особые правила", "критерии приемки",
            "query-параметры", "request body", "ответ", "статусы"
        ))
        if not relevant_section or text.startswith(("{", "}", "curl ")):
            if not (text.startswith("{") and '"result"' in text and "часть b. rest api" in section_path):
                continue
            label = "API-ERROR-EXAMPLE" if "error" in text.casefold() else "API-OK-EXAMPLE"
            result.append(dict(block, extraction_method="table_rule", original_id=label,
                               summary="Пример тела ответа API: " + text))
            continue
        if re.fullmatch(r"(?:\*\*)?(?:\d{3}|или)\.?\*{0,2}", text, re.I):
            continue
        result.append(block)
    return result


def extract_sources(blocks, llm, progress=None):
    progress = progress or (lambda completed, total: None)
    if blocks and any(block.get("markdown_source") for block in blocks):
        selected = _markdown_sources(blocks)
        if selected:
            rows = []
            for block in selected:
                rows.append(dict(
                    id=f"R{len(rows) + 1:03}",
                    original_id=block.get("original_id") or _original_label(block["text"]),
                    source_id=block["id"],
                    quote=block["text"],
                    summary=block.get("summary", block["text"]),
                    location=block["location"],
                    section=block.get("section", ""),
                    section_path=block.get("section_path", block.get("section", "")),
                    extraction_method=block.get("extraction_method", "section_rule"),
                ))
            progress(1, 1)
            return rows
    blocks, attached_ids = attach_standalone_source_ids(blocks)
    labeled, candidates = [], []
    label_chars = 0
    substantive_chars = 0
    for block in blocks:
        anchor = LABEL.match(block["text"])
        if not block["text"].lstrip().startswith(("#", "---", "```")):
            substantive_chars += len(block["text"])
        original_id = anchor[1] if anchor else attached_ids.get(block["id"])
        if original_id:
            label_chars += len(block["text"])
            row = ExtractedRequirement.model_validate(dict(
                quote=block["text"], summary=block["text"], source_id=block["id"],
                original_id=original_id,
            )).model_dump()
            labeled.append(dict(row, location=block["location"], section=block["section"],
                                extraction_method="source_label"))
        elif not block["text"].lstrip().startswith(("#", "---", "```")):
            candidates.append(block)

    # Numbered requirements already provide explicit source anchors. Spend model
    # calls only on unlabelled prose and use larger prompts with the local model.
    if (getattr(llm, "supports_json_schema", False) and len(labeled) >= 12
            and substantive_chars and label_chars / substantive_chars >= 0.78):
        # Preserve unlabelled paragraphs as global context; the model need not
        # reclassify a document whose explicit requirements are already numbered.
        candidates = []
    batch_size = 15 if getattr(llm, "supports_json_schema", False) else 5
    batches = [candidates[start:start + batch_size]
               for start in range(0, len(candidates), batch_size)]
    results = []
    if batches:
        results = [None] * len(batches)
        worker_count = audit_worker_count(llm)
        with ThreadPoolExecutor(max_workers=worker_count) as workers:
            futures = {workers.submit(_extract_batch, batch, llm): index
                       for index, batch in enumerate(batches)}
            for completed, future in enumerate(as_completed(futures), 1):
                results[futures[future]] = future.result()
                progress(completed, len(batches))
    else:
        progress(1, 1)
    rows = labeled + [row for batch_rows in results for row in batch_rows]
    source_order = {block["id"]: index for index, block in enumerate(blocks)}
    rows.sort(key=lambda row: source_order[row["source_id"]])
    if not rows:
        raise ValueError("Не найдено требований")
    return [dict(row, id=f"R{index:03}") for index, row in enumerate(rows, 1)]


def _extract_batch(batch, llm):
    sources = {b["id"]: b for b in batch}
    inputs = [{k: b[k] for k in ("id", "section", "text")} for b in batch]
    response = ask_object(llm,
        'Выбери фрагменты, содержащие требования или условия. Верни объект с массивом '
        'requirements. Для каждого выбранного элемента запиши source_id из поля id, '
        'краткий summary на русском. Можно добавить actor, action, trigger, exception, '
        'time_scope, entity, type, constraints и dependencies. Не переписывай цитаты. '
        'Если требований нет, верни пустой массив.', inputs, selection_schema(list(sources)))
    selections = response.get("requirements")
    if not isinstance(selections, list):
        raise ValueError("Модель не вернула массив выбранных источников")
    selected = {}
    for item in selections:
        if not isinstance(item, dict) or not isinstance(item.get("source_id"), str) or item["source_id"] not in sources:
            raise ValueError("Неизвестный ID выбранного источника")
        selected.setdefault(item["source_id"], item)
    rows = []
    for block in batch:
        anchor = LABEL.match(block["text"])
        item = selected.get(block["id"])
        if item is None and not anchor:
            continue
        fields = {k: v for k, v in (item or {}).items() if k in ExtractedRequirement.model_fields}
        # Some models emit optional array fields as a string or null despite
        # the requested schema. Normalize those values so one malformed
        # optional field does not stop extraction of the whole document.
        for key in ("constraints", "dependencies"):
            value = fields.get(key)
            if value is None:
                fields[key] = []
            elif isinstance(value, str):
                fields[key] = [value] if value.strip() else []
            elif not isinstance(value, list):
                fields[key] = [str(value)]
            else:
                fields[key] = [
                    item if isinstance(item, str) else str(item)
                    for item in value if item is not None
                ]
        fields.update(quote=block["text"], source_id=block["id"], original_id=anchor[1] if anchor else None)
        fields["summary"] = fields.get("summary") or block["text"]
        row = ExtractedRequirement.model_validate(fields).model_dump()
        protect_summary(row)
        rows.append(dict(row, location=block["location"], section=block["section"],
                         extraction_method="model" if item is not None else "source_label"))
    return rows
