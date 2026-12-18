"""Adapters for Step Functions (.waitForTaskToken), SNS, S3 manifests, and EventBridge."""

from concurrent.futures import ThreadPoolExecutor
import json
import logging
import os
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


def notify(subject, message, roles=None):
    """Publish a generic or plan-level alert to the shared SNS topic in AWS mode."""
    if storage.cloud() and os.getenv("RIPPLE_TOPIC_ARN"):
        kwargs = {
            "TopicArn": os.environ["RIPPLE_TOPIC_ARN"],
            "Subject": subject[:100],
            "Message": message,
        }
        if roles:
            kwargs["MessageAttributes"] = {
                "affectedRoles": {
                    "DataType": "String.Array",
                    "StringValue": json.dumps(sorted(set(roles))),
                }
            }
        try:
            storage.client("sns").publish(**kwargs)
        except AWS_ERRORS:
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
    except (*AWS_ERRORS, KeyError):
        logger.warning("Recovery workflow unavailable")
    result = engine.analyze(event, disruption, use_bedrock=False)
    result["message"] = "AWS workflow unavailable. These alternatives use local planning rules."
    return result


def start_approval_flow(key: str, plan_id: str, analysis: dict) -> str | None:
    """Start RippleApprovalFlow (Step Functions .waitForTaskToken) when in AWS mode."""
    flow_arn = os.getenv("RIPPLE_APPROVAL_FLOW_ARN")
    if not storage.cloud() or not flow_arn:
        return None
    try:
        payload = {
            "organiserKey": key,
            "planId": plan_id,
            "disruptionType": analysis.get("disruption", {}).get("type", "custom"),
            "severity": analysis.get("severity", "Amber"),
        }
        resp = storage.client("stepfunctions").start_execution(
            stateMachineArn=flow_arn,
            name=f"ripple-{plan_id}-{uuid4().hex[:8]}",
            input=json.dumps(payload, ensure_ascii=False),
        )
        return resp.get("executionArn")
    except AWS_ERRORS:
        logger.warning("Step Functions approval flow start failed (%s)", plan_id)
        return None


def complete_approval_flow(plan_id: str, result_summary: dict, legacy_id=None, organiser_key=None) -> bool:
    """Resume the paused Step Functions execution via SendTaskSuccess."""
    token = storage.pop_task_token(plan_id, organiser_key)
    if not token and legacy_id and legacy_id != plan_id:
        token = storage.pop_task_token(legacy_id, organiser_key)
    if not token:
        return False
    if not storage.cloud():
        return True
    try:
        storage.client("stepfunctions").send_task_success(
            taskToken=token,
            output=json.dumps(result_summary, ensure_ascii=False),
        )
        return True
    except AWS_ERRORS:
        logger.warning("Step Functions SendTaskSuccess failed (%s)", plan_id)
        return False


def fail_approval_flow(plan_id: str, reason: str, legacy_id=None, organiser_key=None) -> bool:
    """Close a superseded or dismissed Step Functions .waitForTaskToken gate cleanly."""
    token = storage.pop_task_token(plan_id, organiser_key)
    if not token and legacy_id and legacy_id != plan_id:
        token = storage.pop_task_token(legacy_id, organiser_key)
    if not token:
        return False
    if not storage.cloud():
        return True
    try:
        storage.client("stepfunctions").send_task_failure(
            taskToken=token,
            error="SupersededOrDismissed",
            cause=reason[:256],
        )
        return True
    except AWS_ERRORS:
        logger.warning("Step Functions SendTaskFailure failed (%s)", plan_id)
        return False


