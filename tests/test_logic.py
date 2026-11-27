import json
import tempfile
import unittest
from pathlib import Path

from syn.runner import run, save


class FormalTests(unittest.TestCase):
    def perform(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "requirements.md"
            source.write_text(text)
            result = run(source, True)
            dest = Path(tmp) / "result.md"
            save(result, dest)
            self.assertEqual(
                json.loads(dest.with_suffix(".json").read_text())["sha256"],
                result["sha256"],
            )
            return result

    def test_numeric_core(self):
        result = self.perform(
            "R-1: Минимальная сумма перевода — 500 тенге.\nR-2: Максимальная сумма перевода — 200 KZT."
        )
        self.assertEqual(set(result["formal_checks"][0]["core"]), {"R001", "R002"})
        self.assertEqual(result["summary"]["readiness"], "INCOMPLETE")

    def test_different_subjects(self):
        result = self.perform(
            "R-1: Минимальная сумма покупки — 500 тенге.\nR-2: Максимальная сумма перевода — 200 KZT."
        )
        self.assertFalse(result["formal_checks"])

    def test_exception(self):
        result = self.perform(
            "R-1: Минимальная сумма перевода — 500 тенге, кроме срочных.\nR-2: Максимальная сумма перевода — 200 KZT."
        )
        self.assertFalse(result["formal_checks"])

    def test_conditions(self):
        result = self.perform(
            "R-1: При отказе сервис должен вернуть ответ.\nR-2: При отказе сервис не должен вернуть ответ."
        )
        self.assertEqual(result["formal_checks"][0]["result"], "UNSAT")
        self.assertIn("отказе", result["scenarios"][0]["steps"][0])

    def test_repair(self):
        result = self.perform(
            "R-1: Минимальная сумма перевода — 200 тенге.\nR-2: Максимальная сумма перевода — 200 KZT."
        )
        self.assertEqual(result["formal_checks"][0]["result"], "SAT")
        self.assertFalse(result["defects"])

    def test_explicit_range_applies_to_every_amount(self):
        permission = ("\nPAY-81. Сервис должен разрешать каждый перевод на сумму от 400 до 750 тенге "
                      "включительно при достаточном остатке; ограничение MAX-12 также действует.")
        for cap, expected in [(300, "UNSAT"), (600, "UNSAT"), (750, "SAT"), (900, "SAT")]:
            with self.subTest(cap=cap):
                result = self.perform(f"MAX-12. Максимальная сумма перевода составляет {cap} KZT." + permission)
                proof, = result["formal_proofs"]
                self.assertEqual(proof["result"], expected)
                self.assertEqual(proof["boundary"], 750)
                if expected == "UNSAT":
                    self.assertEqual(set(proof["core"]), set(proof["ids"]))
                    self.assertEqual(len(result["defects"][0]["evidence"]), 2)

    def test_range_requires_matching_scope_and_reference(self):
        limit = "L-90. Максимальная сумма перевода составляет 500 KZT."
        permission = ("P-11. Система должна разрешать любой перевод на сумму от 600 до 700 KZT "
                      "включительно; ограничения L-90 при этом также действуют.")
        for text in [
            limit + "\n" + permission.replace("L-90", "L-91"),
            limit + "\n" + permission.replace("действуют.", "действуют, кроме срочных переводов."),
            limit.replace("перевода", "кредита") + "\n" + permission,
            limit + "\n# Другой продукт\n" + permission,
            limit + "\n" + limit + "\n" + permission,
            limit + "\n" + permission.replace("до 700", "до 300"),
        ]:
            with self.subTest(text=text):
                self.assertFalse(self.perform(text)["formal_proofs"])
