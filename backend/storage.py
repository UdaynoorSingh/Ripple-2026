"""Event aggregates with compare-and-swap writes in both deployment modes.

An approved snapshot, its acknowledgements and link revocations commit together.
Only compressed aggregates are stored. The conservative size cap leaves room for
DynamoDB's key and revision attributes under its 400 KB per-item limit.
"""

import json
import os
import sqlite3
import zlib
from contextlib import closing, contextmanager
from functools import lru_cache
from pathlib import Path

import boto3
from botocore.config import Config


class Conflict(Exception):
    """A concurrent change would be overwritten."""


class StorageLimit(Exception):
    """The event history has reached the demo's storage limit."""


def cloud():
    # Fail closed on Lambda, even if its mode was accidentally omitted.
    return os.getenv("RIPPLE_MODE") == "aws" or bool(os.getenv("AWS_LAMBDA_FUNCTION_NAME"))


@lru_cache(maxsize=5)
def client(service):
    return boto3.client(service, config=Config(
        connect_timeout=2,
        read_timeout=23 if service == "stepfunctions" else 3,
        retries={"total_max_attempts": 1 if service == "stepfunctions" else 2},
    ))


def db_path():
    root = Path(__file__).resolve().parents[1]
    return Path(os.getenv("RIPPLE_DB", root / ".ripple" / "ripple.sqlite3"))


@contextmanager
def database():
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=5)) as conn, conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS events (
            id TEXT PRIMARY KEY, revision INTEGER NOT NULL, payload BLOB NOT NULL
        )""")
        yield conn


def get(key):
    """Return the event and storage revision. Revision 0 means absent."""
    if cloud():
        item = client("dynamodb").get_item(
            TableName=os.environ["RIPPLE_TABLE"], Key={"id": {"S": key}},
            ConsistentRead=True,
        ).get("Item")
        if not item:
            return None, 0
        data, revision = item["payload"]["B"], int(item["revision"]["N"])
    else:
        with database() as conn:
            row = conn.execute(
                "SELECT payload, revision FROM events WHERE id=?", (key,)
            ).fetchone()
        if not row:
            return None, 0
        data, revision = row
    return json.loads(zlib.decompress(data)), revision


def save(key, state, revision):
    """Persist only if the exact revision read by this caller still exists."""
    serialized = json.dumps(state, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    # Reserve space under Lambda's synchronous response ceiling for the
    # API Gateway envelope including escaped UTF-16 and quotation marks.
    if len(json.dumps(serialized)) > 5_500_000:
        raise StorageLimit()
    packed = zlib.compress(serialized.encode())
    if len(packed) > 390_000:
        raise StorageLimit()
    if cloud():
        db = client("dynamodb")
        options = {"ConditionExpression": "attribute_not_exists(#id)", "ExpressionAttributeNames": {"#id": "id"}}
        if revision:
            options = {
                "ConditionExpression": "#revision = :rev",
                "ExpressionAttributeNames": {"#revision": "revision"},
                "ExpressionAttributeValues": {":rev": {"N": str(revision)}},
            }
        try:
            db.put_item(
                TableName=os.environ["RIPPLE_TABLE"],
                Item={
                    "id": {"S": key}, "revision": {"N": str(revision + 1)},
                    "payload": {"B": packed},
                },
                **options,
            )
        except db.exceptions.ConditionalCheckFailedException as exc:
            raise Conflict() from exc
        return
    with database() as conn:
        if revision:
            result = conn.execute(
                "UPDATE events SET payload=?, revision=revision+1 WHERE id=? AND revision=?",
                (packed, key, revision),
            )
        else:
            result = conn.execute(
                "INSERT OR IGNORE INTO events(id,revision,payload) VALUES(?,1,?)",
                (key, packed),
            )
        if not result.rowcount:
            raise Conflict()


def event_keys():
    """Yield only identifiers for scheduled weather checks."""
    if cloud():
        pager = client("dynamodb").get_paginator("scan")
        for page in pager.paginate(
            TableName=os.environ["RIPPLE_TABLE"], ProjectionExpression="#id", ExpressionAttributeNames={"#id": "id"}
        ):
            for item in page["Items"]:
                yield item["id"]["S"]
    else:
        with database() as conn:
            yield from (row[0] for row in conn.execute("SELECT id FROM events"))
