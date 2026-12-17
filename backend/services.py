"""Adapters for Step Functions, SNS, EventBridge and private S3 attachments."""

import json
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import HTTPException

import engine
import storage
import weather
from events import deadline, now

logger = logging.getLogger(__name__)
AWS_ERRORS = (BotoCoreError, ClientError)
MAX_FILE_SIZE = 3 * 1024 * 1024
FILE_TYPES = {
    "application/pdf": b"%PDF-",
    "image/png": b"\x89PNG\r\n\x1a\n",
    "image/jpeg": b"\xff\xd8\xff",
}


def notify(subject, message):
    """The SNS topic is shared. Avoid publishing private event, guest or link data."""
    if storage.cloud():
        try:
            storage.client("sns").publish(
                TopicArn=os.environ["RIPPLE_TOPIC_ARN"], Subject=subject, Message=message,
            )
        except AWS_ERRORS:
            # A notification failure cannot undo an already committed change.
            logger.warning("SNS notification failed (%s)", subject)


def plan(event, disruption):
    if not storage.cloud():
        return engine.analyze(event, disruption, use_bedrock=False)
    try:
        response = storage.client("stepfunctions").start_sync_execution(
            stateMachineArn=os.environ["RIPPLE_WORKFLOW_ARN"],
            input=json.dumps({"event": event, "disruption": disruption}, ensure_ascii=False),
        )
        if response.get("status") == "SUCCEEDED":
            return json.loads(response["output"])
        logger.warning("Recovery workflow returned %s", response.get("status"))
    except AWS_ERRORS:
        logger.warning("Recovery workflow unavailable")
    result = engine.analyze(event, disruption, use_bedrock=False)
    result["message"] = "AWS workflow unavailable. These alternatives use local planning rules."
    return result


def refresh(key, event_state, revision):
    forecast = weather.fetch_weather(event_state["event"])
    prior = event_state["weather"]
    event_state["weather"] = forecast
    storage.save(key, event_state, revision)

    def risk(item):
        return item["rain"] >= 60 or "fog" in item["description"].lower()

    if risk(forecast) and not (prior and prior["source"] == "live" and risk(prior)):
        notify("Ripple weather alert", "Rain or fog may affect an event. Review the forecast in Ripple.")
    return forecast


def _refresh_one(key):
    state, revision = storage.get(key)
    if state and deadline(state["event"]) > now():
        try:
            refresh(key, state, revision)
        except (storage.Conflict, weather.WeatherError):
            return False
        return True
    return False


def monitor():
    """EventBridge invokes this task outside the HTTP router."""
    with ThreadPoolExecutor(max_workers=4) as pool:
        return {"updated": sum(pool.map(_refresh_one, storage.event_keys()))}


def upload(key, state, revision, name, content_type, data):
    if content_type not in FILE_TYPES or not data.startswith(FILE_TYPES[content_type]):
        raise HTTPException(415, "Choose a PDF, PNG or JPEG file.")
    if len(data) > MAX_FILE_SIZE:
        raise HTTPException(413, "Choose a file up to 3 MiB.")
    if len(state["documents"]) >= 32:
        raise HTTPException(409, "The event already has 32 documents.")
    identifier = uuid4().hex
    reference = {"id": identifier, "name": name, "size": len(data), "createdAt": now()}
    state["documents"].append(reference)
    if storage.cloud():
        s3 = storage.client("s3")
        params = {"Bucket": os.environ["RIPPLE_BUCKET"], "Key": f"{key}/documents/{identifier}"}
        s3.put_object(**params, Body=data, ContentType=content_type)
    else:
        path = storage.db_path().parent / "documents" / identifier
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    try:
        storage.save(key, state, revision)
    except (storage.Conflict, storage.StorageLimit):
        # No document reference was committed, so discard this specific new blob.
        if storage.cloud():
            s3.delete_object(**params)
        else:
            path.unlink(missing_ok=True)
        raise


def download(key, state, identifier):
    doc = next((item for item in state["documents"] if item["id"] == identifier), None)
    if doc is None:
        raise HTTPException(404, "Document not found.")
    if storage.cloud():
        response = storage.client("s3").get_object(
            Bucket=os.environ["RIPPLE_BUCKET"], Key=f"{key}/documents/{identifier}"
        )
        data = response["Body"].read()
    else:
        data = (storage.db_path().parent / "documents" / identifier).read_bytes()
    return doc["name"], data
