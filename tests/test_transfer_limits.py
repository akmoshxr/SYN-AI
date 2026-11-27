import tempfile
import unittest
from pathlib import Path
from syn.runner import run

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class CrossLayerLimits(unittest.TestCase):
    def test_bank_pdf(self):
        result = run(EXAMPLES / "syn_test_requirements.pdf", True)
        ids = {r["id"]: r["original_id"] for r in result["requirements"]}
        notes = {f.get("method"): f for f in result["global"]}
        case = notes["acceptance_limit"]
        self.assertEqual([ids[i] for i in case["ids"]], ["F-01", "AC-03"])
        exc = notes["api_limit_exception"]
        self.assertEqual([ids[i] for i in exc["ids"]], ["F-02", "API-02"])
        self.assertEqual(exc["verdict"], "uncertain")
        self.assertFalse(any(set(d["ids"]) == set(exc["ids"]) for d in result["defects"]))

    def test_agreed_limit_and_units(self):
        src = (EXAMPLES / "transfers-v1.1.md").read_text()
        for old,new,expected in [("50 000 000","50 000 000","pass"), ("50 000 000","5 000 000","defect"),
                                 ("свыше 500 000","свыше 500 001","defect")]:
            with self.subTest(new=new), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp)/"doc.md"
                path.write_text(src.replace(old,new))
                result = run(path,True)
                self.assertEqual([c["status"] for c in result["api_limit_checks"]], [expected])
                self.assertFalse(any(f.get("method") == "acceptance_limit" for f in result["global"]))

    def test_upper_limit_uses_scenario_amount(self):
        src = (EXAMPLES / "transfers-v1.1.md").read_text()
        with tempfile.TemporaryDirectory() as tmp:
            for amount,expected in [(999,True),(1000,False),(500000,False),(500001,True)]:
                path = Path(tmp)/"doc.md"
                path.write_text(src.replace("При остатке 100 000 KZT перевод на 1 000 KZT",
                                            f"При остатке 900 000 KZT перевод на {amount} KZT"))
                result = run(path,True)
                self.assertEqual(any(f.get("method")=="acceptance_limit" for f in result["global"]),expected)
