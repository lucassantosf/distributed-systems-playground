import unittest
from unittest.mock import patch

from connectors import verify_connector


class VerifyConnectorTests(unittest.TestCase):
    @patch("connectors.request_json")
    def test_accepts_running_connector_and_tasks(self, request_json):
        request_json.return_value = {
            "connector": {"state": "RUNNING"},
            "tasks": [{"state": "RUNNING"}],
        }

        result = verify_connector("http://connect", "postgresql-orders")

        self.assertEqual(
            result,
            {
                "name": "postgresql-orders",
                "connector": "RUNNING",
                "tasks": ["RUNNING"],
            },
        )

    @patch("connectors.request_json")
    def test_rejects_failed_task(self, request_json):
        request_json.return_value = {
            "connector": {"state": "RUNNING"},
            "tasks": [{"state": "FAILED"}],
        }

        with self.assertRaisesRegex(RuntimeError, "não está saudável"):
            verify_connector("http://connect", "postgresql-orders")

    @patch("connectors.request_json")
    def test_rejects_connector_without_tasks(self, request_json):
        request_json.return_value = {
            "connector": {"state": "RUNNING"},
            "tasks": [],
        }

        with self.assertRaisesRegex(RuntimeError, "não está saudável"):
            verify_connector("http://connect", "postgresql-orders")


if __name__ == "__main__":
    unittest.main()
