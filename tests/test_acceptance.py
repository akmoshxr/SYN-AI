import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from benchmark.acceptance import evaluate_bank
from syn.runner import provider, run, save


class Acceptance(unittest.TestCase):
    def test_local_model_uses_only_loopback(self):
        with patch.dict("os.environ", {"SYN_PROVIDER":"local", "LOCAL_MODEL":"demo"}, clear=True):
            llm = provider()
        self.assertEqual(llm.endpoint, "http://127.0.0.1:18089/v1/chat/completions")
        self.assertEqual(llm.model, "demo")

    def test_score_checks_source_after_contract_validation(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.txt"
            path.write_text("T-31. Контрольная строка.", encoding="utf-8")
            report = Path(tmp) / "result.md"
            save(run(path, True), report)
            result_path = report.with_suffix(".json")
            score = evaluate_bank(path, result_path)
            self.assertEqual(score["validated_quotes"], 1)
            data = json.loads(result_path.read_text())
            data["requirements"][0]["quote"] = "Вымышленная цитата"
            # Forge a self-consistent report to exercise the independent source check.
            for key in ("quality_matrix", "individual"):
                for cell in data[key]:
                    if "evidence_quote" in cell:
                        cell["evidence_quote"] = data["requirements"][0]["quote"]
            result_path.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "Источник"):
                evaluate_bank(path, result_path)
            path.write_text("Изменённый документ.")
            with self.assertRaisesRegex(ValueError, "Хеш"):
                evaluate_bank(path, result_path)
