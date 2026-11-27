import unittest
from syn.extraction import extract_sources
from syn.review import verify
from syn.state_review import state_comparisons


class Answer:
    def __init__(self, reply):
        self.reply = reply

    def ask(self, prompt, payload):
        return self.reply


def rows(event="отмены заказа", guard=""):
    return [dict(id="R121", quote="После отмены заказа товар сразу поступает в продажу."),
            dict(id="R358", quote=f"После {event} товар остаётся недоступным для покупки ещё сутки{guard}.")]


class SemanticTests(unittest.TestCase):
    def test_condition_action_and_counterfactual(self):
        assessed, findings = state_comparisons(rows())
        self.assertEqual(len(findings), 1)
        for text in ("отмены заказа", "поступает в продажу", "недоступным для покупки ещё сутки"):
            self.assertIn(text, findings[0]["reason"])
        self.assertFalse(state_comparisons(rows("оплаты заказа"))[1])
        self.assertFalse(state_comparisons(rows(guard=", кроме срочных заказов"))[0])

    def test_unverified_feedback_stays_out_of_defects(self):
        from syn.analysis import enrich, local_audit
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            file = Path(tmp) / "spec.txt"
            file.write_text("R-1. Запись содержит дату.")
            data = local_audit(file)
            data["global"] = verify([dict(ids=["R001"], severity="critical", reason="Ошибка",
                                          question="Уточнить?", type="Мнение")],
                                    data["requirements"], Answer({"reviews": []}))
            self.assertEqual(data["global"][0]["verdict"], "unsupported")
            self.assertEqual(enrich(data, file)["defects"], [])

    def test_unknown_fragment_is_rejected(self):
        blocks = [dict(id="S0009", location="строка 3", section="", text="Требование")]
        with self.assertRaisesRegex(ValueError, "ID"):
            extract_sources(blocks, Answer({"requirements":[{"source_id":"S0001"}]}))

    def test_unsupported_invented_action_in_model_review(self):
        sources = [dict(id="R001", quote="При оплате сервис открывает шлюз."),
                   dict(id="R002", quote="При оплате сервис оставляет шлюз закрытым.")]
        finding = dict(ids=["R001","R002"], reason="Разные исходы", severity="high",
                       type="Состояние", question="Что должно произойти?")
        review = dict(index=0, verdict="supported", reason="При оплате сервис открывает шлюз и одновременно оставляет шлюз закрытым.",
                      question="Какое состояние требуется?", steps=[], options=[],
                      anchors=[dict(id="R001", condition="При оплате", action="открывает шлюз"),
                               dict(id="R002", condition="При оплате", action="оставляет шлюз закрытым")])
        valid = verify([finding], sources, Answer({"reviews":[review.copy()]}))
        self.assertEqual(valid[0]["verdict"], "supported")
        self.assertEqual(len(valid[0]["anchors"]), 2)
        review["anchors"][1]["action"] = "продаёт билет"
        invalid = verify([finding], sources, Answer({"reviews":[review]}))
        self.assertEqual(invalid[0]["verdict"], "unsupported")

    def test_distinct_anchored_conditions_require_clarification(self):
        sources = [dict(id="X", quote="При оплате приложение открывает окно."),
                   dict(id="Y", quote="При отмене приложение закрывает окно.")]
        finding = dict(ids=["X","Y"], type="Состояние", severity="high", reason="Разные исходы", question="Какое событие?")
        review = dict(index=0, verdict="supported", reason="Приложение открывает окно при оплате и закрывает окно при отмене.",
                      question="Пересекаются ли условия?", steps=[], options=[],
                      anchors=[dict(id="X", condition="При оплате", action="открывает окно"),
                               dict(id="Y", condition="При отмене", action="закрывает окно")])
        self.assertEqual(verify([finding], sources, Answer({"reviews":[review]}))[0]["verdict"], "uncertain")

    def test_truncated_global_reply_preserves_matrix(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from test_core import Stub
        from syn.core import audit

        class Truncated(Stub):
            def ask(self, prompt, data):
                if isinstance(data, dict) and "additional_context" in data:
                    raise ValueError("Ответ модели не завершён: length")
                return super().ask(prompt, data)

        with TemporaryDirectory() as tmp:
            file = Path(tmp) / "spec.txt"
            file.write_text("Q-82. Оплата подтверждается один раз.")
            result = audit(file, Truncated())
            self.assertEqual(len(result["requirements"]), 1)
            self.assertEqual(len(result["individual"]), 10)
            self.assertIn("не завершён", result["incomplete_reason"])
