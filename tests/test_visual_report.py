import unittest

from syn.visual_report import visual_report


class VisualReportTests(unittest.TestCase):
    def test_partial_coverage_and_source_text(self):
        rows = [
            dict(id='R1', criterion='полнота', status=s, reason=s)
            for s in ('unsupported', 'na', 'pass', 'question', 'defect')
        ]
        result = {'requirements': [{'id': 'R1', 'quote': '<em>источник</em>'}],
                  'quality_matrix': rows, 'summary': {'readiness': 'INCOMPLETE'}}
        html = visual_report(result)
        self.assertIn('3 из 5 оценок проверены', html)
        self.assertIn('Проверка частичная', html)
        self.assertIn('&lt;em&gt;источник&lt;/em&gt;', html)
        self.assertEqual(html.count('<details'), 1)

    def test_empty_results_do_not_imply_success(self):
        html = visual_report({})
        self.assertIn('Оценки по критериям отсутствуют', html)
        self.assertIn('нет формальных проверок', html)
        self.assertNotIn('Документ готов', html)
