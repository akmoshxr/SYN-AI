import unittest
from syn.quality import assess_local


class Response:
    def __init__(self, status_codes, issues):
        self.assessments = {"assessments": [{"id": "Q-8", "status_codes": status_codes}], "issues": issues}

    def ask(self, prompt, payload, schema, **kwargs):
        return self.assessments


class GroundedQuality(unittest.TestCase):
    def test_quotes_and_repeated_cells(self):
        row = dict(id="Q-8", quote="Ожидание занимает не более 20 секунд.")
        good = dict(id="Q-8", criterion="проверяемость", status="question",
                    reason="Ожидание занимает не более 20 секунд.")
        def check(codes, issues):
            return assess_local(Response(codes, issues), [row], ["проверяемость"], [dict(text=row["quote"])])[0]
        self.assertEqual(check("P", [])["basis"], "model")
        self.assertEqual(check("Q", [good])["status"], "question")
        self.assertEqual(check("Q", [dict(good, reason="обоснование")])["status"], "unsupported")
        self.assertEqual(check("QQ", [good])["status"], "unsupported")
