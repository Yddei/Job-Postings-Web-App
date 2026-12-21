import unittest
from unittest.mock import patch

from backend.sync import fetch_board
from backend.providers.smartrecruiters import details


class ProviderTests(unittest.TestCase):
    @patch("backend.providers.lever.get_json")
    def test_lever(self, get):
        job = dict(text="Software Engineer", hostedUrl="https://example.org",
                   categories={"location": "London", "allLocations": ["London", "Singapore"]},
                   lists=[{"text": "Skills", "content": "<li>Python</li>"}])
        get.side_effect = [[dict(job, id=str(i)) for i in range(1, 101)], [dict(job, id="uuid")]]
        _, _, jobs, error = fetch_board(("lever:example", "Example"))
        self.assertIsNone(error)
        self.assertEqual(len(jobs), 101)
        self.assertEqual(jobs[-1][2], "London, Singapore")
        self.assertIn("Python", jobs[-1][4])
        self.assertIn("skip=100", get.call_args.args[0])

    @patch("backend.providers.ashby.get_json")
    def test_ashby(self, get):
        get.return_value = {"jobs": [{"isListed": False},
            dict(title="Engineer", jobUrl="https://example.org", location="London",
                 secondaryLocations=[{"location": "Singapore"}], descriptionHtml="Job")]}
        _, _, jobs, error = fetch_board(("ashby:example", "Example"))
        self.assertIsNone(error)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0][2], "London, Singapore")

    @patch("backend.providers.smartrecruiters.get_json")
    def test_smartrecruiters(self, get):
        job = dict(name="Engineer", location={"country": "sg"})
        get.side_effect = [{"totalFound": 2, "content": [dict(job, id="12345678901234567890")]},
                           {"totalFound": 2, "content": [dict(job, id="abc")]},
                           {"jobAd": {"sections": {"jobDescription": {"text": "Example"}}}}]
        _, _, jobs, error = fetch_board(("smartrecruiters:Visa", "Visa"))
        self.assertIsNone(error)
        self.assertEqual(jobs[0][0], "12345678901234567890")
        self.assertEqual(jobs[0][2], "Singapore")
        self.assertIn("destination=PUBLIC&offset=1&limit=100", get.call_args.args[0])
        self.assertEqual(details("Visa", "abc")["description"], "Example")

    @patch("backend.providers.smartrecruiters.get_json")
    def test_incomplete_snapshot(self, get):
        get.return_value = {"totalFound": 10, "content": []}
        with self.assertLogs("uvicorn.error", level="WARNING"):
            _, _, jobs, error = fetch_board(("smartrecruiters:Visa", "Visa"))
        self.assertIn("Incomplete", error)
        self.assertEqual(jobs, [])
