"""Сборка абзацев PDF со ссылкой на фактические страницы."""
import re
import pymupdf


def paragraphs(path):
    result = []
    tables = {}
    with pymupdf.open(path) as doc:
        previous = None
        for page_number, page in enumerate(doc, 1):
            if not page.get_text().strip():
                raise ValueError(f"Страница {page_number} не содержит текста. Требуется OCR.")
            for table in page.find_tables().tables:
                tables.setdefault(page_number, []).append({
                    "bbox": list(table.bbox), "cells": table.extract()
                })
            for block in page.get_text("dict", sort=True)["blocks"]:
                for line in block.get("lines", []):
                    text = "".join(span["text"] for span in line["spans"]).strip()
                    if not text:
                        continue
                    x, y, _, bottom = line["bbox"]
                    if text.isdecimal() and (y > page.rect.height * .92 or bottom < page.rect.height * .08):
                        continue
                    starts_item = re.match(r"^(?:[A-ZА-Я]+[-–]\d+\b|\d+[.)]\s|[-•]\s)", text, re.I)
                    join = False
                    if previous and not starts_item:
                        px, py, old_bottom, old_page = previous
                        if page_number == old_page:
                            join = -3 < x - px <= bottom - y + 1 and py < y and -.5 < y - old_bottom < (bottom - y) * .65
                        else:
                            join = text[0].islower() and result[-1]["text"][-1] not in ".!?"
                    if join:
                        result[-1]["text"] += " " + text
                        result[-1]["end_page"] = page_number
                        result[-1]["positions"].append(dict(page=page_number, bbox=list(line["bbox"])))
                    else:
                        result.append(dict(text=text, page=page_number, end_page=page_number,
                                           positions=[dict(page=page_number, bbox=list(line["bbox"]))]))
                    previous = x, y, bottom, page_number
    blocks = []
    for row in result:
        location = str(row["page"])
        if row["end_page"] != row["page"]:
            location += "–" + str(row["end_page"])
        blocks.append(dict(row, id=f"S{len(blocks)+1:04}", location="стр. " + location))
    for page_number, page_tables in tables.items():
        first = next((b for b in blocks if b["page"] <= page_number <= b["end_page"]), None)
        if first:
            first.setdefault("tables", []).extend(dict(t, page=page_number) for t in page_tables)
    return blocks
