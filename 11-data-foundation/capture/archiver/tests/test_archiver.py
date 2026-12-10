import gzip
import io
import json
import unittest
from botocore.exceptions import ClientError

from archiver import object_key, put_immutable_object, serialize_record
from inspect_archive import ArchiveValidationError, validate_object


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


class ArchiverTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
