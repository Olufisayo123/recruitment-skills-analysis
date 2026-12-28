"""Run with: python3 -m unittest discover -s tests -v"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from recruitment.analysis import analyse_locally, score_items, summarise
from recruitment.skills import extract_skills, quote_is_verbatim

JD = (
    "We need a data analyst with strong Python and SQL skills. "
    "Experience with dbt and Snowflake is required. "
    "Stakeholder management is essential. Power BI is desirable."
)
CV = (
    "Data analyst with 4 years of Python experience, built reporting pipelines. "
    "Wrote SQL queries daily for 3 years. "
    "Presented findings to senior stakeholders, showing stakeholder management. "
    "Used Excel for ad hoc analysis."
)


class TestLocalEngine(unittest.TestCase):
    def setUp(self):
        self.result = analyse_locally(JD, CV)
        self.by_skill = {i["skill"]: i for i in self.result["items"]}

    def test_extracts_requirements(self):
        skills = {s["skill"] for s in extract_skills(JD)}
        self.assertTrue({"Python", "SQL", "dbt", "Snowflake"} <= skills)

    def test_met_partial_and_gap_verdicts(self):
        self.assertEqual(self.by_skill["Python"]["verdict"], "met")
        self.assertEqual(self.by_skill["SQL"]["verdict"], "met")
        # dbt/Snowflake are absent from the CV (SQL is only a related skill).
        self.assertIn(self.by_skill["dbt"]["verdict"], ("gap", "partial"))
        self.assertIn(self.by_skill["Snowflake"]["verdict"], ("gap", "partial"))

    def test_evidence_quotes_are_verbatim(self):
        for item in self.result["items"]:
            if item["jd_evidence"]:
                self.assertTrue(quote_is_verbatim(item["jd_evidence"], JD), item)
            if item["cv_evidence"]:
                self.assertTrue(quote_is_verbatim(item["cv_evidence"], CV), item)

    def test_uncertain_items_need_review(self):
        for item in self.result["items"]:
            if item["verdict"] == "uncertain" or item["confidence"] < 0.65:
                self.assertTrue(item["needs_review"], item)

    def test_score_and_summary(self):
        score = score_items(self.result["items"])
        self.assertTrue(0 <= score <= 100)
        summary = summarise(self.result["items"])
        self.assertIn("Python", summary["strengths"])


class TestQuoteVerification(unittest.TestCase):
    def test_verbatim_and_fabricated_quotes(self):
        self.assertTrue(quote_is_verbatim("4 years of Python experience", CV))
        self.assertFalse(quote_is_verbatim("10 years of Snowflake experience", CV))


if __name__ == "__main__":
    unittest.main()
