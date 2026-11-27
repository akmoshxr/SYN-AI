import base64
import copy
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf
from fastapi.testclient import TestClient

from backend import main
from syn.core import parse
from syn.analysis import enrich, local_audit


AUDIT_ID = "11111111-1111-4111-8111-111111111111"
VERSION_ID = "22222222-2222-4222-8222-222222222222"
DOCUMENT_ID = "33333333-3333-4333-8333-333333333333"
NEW_AUDIT_ID = "44444444-4444-4444-8444-444444444444"
PDF_PATH = Path(__file__).parents[1] / "examples" / "syn_test_requirements.pdf"
PDF_BYTES = PDF_PATH.read_bytes()
PDF_BLOCK = next(block for block in parse(PDF_PATH) if block["text"].startswith("F-02."))
QUOTE = PDF_BLOCK["text"]


class FakeRevisionModel:
    supports_json_schema = True

    def ask(self, instructions, payload, *, schema=None, max_tokens=None):
        self.payload = payload
        return {"patches": [{
            "source_quote": QUOTE,
            "replacement": "F-02. Максимальная сумма одного перевода составляет уточнённое значение.",
            "reason": "Зафиксировать согласованное ограничение.",
            "defect_id": "DEF-001",
        }], "unresolved": []}


class DocumentReviewIntegration(unittest.TestCase):
    def setUp(self):
        self.revision_model = FakeRevisionModel()
        self.rpc_calls = []
        self.run_sources = []
        self.previous_version = None
        self.previous_result = None
        self.audit_row = {
            "id": AUDIT_ID, "created_at": "2026-11-27T10:00:00Z",
            "version": {"id": VERSION_ID, "name": "syn_test_requirements.pdf",
                        "version": 1, "document_id": DOCUMENT_ID},
            "result": {
                "requirements": [{"id": "R1", "original_id": "F-02", "summary": QUOTE,
                                  "quote": QUOTE, "source_id": PDF_BLOCK["id"],
                                  "location": PDF_BLOCK["location"]}],
                "defects": [{"id": "DEF-001", "ids": ["R1"], "type": "Граница перевода",
                             "severity": "critical", "status": "verified_defect",
                             "reason": "Требуется согласовать предел.",
                             "question": "Какое значение должно действовать?",
                             "evidence": [{"id": "R1", "location": PDF_BLOCK["location"], "quote": QUOTE}]}],
                "quality_matrix": [], "formal_checks": [], "scenarios": [],
                "clarifications": [{"defect_id": "DEF-001", "ids": ["R1"],
                                     "question": "Какое значение должно действовать?", "options": []}],
                "summary": {"readiness": "NOT READY", "total_defects": 1},
            },
        }
        self.remote_patch = patch.object(main, "remote", side_effect=self.fake_remote)
        self.remote_patch.start()
        main.app.dependency_overrides[main.identity] = lambda: ("test-session-token", "test-owner")
        self.addCleanup(self.cleanup)
        self.client = TestClient(main.app)

    def cleanup(self):
        main.app.dependency_overrides.pop(main.identity, None)
        self.remote_patch.stop()

    def fake_remote(self, method, path, token=None, *, privileged=False, headers=None, **kwargs):
        params = kwargs.get("params", {})
        if method == "GET" and path == "/rest/v1/syn_audits":
            if params.get("version_id") and self.previous_result is not None:
                return [{"id": "previous-audit", "result": self.previous_result}]
            return [self.audit_row]
        if method == "GET" and path == "/rest/v1/syn_answers":
            return []
        if method == "GET" and path == "/rest/v1/syn_versions":
            if "source" in params.get("select", ""):
                return [{"source": "\\x" + PDF_BYTES.hex()}]
            if params.get("document_id") and self.previous_version:
                return [self.previous_version]
            return []
        if method == "GET" and path == "/rest/v1/syn_documents":
            return [{"id": DOCUMENT_ID}]
        if method == "POST" and path == "/rest/v1/rpc/syn_save_audit":
            self.rpc_calls.append(kwargs["json"])
            return NEW_AUDIT_ID
        raise AssertionError(f"Unexpected mocked Supabase request: {method} {path}")

    def test_pdf_source_and_review_data_are_authorized_and_grounded(self):
        source = self.client.get(f"/api/audits/{AUDIT_ID}/source")
        self.assertEqual(source.status_code, 200)
        self.assertEqual(source.content, PDF_BYTES)
        self.assertIn("attachment", source.headers["content-disposition"])

        data = self.client.get(f"/api/audits/{AUDIT_ID}/review-data")
        self.assertEqual(data.status_code, 200)
        evidence = data.json()["pdf_evidence"]
        scanned = next(item for item in evidence if item["kind"] == "requirement")
        self.assertEqual(scanned["requirement_id"], "R1")
        self.assertTrue(scanned["bounding_boxes"])
        located = next(item for item in evidence if item["kind"] == "defect")
        self.assertEqual(located["requirement_id"], "R1")
        self.assertEqual(located["defect_id"], "DEF-001")
        self.assertEqual(located["exact_quote"], QUOTE)
        self.assertEqual(located["page_number"], 1)
        self.assertTrue(located["bounding_boxes"])
        self.assertEqual(data.json()["comparison"], None)

    def test_source_download_requires_a_session(self):
        override = main.app.dependency_overrides.pop(main.identity)
        try:
            anonymous = TestClient(main.app).get(f"/api/audits/{AUDIT_ID}/source")
        finally:
            main.app.dependency_overrides[main.identity] = override
        self.assertIn(anonymous.status_code, (401, 403))

    def test_review_compares_previous_and_current_audit(self):
        self.audit_row["version"]["version"] = 2
        self.previous_version = {"id": "previous-version", "version": 1, "name": "before.pdf"}
        self.previous_result = copy.deepcopy(self.audit_row["result"])
        self.previous_result["defects"].append({
            "id": "DEF-OLD", "ids": ["R1"], "type": "Сроки", "reason": "Устаревшее дополнительное замечание."
        })
        response = self.client.get(f"/api/audits/{AUDIT_ID}/review-data")
        self.assertEqual(response.status_code, 200, response.text)
        comparison = response.json()["comparison"]
        self.assertEqual(comparison["previous_version"], 1)
        self.assertEqual(comparison["current_version"], 2)
        self.assertEqual(comparison["resolved"], 1)
        self.assertEqual(comparison["remaining"], 1)

    def test_revision_uses_exact_user_scoped_finding_and_reaudits_saved_copy(self):
        with patch.object(main, "provider", return_value=self.revision_model):
            response = self.client.post(
                f"/api/audits/{AUDIT_ID}/revision-draft",
                json={"defect_id": "DEF-001", "avoid_replacements": []},
            )
        self.assertEqual(response.status_code, 200, response.text)
        draft = response.json()
        self.assertIn(QUOTE, draft["source_content"])
        self.assertIn("уточнённое значение", draft["content"])
        self.assertEqual(draft["applied"][0]["defect_id"], "DEF-001")
        self.assertEqual(self.revision_model.payload["findings"][0]["id"], "DEF-001")

        revised_bytes = draft["content"].encode("utf-8")

        def recheck(path, *, local=False, progress=None):
            content = Path(path).read_text(encoding="utf-8")
            self.run_sources.append(content)
            if progress:
                progress(74, "Критерии проверены повторно")
            return enrich(local_audit(path, reason="Правила локально проверены"), path)

        with patch.object(main, "MODE", "rules"), patch.object(main, "run", side_effect=recheck):
            started = self.client.post(
                "/api/audits/jobs",
                data={"document_id": DOCUMENT_ID},
                files={"file": (draft["filename"], revised_bytes, "text/markdown")},
            )
            self.assertEqual(started.status_code, 202, started.text)
            job_id = started.json()["job_id"]
            state = None
            for _ in range(100):
                state = self.client.get(f"/api/audits/jobs/{job_id}").json()
                if state["status"] in {"completed", "failed"}:
                    break
                time.sleep(0.03)

        self.assertEqual(state["status"], "completed", state)
        self.assertEqual(state["audit_id"], NEW_AUDIT_ID)
        self.assertEqual(len(self.run_sources), 1)
        self.assertIn("уточнённое значение", self.run_sources[0])
        self.assertEqual(base64.b64decode(self.rpc_calls[0]["p_source"]), revised_bytes)

    def test_review_navigation_is_wired_to_exact_box_page(self):
        script = self.client.get("/static/workspace.js")
        self.assertEqual(script.status_code, 200)
        self.assertIn("selectReviewEvidence", script.text)
        self.assertIn("renderReviewPage(firstBox.page_number)", script.text)
        self.assertIn("reviewView(true)", script.text)
        self.assertIn("aria-label=\"Оригинал документа и результаты анализа\"", script.text)
        self.assertIn("page='audit';reviewData=null", script.text)
        self.assertIn("function reviewPageCoverageMarkup()", script.text)
        self.assertIn("for(const [itemIndex,item] of items.entries())for(const [evidenceIndex,evidence]", script.text)
        self.assertLess(script.text.index("auditOverview(r)"), script.text.index("Все найденные замечания и вопросы"))
        self.assertIn("openDocumentReview()", script.text)

