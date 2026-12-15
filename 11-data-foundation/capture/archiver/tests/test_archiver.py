import gzip
import io
import json
import unittest
from types import SimpleNamespace
from botocore.exceptions import ClientError

from archiver import (
    ArchivedRecord,
    PendingBatch,
    flush_batch,
    object_key,
    put_immutable_object,
    serialize_record,
)
from inspect_archive import ArchiveValidationError, validate_object
from replay_archive import ReplayConflictError, replay_object, validate_target


class FakeMessage:
    def __init__(
        self,
        *,
        topic="cdc.foundation_source.customers",
        partition=0,
        offset=12,
        key=b'{"customer_id":1001}',
        value=b'{"op":"r","after":{"customer_id":1001}}',
        headers=None,
    ):
        self._topic = topic
        self._partition = partition
        self._offset = offset
        self._key = key
        self._value = value
        self._headers = headers or []

    def topic(self):
        return self._topic

    def partition(self):
        return self._partition

    def offset(self):
        return self._offset

    def timestamp(self):
        return 1, 1_700_000_000_000

    def headers(self):
        return self._headers

    def key(self):
        return self._key

    def value(self):
        return self._value


class FakeS3:
    def __init__(self):
        self.objects = {}

    def head_object(self, *, Bucket, Key):
        body = self.objects.get((Bucket, Key))
        if body is None:
            raise ClientError(
                {
                    "Error": {"Code": "NoSuchKey"},
                    "ResponseMetadata": {"HTTPStatusCode": 404},
                },
                "HeadObject",
            )
        return {"ContentLength": len(body)}

    def get_object(self, *, Bucket, Key):
        return {"Body": io.BytesIO(self.objects[(Bucket, Key)])}

    def put_object(self, *, Bucket, Key, Body, **_kwargs):
        self.objects[(Bucket, Key)] = Body


class FakeArchiveS3:
    def __init__(self, body):
        self.body = body

    def get_object(self, *, Bucket, Key):
        return {"Body": io.BytesIO(self.body)}


class FakeConsumer:
    def __init__(self, s3, commit_results):
        self.s3 = s3
        self.commit_results = list(commit_results)
        self.commits = []

    def commit(self, *, offsets, asynchronous):
        if not self.s3.objects:
            raise AssertionError("Offset committed before the archive object was stored.")
        self.commits.append((offsets, asynchronous))
        return self.commit_results.pop(0)


class FakeReplayClient:
    def __init__(self):
        self.events = []
        self.processed_objects = []
        self.fail_next_registry_insert = False

    def query(self, query, parameters=None):
        if "processed_objects" in query:
            rows = [
                (key,)
                for target, key, _event_count in self.processed_objects
                if target == parameters["target"] and key == parameters["object_key"]
            ]
            return SimpleNamespace(result_rows=rows)

        if "cdc_events" in query:
            rows = []
            for event in self.events:
                if (
                    event["replay_target"] == parameters["target"]
                    and event["kafka_topic"] == parameters["topic"]
                    and event["kafka_partition"] == parameters["partition"]
                    and parameters["offset_start"]
                    <= event["kafka_offset"]
                    <= parameters["offset_end"]
                ):
                    rows.append(
                        (
                            event["kafka_offset"],
                            event["kafka_key"],
                            event["raw_event"],
                            event["is_tombstone"],
                        )
                    )
            return SimpleNamespace(result_rows=rows)

        raise AssertionError(f"Unexpected query: {query}")

    def insert(self, table, data, column_names=None):
        rows = [dict(zip(column_names, row)) for row in data]
        if table == "replay.cdc_events":
            self.events.extend(rows)
            return
        if table == "replay.processed_objects":
            if self.fail_next_registry_insert:
                self.fail_next_registry_insert = False
                raise RuntimeError("simulated registry failure")
            self.processed_objects.extend(
                (row["replay_target"], row["object_key"], row["event_count"])
                for row in rows
            )
            return
        raise AssertionError(f"Unexpected table: {table}")


