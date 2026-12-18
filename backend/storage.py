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
    # Support both APP_MODE (local|aws) and legacy RIPPLE_MODE, failing closed on Lambda.
    mode = (os.getenv("APP_MODE") or os.getenv("RIPPLE_MODE") or "").strip().lower()
    if mode == "local" and not os.getenv("AWS_LAMBDA_FUNCTION_NAME"):
        return False
    return mode == "aws" or bool(os.getenv("AWS_LAMBDA_FUNCTION_NAME"))


@lru_cache(maxsize=6)
def client(service):
    region = os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION") or "ap-south-1"
    return boto3.client(
        service,
        region_name=region,
        config=Config(
            connect_timeout=2,
            read_timeout=23 if service == "stepfunctions" else 3,
            retries={"total_max_attempts": 1 if service == "stepfunctions" else 2},
        ),
    )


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
    """Yield only organiser event identifiers for scheduled weather checks."""
    if cloud():
        pager = client("dynamodb").get_paginator("scan")
        for page in pager.paginate(
            TableName=os.environ["RIPPLE_TABLE"], ProjectionExpression="#id", ExpressionAttributeNames={"#id": "id"}
        ):
            for item in page["Items"]:
                key = item["id"]["S"]
                if not key.startswith("TASK#"):
                    yield key
    else:
        with database() as conn:
            yield from (row[0] for row in conn.execute("SELECT id FROM events WHERE id NOT LIKE 'TASK#%'"))


def save_task_token(plan_id: str, organiser_key: str, task_token: str):
    """Store a Step Functions .waitForTaskToken in the single table."""
    payload = json.dumps({"organiserKey": organiser_key, "taskToken": task_token}).encode()
    packed = zlib.compress(payload)
    item_id = f"TASK#{plan_id}"
    if cloud():
        client("dynamodb").put_item(
            TableName=os.environ["RIPPLE_TABLE"],
            Item={"id": {"S": item_id}, "revision": {"N": "1"}, "payload": {"B": packed}},
        )
        return
    with database() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO events(id,revision,payload) VALUES(?,1,?)",
            (item_id, packed),
        )


def pop_task_token(plan_id: str, organiser_key=None) -> str | None:
    """Retrieve and consume a stored Step Functions taskToken if present."""
    item_id = f"TASK#{plan_id}"
    if cloud():
        db = client("dynamodb")
        item = db.get_item(
            TableName=os.environ["RIPPLE_TABLE"], Key={"id": {"S": item_id}}, ConsistentRead=True
        ).get("Item")
        if not item:
            return None
        data = json.loads(zlib.decompress(item["payload"]["B"]))
        if organiser_key and data["organiserKey"] != organiser_key:
            return None
        db.delete_item(TableName=os.environ["RIPPLE_TABLE"], Key={"id": {"S": item_id}})
        return data.get("taskToken")
    with database() as conn:
        row = conn.execute("SELECT payload FROM events WHERE id=?", (item_id,)).fetchone()
        if not row:
            return None
        data = json.loads(zlib.decompress(row[0]))
        if organiser_key and data["organiserKey"] != organiser_key:
            return None
        conn.execute("DELETE FROM events WHERE id=?", (item_id,))
        return data.get("taskToken")
