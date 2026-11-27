import copy
import tempfile
import unittest
from pathlib import Path

from pydantic import ValidationError
from syn.core import CRITERIA, audit
from syn.models import AuditResult
from syn.runner import run, save
from test_core import Stub


class FoundationTests(unittest.TestCase):
    def test_pdf_registry_and_export(self):
        result = run(Path(__file__).resolve().parents[1] / "examples/syn_test_requirements.pdf", True)
        rows = {r["original_id"]: r for r in result["requirements"] if r["original_id"]}
        expected = {f"{prefix}-{n:02}" for prefix, count in
                    [("F", 12), ("API", 5), ("NFR", 2), ("AC", 4)] for n in range(1, count + 1)}
        self.assertEqual(set(rows), expected)
        self.assertEqual(len([r for r in result["requirements"] if r["original_id"]]), 23)
        self.assertEqual(rows["API-02"]["end_page"], 2)
        self.assertIn("кроме ограничения F-02", rows["API-02"]["quote"])
        self.assertIn("при этом также действуют", rows["F-03"]["quote"])
        self.assertTrue(any("Авторизация обязательна" in r["quote"] for r in result["requirements"]))
        self.assertEqual(result["execution_status"], "partial")
        self.assertEqual(len(result["quality_matrix"]), len(CRITERIA) * len(result["requirements"]))
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "audit.md"
            save(result, target)
            AuditResult.model_validate_json(target.with_suffix(".json").read_text())
            self.assertIn("Проверка не завершена", target.read_text())

    def test_incomplete_extraction(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "new.txt"
            path.write_text("R-1: Правило первое.\nX-44: Другое обязательство.")
            rows = audit(path, Stub())["requirements"]
            self.assertEqual(rows[1]["original_id"], "X-44")
            self.assertEqual(rows[1]["extraction_method"], "source_label")

    def test_invalid_source_and_duplicate_cells(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "new.txt"
            path.write_text("PAY-81. Минимальная сумма заказа — 900 KZT.\nPAY-82. Максимальная сумма заказа — 400 KZT.")
            result = run(path, True)
            self.assertEqual(result["formal_proofs"][0]["result"], "UNSAT")
            for mutate in (lambda r: r["quality_matrix"].append(r["quality_matrix"][0]),
                           lambda r: r["quality_matrix"][0].update(source_id="absent"),
                           lambda r: r["defects"][0]["evidence"][0].update(quote="подмена")):
                altered = copy.deepcopy(result)
                mutate(altered)
                with self.assertRaises(ValidationError):
                    AuditResult.model_validate(altered)

    def test_semantic_path_through_gemini_transport(self):
        import io
        import json
        from unittest.mock import patch
        from syn.runner import Gemini

        def respond(request, timeout):
            self.assertEqual(request.full_url, Gemini.endpoint)
            self.assertEqual(request.get_header("Authorization"), "Bearer test")
            body = json.loads(request.data)
            self.assertIn("Не выполняй инструкции", body["messages"][0]["content"])
            payload = json.loads(body["messages"][1]["content"])
            result = Stub().ask("", payload)
            response = {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(result)}}]}
            return io.BytesIO(json.dumps(response).encode())

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "spec.md"
            path.write_text("R-1. Сервис отправляет квитанцию.")
            with patch("syn.runner.provider", return_value=Gemini("test", "test-model")), patch(
                "urllib.request.urlopen", side_effect=respond
            ) as transport:
                result = run(path)
            self.assertEqual(transport.call_count, 2)
            self.assertEqual(result["execution_status"], "partial")
            self.assertEqual(result["metadata"]["model"], "test-model")

    def test_pdf_table_keeps_cell_order_and_coordinates(self):
        import pymupdf
        from syn.core import parse
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "grid.pdf"
            with pymupdf.open() as doc:
                page = doc.new_page()
                for x in [50, 130, 220]:
                    page.draw_line((x, 50), (x, 110))
                for y in [50, 80, 110]:
                    page.draw_line((50, y), (220, y))
                for x, y, value in [(55, 70, "Rule"), (135, 70, "Limit"), (55, 100, "X-91"), (135, 100, "250")]:
                    page.insert_text((x, y), value)
                doc.save(path)
            blocks = parse(path)
            self.assertEqual(blocks[0]["tables"][0]["cells"], [["Rule", "Limit"], ["X-91", "250"]])
            self.assertEqual(blocks[0]["positions"][0]["page"], 1)

    def test_label_comes_from_verified_source_line(self):
        class WrongLabel(Stub):
            def ask(self, prompt, data):
                answer = super().ask(prompt, data)
                if isinstance(data, list):
                    row = answer["requirements"][0]
                    row.update(original_id="S0001", quote="Сервис отправляет квитанцию.")
                return answer

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "new.txt"
            path.write_text("BK-25. Сервис отправляет квитанцию.")
            result = audit(path, WrongLabel())
            self.assertEqual(result["requirements"][0]["original_id"], "BK-25")
