import unittest
from decimal import Decimal

from validate_e2e import (
    BASELINE_METRICS,
    ORDER_TOPIC,
    contains_key,
    event_snapshot_ids,
    parse_kafka_events,
    parse_metrics,
)


class EventSnapshotTests(unittest.TestCase):
    def test_extracts_only_seed_snapshot_ids_for_topic(self):
        events = [
            {"op": "r", "after": {"order_id": 5001}},
            {"op": "u", "after": {"order_id": 5002}},
            {"op": "r", "after": {"customer_id": 1001}},
            {"op": "r", "after": None},
        ]

        self.assertEqual(event_snapshot_ids(ORDER_TOPIC, events), {5001})

    def test_detects_prohibited_field_recursively(self):
        self.assertTrue(contains_key({"after": {"email": "synthetic"}}, "email"))
        self.assertFalse(contains_key({"after": {"display_name": "synthetic"}}, "email"))

    def test_ignores_console_consumer_summary_after_json_events(self):
        output = (
            '{"op":"r","after":{"order_id":5001}}\n'
            "null\n"
            "Processed a total of 1 messages\n"
        )

        self.assertEqual(
            parse_kafka_events(output, ORDER_TOPIC),
            [{"op": "r", "after": {"order_id": 5001}}],
        )


class PublishedMetricTests(unittest.TestCase):
    def test_parses_expected_seed_metrics(self):
        output = "\n".join(
            [
                '{"tenant_id":"tenant-alpha","order_day":"2026-02-01",'
                '"paid_order_count":1,"paid_order_amount":"149.90"}',
                '{"tenant_id":"tenant-alpha","order_day":"2026-02-02",'
                '"paid_order_count":1,"paid_order_amount":"220.5"}',
                '{"tenant_id":"tenant-beta","order_day":"2026-02-03",'
                '"paid_order_count":1,"paid_order_amount":"510"}',
                '{"tenant_id":"tenant-beta","order_day":"2026-02-04",'
                '"paid_order_count":1,"paid_order_amount":"89.95"}',
            ]
        )

        self.assertEqual(parse_metrics(output), BASELINE_METRICS)
        self.assertEqual(
            parse_metrics(output)[("tenant-alpha", "2026-02-02")],
            (1, Decimal("220.50")),
        )

    def test_rejects_duplicate_tenant_day_grain(self):
        row = (
            '{"tenant_id":"tenant-alpha","order_day":"2026-02-01",'
            '"paid_order_count":1,"paid_order_amount":"149.90"}'
        )

        with self.assertRaisesRegex(RuntimeError, "Grão duplicado"):
            parse_metrics(f"{row}\n{row}")


if __name__ == "__main__":
    unittest.main()