def export_manifest(key: str, plan_id: str, state: dict, approved_plan: dict) -> dict:
    """Export updated seating & shuttle manifest JSON to S3 (AWS) or .ripple/manifests (local)."""
    event = state["event"]
    manifest = {
        "eventName": event["name"],
        "venue": event["venue"],
        "city": event["city"],
        "version": state["version"],
        "planId": plan_id,
        "planTitle": approved_plan["title"],
        "exportedAt": now(),
        "zones": [
            {
                "id": z["id"],
                "name": z["name"],
                "kind": z["kind"],
                "max_capacity": z["max_capacity"],
                "assigned": sum(1 for g in event.get("guests_manifest", []) if g.get("zone_id") == z["id"]),
            }
            for z in event.get("zones", [])
        ],
        "shuttles": event.get("shuttles", []),
        "timeline_tasks": event.get("timeline_tasks", []),
        "guests_count": len(event.get("guests_manifest", [])),
        "guests": [
            {
                "id": g["id"],
                "name": g["name"],
                "zone_id": g["zone_id"],
                "table_id": g["table_id"],
                "shuttle_wave": g["shuttle_wave"],
                "elderly": g.get("elderly", False),
                "wheelchair": g.get("wheelchair", False),
                "vip": g.get("vip", False),
            }
            for g in event.get("guests_manifest", [])
        ],
        "diffs": approved_plan.get("diffs", {}),
    }
    raw = json.dumps(manifest, ensure_ascii=False, indent=2).encode()
    filename = f"manifest-v{state['version']}-{plan_id}.json"
    if storage.cloud() and os.getenv("RIPPLE_BUCKET"):
        try:
            storage.client("s3").put_object(
                Bucket=os.environ["RIPPLE_BUCKET"],
                Key=f"{key}/manifests/{filename}",
                Body=raw,
                ContentType="application/json",
            )
        except AWS_ERRORS:
            logger.warning("S3 manifest export failed (%s)", filename)
    else:
        dest = storage.db_path().parent / "manifests" / filename
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)
    return {
        "id": uuid4().hex[:12],
        "name": filename,
        "size": len(raw),
        "createdAt": now(),
    }


def download_manifest(key: str, state: dict, identifier: str, fmt: str = "json"):
    """Retrieve an exported seating/shuttle manifest as JSON or CSV."""
    import csv
    import io

    item = next(
        (m for m in state.get("manifests", []) if m["id"] == identifier or m["name"] == identifier),
        None,
    )
    if item is None:
        raise HTTPException(404, "Manifest not found.")
    if storage.cloud() and os.getenv("RIPPLE_BUCKET"):
        response = storage.client("s3").get_object(
            Bucket=os.environ["RIPPLE_BUCKET"], Key=f"{key}/manifests/{item['name']}"
        )
        raw = response["Body"].read()
    else:
        path = storage.db_path().parent / "manifests" / item["name"]
        if not path.is_file():
            raise HTTPException(404, "Manifest file is missing from local storage.")
        raw = path.read_bytes()
    if fmt == "csv":
        parsed = json.loads(raw)
        rows = parsed.get("guests") or state["event"].get("guests_manifest", [])
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["guest_id", "name", "zone_id", "table_id", "shuttle_wave", "elderly", "wheelchair", "vip"])
        for g in rows:
            writer.writerow([
                g.get("id", ""),
                g.get("name", ""),
                g.get("zone_id", ""),
                g.get("table_id", ""),
                g.get("shuttle_wave", ""),
                bool(g.get("elderly")),
                bool(g.get("wheelchair")),
                bool(g.get("vip")),
            ])
        csv_name = item["name"].removesuffix(".json") + ".csv"
        return csv_name, buf.getvalue().encode("utf-8"), "text/csv; charset=utf-8"
    return item["name"], raw, "application/json"


def refresh(key, event_state, revision):
    forecast = weather.fetch_weather(event_state["event"])
    prior = event_state["weather"]
    event_state["weather"] = forecast
    storage.save(key, event_state, revision)

    def risk(item):
        return item["rain"] >= 60 or item.get("temperature", 14) < 8 or "fog" in item["description"].lower()

    if risk(forecast) and not (prior and prior["source"] == "live" and risk(prior)):
        notify("Ripple winter weather alert", "Fog, rain, or cold wave (<8°C) detected for Udaipur. Review Ripple.")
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
