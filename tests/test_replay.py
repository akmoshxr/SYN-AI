import unittest
from syn.state_review import state_comparisons


class ReplayTests(unittest.TestCase):
    def test_window_and_scope(self):
        first = "Повторный запрос с тем же requestId не должен создавать новое начисление в течение 3 минут после первого успешного выполнения."
        second = "Каждый повторный запрос с тем же requestId в течение 2 часов после успешного выполнения должен создавать новое начисление, если остаток достаточен."
        def find(a, b):
            return state_comparisons([dict(id="A", quote=a), dict(id="B", quote=b)])[1]
        self.assertIn("90 с", find(first, second)[0]["reason"])
        self.assertFalse(find(first, second.replace("должен", "не должен")))
        self.assertFalse(find(first[:-1] + ", если остаток недостаточен.", second))
        self.assertFalse(find(first, second.replace("тем же", "новым")))
        self.assertFalse(find(first, second.replace("начисление", "списание")))

    def pairs(self, path):
        from syn.runner import run
        result = run(path, True)
        labels = {r["id"]: r["original_id"] for r in result["requirements"]}
        return {frozenset(labels[i] for i in f["ids"]): f for f in result["defects"]
                if f.get("method") == "replay_rule"}

    def test_bank_and_single_edit(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        examples = Path(__file__).resolve().parents[1] / "examples"
        expected = {frozenset(("F-08", k)) for k in ("F-07", "API-03", "AC-04")}
        for ext in ("pdf", "md"):
            found = self.pairs(examples / ("syn_test_requirements." + ext))
            self.assertEqual(set(found), expected)
            ac = found[frozenset(("F-08", "AC-04"))]
            self.assertIn("600 с", ac["reason"])
            self.assertIn("списание отсутствует", ac["reason"])
            self.assertEqual(len(ac["evidence"]), 2)
        source = (examples / "syn_test_requirements.md").read_text()
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "fixed.md"
            path.write_text(source.replace("выполнения должен создавать", "выполнения не должен создавать"))
            self.assertFalse(self.pairs(path))

    def test_cross_layer_controls(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        src = (Path(__file__).resolve().parents[1] / "examples/syn_test_requirements.md").read_text()
        cases = [
            ("спустя 10 минут", "спустя 25 часов", "AC-04"),
            ("спустя 10 минут", "спустя 24 часа", "AC-04"),
            ("исходный transferId без нового списания", "исходный transferId", "API-03"),
            ("### POST /transfers", "### GET /transfers", "API-03"),
            ("- API-03.", "### POST /refunds\n- API-03.", "API-03"),
            ("исходный transferId, новое списание", "исходный otherId, новое списание", "AC-04"),
        ]
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "control.md"
            for old, new, label in cases:
                with self.subTest(new=new):
                    path.write_text(src.replace(old, new))
                    self.assertNotIn(frozenset(("F-08", label)), self.pairs(path))
