from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from syn.analysis import enrich, local_audit
from syn.models import AuditResult
from syn.reporting import render


class MatrixEvidence(unittest.TestCase):
    def audit(self, text, change=None):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "spec.txt"
            path.write_text(text)
            data = local_audit(path)
            if change:
                change(data)
            return enrich(data, path)

    def test_summary_is_corrected_and_kept_out_of_document_findings(self):
        def change(data):
            data["requirements"][0]["summary"] = "Порог равен 123,4 KZT."
        r = self.audit("T-11. Порог равен 1 000 KZT.", change)
        self.assertEqual(r["analysis_diagnostics"][0]["values"], ["123.4"])
        self.assertEqual(r["requirements"][0]["summary"], r["requirements"][0]["quote"])
        self.assertEqual(r["defects"], [])
        self.assertEqual(r["clarifications"], [])
        self.assertIn("Проверка пересказов модели", render(r))

    def test_nonmeasurable_word_overrides_model_pass(self):
        def change(data):
            for cell in data["individual"]:
                cell.update(status="pass", reason="Оценка модели")
        r = self.audit("T-11. Ответ должен поступать быстро.", change)
        cell = next(i for i in r["individual"] if i["criterion"]=="проверяемость")
        self.assertEqual((cell["status"], cell["basis"]), ("defect", "wording_check"))
        measured = self.audit("T-11. Ответ должен поступать быстро, не позднее 2 секунд.")
        self.assertFalse(measured["defects"])

    def test_conflict_cells_reuse_the_same_card(self):
        r = self.audit("K-81. Минимальная сумма перевода составляет 5 000 KZT.\n"
                       "K-82. Максимальная сумма перевода составляет 4 000 KZT.")
        self.assertEqual(len(r["defects"]), 1)
        for cell in r["individual"]:
            if cell["criterion"]=="согласованность":
                self.assertEqual(cell["status"], "defect")
                self.assertEqual(cell["defect_ids"], [r["defects"][0]["id"]])
        bad = deepcopy(r)
        bad["individual"][0]["evidence_quote"] = "неизвестная цитата"
        with self.assertRaises(ValueError):
            AuditResult.model_validate(bad)

    def test_equivalent_decimal_summary(self):
        def change(data):
            data["requirements"][0]["summary"] = "Порог составляет 1000.00 тенге."
        r = self.audit("Порог составляет 1 000,0 тенге.", change)
        self.assertEqual(r["analysis_diagnostics"], [])
