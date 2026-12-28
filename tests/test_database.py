import sqlite3
import unittest
from unittest.mock import patch

from backend.database import initialize, replace_board, search
from backend.sync import fetch_board


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        initialize(self.db)
        self.jobs = [(i, "Senior Software Engineer", "Remote - Singapore",
                      "https://example.org", "Full description") for i in range(23)]
        with self.db:
            replace_board(self.db, "test", "Example", self.jobs)

    def test_pagination(self):
        pages = [search(self.db, "software engineer", "singapore", p) for p in (1, 2, 3)]
        self.assertEqual([len(p["jobs"]) for p in pages], [10, 10, 3])
        self.assertEqual([job["id"] for p in pages for job in p["jobs"]], list(range(23)))
        self.assertEqual(pages[0]["jobs"][0]["description"], "Full description")
        self.assertEqual(search(self.db, "Engineer", "London")["total"], 0)
        self.assertEqual(search(self.db, "Engineer", "all")["total"], 23)
        self.assertEqual(search(self.db, "Engineer.*")["total"], 0)

    def test_fuzzy_titles(self):
        for role in ("sofware engineer", "software enginer", "engineer software"):
            self.assertEqual(search(self.db, role)["total"], 23)
        for role in ("marketing manager", "data engineer", "AI"):
            self.assertEqual(search(self.db, role)["total"], 0)
        self.assertEqual(search(self.db, "sofware engineer", "London")["total"], 0)

    def test_job_terms_in_both_directions(self):
        titles = ["Software Engineer Intern", "Software Engineering Internship",
                  "SWE Interns", "Internal Software Engineer", "ML Engineer",
                  "Machine Learning Engineer", "SDE Grad",
                  "Software Development Engineer Graduate"]
        with self.db:
            replace_board(self.db, "test", "Example", [
                (i, title, "Singapore", "https://example.org", "Description")
                for i, title in enumerate(titles)
            ])
        for group in (titles[:3], titles[4:6], titles[6:]):
            for query in group:
                with self.subTest(query=query):
                    jobs = search(self.db, query)["jobs"]
                    self.assertCountEqual([job["title"] for job in jobs], group)
        self.assertEqual(search(self.db, "software engineer internship")["total"], 3)
        self.assertEqual(search(self.db, "SWE internships", "London")["total"], 0)

    def test_cache_and_removal(self):
        with self.db:
            replace_board(self.db, "test", "Example", [], "timeout")
        result = search(self.db, "engineer")
        self.assertEqual(result["failed"], ["Example"])
        self.assertEqual(result["total"], 23)
        with self.db:
            replace_board(self.db, "test", "Example", [])
        self.assertEqual(search(self.db, "engineer")["total"], 0)

    def test_rollback(self):
        with self.assertRaises(sqlite3.IntegrityError), self.db:
            replace_board(self.db, "test", "Example", self.jobs * 2)
        self.assertEqual(search(self.db, "Engineer")["total"], 23)

    @patch("backend.providers.urlopen")
    def test_fetch(self, open_url):
        open_url.return_value.__enter__.return_value.read.return_value = (
            b'{"jobs":[{"id":9,"title":"Data Analyst","location":null,'
            b'"absolute_url":"https://example.org","content":"&lt;p&gt;Text&lt;/p&gt;"}]}')
        _, _, jobs, error = fetch_board(("sample", "Example"))
        self.assertIsNone(error)
        self.assertEqual(jobs[0][-1], "<p>Text</p>")
