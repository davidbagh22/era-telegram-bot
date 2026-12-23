import unittest
from datetime import date

from app.services.appointments_2027 import add_months, checkpoints, term_end, within_term


class TermTests(unittest.TestCase):
    def test_one_year_term_only_for_positions_three_to_eight(self):
        self.assertEqual(term_end("press", date(2027, 2, 1)), date(2028, 1, 31))
        self.assertIsNone(term_end("chair", date(2027, 2, 1)))
        self.assertIsNone(term_end("deputy", date(2027, 2, 1)))
        self.assertTrue(within_term("press", date(2027, 2, 1), date(2028, 1, 31)))
        self.assertFalse(within_term("press", date(2027, 2, 1), date(2028, 2, 1)))
        self.assertTrue(within_term("deputy", date(2020, 1, 1), date(2030, 1, 1)))

    def test_department_deputies_are_term_positions_without_invented_targets(self):
        from app.services.goals_2027_plan import POSITIONS
        from app.services.recruitment_2027 import DEPUTY_OF, title
        for key in ("projects_dep", "external_dep", "community_dep"):
            self.assertIn(key, DEPUTY_OF)
            self.assertEqual(POSITIONS[key], (title(key), []))
            self.assertEqual(term_end(key, date(2027, 2, 1)), date(2028, 1, 31))
        self.assertNotIn("deputy", DEPUTY_OF)

    def test_checkpoints_30_days_then_every_four_months(self):
        days = [d for d, _ in checkpoints("people", date(2027, 1, 31))]
        self.assertEqual(days[:3], [date(2027, 3, 2), date(2027, 5, 31), date(2027, 9, 30)])
        self.assertEqual(add_months(date(2028, 2, 29), 12), date(2029, 2, 28))
        self.assertEqual(checkpoints("chair", date(2027, 1, 1)), [])