class ArchiverTests(unittest.TestCase):
    def archive_batch(self):
        message = FakeMessage(
            topic="cdc.public.orders",
            offset=8,
            key=b'{"order_id":5002}',
            value=b'{"op":"u","after":{"order_id":5002,"status":"paid"}}',
        )
        line = serialize_record(message)
        return PendingBatch(
            started_at=0,
            records=[
                ArchivedRecord(
                    topic=message.topic(),
                    partition=message.partition(),
                    offset=message.offset(),
                    line=line,
                )
            ],
            byte_count=len(line),
        )

    def test_failed_commit_retries_immutable_upload_before_acknowledging(self):
        s3 = FakeS3()
        consumer = FakeConsumer(
            s3,
            [
                [SimpleNamespace(error=RuntimeError("commit failed"))],
                [SimpleNamespace(error=None)],
            ],
        )
        batch = self.archive_batch()

        with self.assertRaisesRegex(RuntimeError, "Falha ao confirmar o offset"):
            flush_batch(consumer, s3, "raw", batch)

        self.assertEqual(len(s3.objects), 1)
        self.assertEqual(len(consumer.commits), 1)

        flush_batch(consumer, s3, "raw", batch)

        self.assertEqual(len(s3.objects), 1)
        self.assertEqual(len(consumer.commits), 2)
        self.assertEqual(consumer.commits[-1][0][0].offset, 9)

    def test_upload_failure_does_not_commit_consumer_offset(self):
        class FailingS3(FakeS3):
            def put_object(self, *, Bucket, Key, Body, **kwargs):
                if Bucket != "raw" or not Key or not Body or kwargs.get("IfNoneMatch") != "*":
                    raise AssertionError("Unexpected immutable upload request.")
                raise RuntimeError("simulated MinIO failure")

        s3 = FailingS3()
        consumer = FakeConsumer(s3, [[SimpleNamespace(error=None)]])

        with self.assertRaisesRegex(RuntimeError, "simulated MinIO failure"):
            flush_batch(consumer, s3, "raw", self.archive_batch())

        self.assertEqual(consumer.commits, [])

    def test_serializes_event_and_preserves_tombstone_metadata(self):
        message = FakeMessage(
            value=None,
            headers=[("trace-id", b"\x00\xff")],
        )

        record = json.loads(serialize_record(message))

        self.assertEqual(record["kafka"]["offset"], 12)
        self.assertEqual(record["key"], {"customer_id": 1001})
        self.assertIsNone(record["value"])
        self.assertTrue(record["tombstone"])
        self.assertEqual(record["kafka"]["headers"][0]["value_base64"], "AP8=")

    def test_object_key_identifies_origin_topic_partition_and_offset_range(self):
        self.assertEqual(
            object_key("cdc.public.orders", 2, 10, 17),
            "postgres/cdc.public.orders/partition=2/offsets=10-17.jsonl.gz",
        )

    def test_immutable_upload_accepts_identical_retry_and_rejects_different_content(self):
        s3 = FakeS3()
        body = b"compressed-object"

        self.assertEqual(put_immutable_object(s3, "raw", "object.gz", body), "created")
        self.assertEqual(
            put_immutable_object(s3, "raw", "object.gz", body),
            "already_present",
        )
        with self.assertRaisesRegex(RuntimeError, "conteúdo diferente"):
            put_immutable_object(s3, "raw", "object.gz", b"different-content")

    def test_validates_gzip_jsonl_metadata_and_counts_operations(self):
        key = "mysql/cdc.foundation_source.customers/partition=0/offsets=4-5.jsonl.gz"
        records = [
            {
                "kafka": {
                    "topic": "cdc.foundation_source.customers",
                    "partition": 0,
                    "offset": offset,
                    "timestamp_type": 1,
                    "timestamp_ms": 1_700_000_000_000,
                    "headers": [],
                },
                "key": {"customer_id": 1001},
                "value": {"op": operation},
                "tombstone": False,
            }
            for offset, operation in ((4, "c"), (5, "u"))
        ]
        body = gzip.compress(
            b"".join(json.dumps(record).encode() + b"\n" for record in records),
            mtime=0,
        )

        summary = validate_object(FakeArchiveS3(body), "raw", key)

        self.assertEqual(summary.records, 2)
        self.assertEqual(summary.operations, {"c": 1, "u": 1})

    def test_rejects_archive_when_record_metadata_disagrees_with_key(self):
        key = "mysql/cdc.foundation_source.customers/partition=0/offsets=4-4.jsonl.gz"
        record = {
            "kafka": {
                "topic": "cdc.foundation_source.customers",
                "partition": 0,
                "offset": 5,
                "timestamp_type": 1,
                "timestamp_ms": 1_700_000_000_000,
                "headers": [],
            },
            "key": {"customer_id": 1001},
            "value": {"op": "c"},
            "tombstone": False,
        }
        body = gzip.compress(json.dumps(record).encode() + b"\n", mtime=0)

        with self.assertRaisesRegex(ArchiveValidationError, "Offset fora da faixa"):
            validate_object(FakeArchiveS3(body), "raw", key)

    def test_rejects_corrupted_gzip_archive(self):
        key = "mysql/cdc.foundation_source.customers/partition=0/offsets=4-4.jsonl.gz"

        with self.assertRaisesRegex(ArchiveValidationError, "Falha ao descomprimir"):
            validate_object(FakeArchiveS3(b"not a gzip archive"), "raw", key)

    def test_replay_preserves_tombstones_and_skips_processed_objects(self):
        key = "mysql/cdc.foundation_source.customers/partition=0/offsets=10-11.jsonl.gz"
        records = [
            {
                "kafka": {
                    "topic": "cdc.foundation_source.customers",
                    "partition": 0,
                    "offset": offset,
                    "timestamp_type": 1,
                    "timestamp_ms": 1_700_000_000_000,
                    "headers": [],
                },
                "key": {"customer_id": 1001},
                "value": value,
                "tombstone": tombstone,
            }
            for offset, value, tombstone in (
                (10, {"op": "d", "before": {"customer_id": 1001}}, False),
                (11, None, True),
            )
        ]
        body = gzip.compress(
            b"".join(json.dumps(record).encode() + b"\n" for record in records),
            mtime=0,
        )
        s3 = FakeArchiveS3(body)
        client = FakeReplayClient()

        result = replay_object(s3, client, "raw", "replay-test", key)
        repeated = replay_object(s3, client, "raw", "replay-test", key)

        self.assertEqual(result.inserted_count, 2)
        self.assertEqual(repeated.status, "already_processed")
        self.assertEqual(len(client.events), 2)
        self.assertEqual(client.events[1]["raw_event"], None)
        self.assertEqual(client.events[1]["is_tombstone"], 1)
        self.assertEqual(client.events[1]["kafka_key"], '{"customer_id":1001}')
        self.assertEqual(len(client.processed_objects), 1)

    def test_replay_recovers_after_event_insert_before_object_registration(self):
        key = "mysql/cdc.foundation_source.customers/partition=0/offsets=10-10.jsonl.gz"
        record = {
            "kafka": {
                "topic": "cdc.foundation_source.customers",
                "partition": 0,
                "offset": 10,
                "timestamp_type": 1,
                "timestamp_ms": 1_700_000_000_000,
                "headers": [],
            },
            "key": {"customer_id": 1001},
            "value": {"op": "c"},
            "tombstone": False,
        }
        body = gzip.compress(json.dumps(record).encode() + b"\n", mtime=0)
        s3 = FakeArchiveS3(body)
        client = FakeReplayClient()
        client.fail_next_registry_insert = True

        with self.assertRaisesRegex(RuntimeError, "simulated registry failure"):
            replay_object(s3, client, "raw", "replay-test", key)

        retry = replay_object(s3, client, "raw", "replay-test", key)

        self.assertEqual(retry.inserted_count, 0)
        self.assertEqual(retry.existing_count, 1)
        self.assertEqual(len(client.events), 1)
        self.assertEqual(len(client.processed_objects), 1)

    def test_rejects_unsafe_replay_target(self):
        with self.assertRaisesRegex(ValueError, "TARGET"):
            validate_target("sandbox; DROP TABLE replay.cdc_events")

    def test_replay_rejects_different_content_for_existing_offset(self):
        key = "mysql/cdc.foundation_source.customers/partition=0/offsets=10-10.jsonl.gz"
        record = {
            "kafka": {
                "topic": "cdc.foundation_source.customers",
                "partition": 0,
                "offset": 10,
                "timestamp_type": 1,
                "timestamp_ms": 1_700_000_000_000,
                "headers": [],
            },
            "key": {"customer_id": 1001},
            "value": {"op": "c"},
            "tombstone": False,
        }
        body = gzip.compress(json.dumps(record).encode() + b"\n", mtime=0)
        client = FakeReplayClient()
        client.events.append(
            {
                "replay_target": "replay-test",
                "kafka_topic": "cdc.foundation_source.customers",
                "kafka_partition": 0,
                "kafka_offset": 10,
                "kafka_key": '{"customer_id":1001}',
                "raw_event": '{"op":"u"}',
                "is_tombstone": 0,
            }
        )

        with self.assertRaisesRegex(ReplayConflictError, "Conteúdo diferente"):
            replay_object(
                FakeArchiveS3(body),
                client,
                "raw",
                "replay-test",
                key,
            )

        self.assertEqual(len(client.events), 1)
        self.assertEqual(client.processed_objects, [])


if __name__ == "__main__":
    unittest.main()
