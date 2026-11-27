import tempfile
import unittest
from pathlib import Path

from syn.core import CRITERIA, audit, parse, report


class Stub:
    model = "test-stub"

    def ask(self, prompt, data):
        if isinstance(data, list):
            return {
                "requirements": [
                    {
                        "original_id": "R-1",
                        "source_id": data[0]["id"],
                        "quote": data[0]["text"],
                        "summary": "Лимит",
                    }
                ]
            }
        if "criteria" in data:
            return {
                "assessments": [
                    {
                        "id": requirement["id"],
                        "criterion": criterion,
                        "status": "pass",
                        "reason": "Тестовая оценка",
                    }
                    for requirement in data["requirements"]
                    for criterion in CRITERIA
                ]
            }
        if "missing_pairs" in data:
            return {
                "assessments": [
                    {
                        "id": pair["id"],
                        "criterion": pair["criterion"],
                        "status": "pass",
                        "reason": "Повторная тестовая оценка",
                    }
                    for pair in data["missing_pairs"]
                ]
            }
        return {"findings": []}


class Tests(unittest.TestCase):
    def run_audit(self, llm):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        path = Path(temp_dir.name) / "test.md"
        path.write_text("R-1: Лимит 100 тенге.", encoding="utf-8")
        return audit(path, llm)

    def assert_complete_matrix(self, result):
        expected = {("R001", criterion) for criterion in CRITERIA}
        actual = [(row["id"], row["criterion"]) for row in result["individual"]]
        self.assertEqual(len(actual), len(expected))
        self.assertEqual(set(actual), expected)

    def test_pipeline(self):
        result = self.run_audit(Stub())

        self.assert_complete_matrix(result)
        self.assertIn("Лимит 100 тенге", report(result))

    def test_missing_assessments_are_retried_for_only_missing_pairs(self):
        class MissingFirstPass(Stub):
            def __init__(self):
                self.retry_payloads = []

            def ask(self, prompt, data):
                if "criteria" in data:
                    response = super().ask(prompt, data)
                    response["assessments"].pop()
                    return response
                if "missing_pairs" in data:
                    self.retry_payloads.append(data["missing_pairs"])
                return super().ask(prompt, data)

        llm = MissingFirstPass()
        result = self.run_audit(llm)

        self.assert_complete_matrix(result)
        self.assertEqual(
            llm.retry_payloads,
            [[{"id": "R001", "criterion": CRITERIA[-1]}]],
        )

    def test_duplicate_assessments_are_retried_and_not_returned_twice(self):
        class DuplicateFirstPass(Stub):
            def __init__(self):
                self.retry_payloads = []

            def ask(self, prompt, data):
                if "criteria" in data:
                    response = super().ask(prompt, data)
                    response["assessments"].append(response["assessments"][0].copy())
                    return response
                if "missing_pairs" in data:
                    self.retry_payloads.append(data["missing_pairs"])
                return super().ask(prompt, data)

        llm = DuplicateFirstPass()
        result = self.run_audit(llm)

        self.assert_complete_matrix(result)
        self.assertEqual(
            llm.retry_payloads,
            [[{"id": "R001", "criterion": CRITERIA[0]}]],
        )

    def test_invalid_assessments_retry_then_fill_as_unsupported(self):
        class InvalidAssessments(Stub):
            def __init__(self):
                self.assessment_requests = 0

            def ask(self, prompt, data):
                if "criteria" in data or "missing_pairs" in data:
                    self.assessment_requests += 1
                    return {
                        "assessments": [
                            {
                                "id": "R001",
                                "criterion": CRITERIA[0],
                                "status": "invalid-status",
                                "reason": "Некорректный статус",
                            },
                            {
                                "id": "R001",
                                "criterion": CRITERIA[1],
                                "status": "pass",
                                "reason": "   ",
                            },
                            {
                                "id": "UNKNOWN",
                                "criterion": CRITERIA[2],
                                "status": "pass",
                                "reason": "Неизвестный ID",
                            },
                            None,
                            {
                                "id": "R001",
                                "criterion": ["некорректный тип"],
                                "status": "pass",
                                "reason": "Некорректный критерий",
                            },
                        ]
                    }
                return super().ask(prompt, data)

        llm = InvalidAssessments()
        result = self.run_audit(llm)

        self.assert_complete_matrix(result)
        self.assertEqual(llm.assessment_requests, 3)
        self.assertEqual(
            {row["status"] for row in result["individual"]},
            {"unsupported"},
        )

    def test_quote_is_loaded_from_source(self):
        class Bad(Stub):
            def ask(self, prompt, data):
                result = super().ask(prompt, data)
                if isinstance(data, list):
                    result["requirements"][0]["quote"] = "invented"
                return result

        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        path = Path(temp_dir.name) / "test.md"
        path.write_text("Требование", encoding="utf-8")
        self.assertEqual(audit(path, Bad())["requirements"][0]["quote"], "Требование")

    def test_pdf(self):
        import fitz

        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "test.pdf"
            doc = fitz.open()
            doc.new_page().insert_text((50, 50), "Requirement 1")
            doc.save(path)
            doc.close()
            self.assertEqual(parse(path)[0]["location"], "стр. 1")


if __name__ == "__main__":
    unittest.main()
