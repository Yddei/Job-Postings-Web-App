import json
import unittest
from unittest.mock import patch

from backend.providers import langsearch


class LangSearchTests(unittest.TestCase):
    def test_boolean_precedence_and_validation(self):
        matches = langsearch.compile_query('engineer OR ("data analyst" Singapore NOT internship)')
        self.assertTrue(matches("engineer internship"))
        self.assertTrue(matches("singapore data analyst"))
        self.assertFalse(matches("singapore data analyst internship"))
        self.assertFalse(matches("singapore data analysis"))
        self.assertFalse(matches("engineering"))
        for query in ('', 'engineer OR', 'AND engineer', '(engineer', 'engineer)', '"engineer'):
            with self.subTest(query=query), self.assertRaises(ValueError):
                langsearch.compile_query(query)

    @patch.object(langsearch, "request_search")
    @patch.object(langsearch, "budget", new_callable=langsearch.SearchBudget)
    def test_search_payload_filter_and_usage(self, budget, request):
        domains = langsearch.parse_domains(" jobs.example.org,CAREERS.EXAMPLE.COM,jobs.example.org")
        query = 'engineer AND Singapore NOT internship'
        job = {"name": "Software Engineer", "snippet": "Singapore",
               "url": "https://jobs.example.org/123"}
        request.return_value = {
            "usage": {"input_tokens": 12, "output_tokens": 30},
            "data": {"webPages": {"value": [
                job, job, dict(job, url="https://jobs.example.org.evil.com/123"),
                dict(job, url="https://jobs.example.org@evil.com/123"),
                dict(job, url="https://careers.example.com/456"),
                dict(job, url="https://jobs.example.org/789", snippet="Singapore internship"),
            ]}},
        }
        result = langsearch.search("test-key", query, domains, 10, langsearch.compile_query(query))
        self.assertEqual(request.call_args.args[0], "test-key")
        self.assertEqual(json.loads(request.call_args.args[1]), {
            "query": query, "count": 10, "includeDomains": ["jobs.example.org", "careers.example.com"],
        })
        self.assertEqual(result["candidates"], 6)
        self.assertEqual([entry["url"] for entry in result["results"]],
                         [job["url"], "https://careers.example.com/456"])
        self.assertEqual(result["usage"]["output_tokens"], 30)
        self.assertEqual(budget.reserved, 0)
        self.assertEqual(budget.usage[0][1], 42)
        for domain in ("https://jobs.example.org", "jobs.example.org/path", "", "localhost"):
            with self.subTest(domain=domain), self.assertRaises(ValueError):
                langsearch.parse_domains(domain)

    @patch.object(langsearch, "monotonic")
    def test_rolling_limits_include_in_flight_requests(self, clock):
        clock.return_value = 0
        budget = langsearch.SearchBudget()
        for _ in range(5):
            budget.start(1000)
        with self.assertRaises(langsearch.SearchLimited) as error:
            budget.start(1)
        self.assertEqual(error.exception.retry_after, 1)

        clock.return_value = 1
        with self.assertRaises(langsearch.SearchLimited):
            budget.start(996_000)
        for _ in range(5):
            budget.finish(1000, 100)
        budget.start(999_500)
        budget.finish(999_500, 999_500)

        clock.return_value = 60
        with self.assertRaises(langsearch.SearchLimited):
            budget.start(1)
        clock.return_value = 61
        budget.start(1_000_000)

    @patch.object(langsearch, "HTTPSConnection")
    def test_provider_limit_and_redirect(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 429
        response.getheader.return_value = "12"
        with self.assertRaises(langsearch.SearchLimited) as error:
            langsearch.request_search("test-key", b"{}")
        self.assertEqual(error.exception.retry_after, 12)

        response.status = 302
        with self.assertRaises(langsearch.SearchUnavailable):
            langsearch.request_search("test-key", b"{}")
        self.assertEqual(connection.return_value.request.call_count, 2)
        response.read.assert_not_called()
