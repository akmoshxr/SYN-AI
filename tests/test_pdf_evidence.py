import tempfile
import unittest
from pathlib import Path

import pymupdf

from syn.pdf_evidence import attach_pdf_evidence
from syn.models import Evidence


class PdfEvidenceCoordinates(unittest.TestCase):
    def test_legacy_evidence_shape_still_validates(self):
        evidence = Evidence(id="R1", location="стр. 1", quote="Точный текст.")
        self.assertEqual(evidence.requirement_id, None)
        self.assertEqual(evidence.bounding_boxes, [])

    def test_exact_multiline_and_repeated_quotes_are_all_located(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "source.pdf"
            doc = pymupdf.open()
            page = doc.new_page(width=420, height=420)
            page.insert_text((45, 70), "Repeated exact quote 500000 KZT.")
            page.insert_text((45, 110), "Repeated exact quote 500000 KZT.")
            page.insert_text((45, 180), "Multi line phrase")
            page.insert_text((45, 196), "continues on next line.")
            doc.save(path)
            doc.close()

            result = {
                "requirements": [
                    {"id": "R1", "quote": "Repeated exact quote 500000 KZT.", "location": "стр. 1"},
                    {"id": "R2", "quote": "Multi line phrase continues on next line.", "location": "стр. 1"},
                ],
                "quality_matrix": [], "formal_checks": [], "clarifications": [],
                "defects": [{
                    "id": "DEF-001", "ids": ["R1", "R2"], "severity": "critical",
                    "status": "verified_defect", "type": "Согласованность",
                    "reason": "Правила конфликтуют.",
                    "evidence": [
                        {"id": "R1", "location": "стр. 1", "quote": "Repeated exact quote 500000 KZT."},
                        {"id": "R2", "location": "стр. 1", "quote": "Multi line phrase continues on next line."},
                    ],
                }],
            }
            attach_pdf_evidence(path, result)

        first, second = result["defects"][0]["evidence"]
        self.assertEqual(first["requirement_id"], "R1")
        self.assertEqual(first["defect_id"], "DEF-001")
        self.assertEqual(first["page_number"], 1)
        self.assertEqual(len(first["bounding_boxes"]), 2)
        self.assertEqual(len(second["bounding_boxes"]), 2)
        scanned = {item["requirement_id"]: item for item in result["pdf_evidence"] if item["kind"] == "requirement"}
        self.assertEqual(len(scanned["R1"]["bounding_boxes"]), 2)
        self.assertEqual(len(scanned["R2"]["bounding_boxes"]), 2)
        self.assertEqual(first["method"], "LLM")
        self.assertEqual(result["pdf_evidence_version"], 1)

    def test_unconfirmed_location_never_produces_highlight_boxes(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "source.pdf"
            doc = pymupdf.open()
            page = doc.new_page(width=420, height=420)
            page.insert_text((45, 70), "A visible source phrase.")
            doc.save(path)
            doc.close()
            result = {
                "requirements": [{"id": "R1", "quote": "Invented phrase.", "location": "стр. 1"}],
                "quality_matrix": [], "formal_checks": [], "clarifications": [],
                "defects": [{"id": "DEF-1", "ids": ["R1"], "severity": "medium",
                    "status": "potential_defect", "evidence": [
                        {"id": "R1", "quote": "Invented phrase.", "location": "стр. 1"}
                    ]}],
            }
            attach_pdf_evidence(path, result)
        self.assertEqual(result["defects"][0]["evidence"][0]["bounding_boxes"], [])
        self.assertIsNone(result["defects"][0]["evidence"][0]["page_number"])

