"""Ripple HTTP API. Run with uvicorn locally or main.handler behind API Gateway / Step Functions."""

import asyncio
from datetime import datetime, timedelta
import json
import logging
from math import floor
import secrets
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote
from uuid import uuid4

from fastapi import Body, Depends, FastAPI, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import ValidationError
from fastapi.staticfiles import StaticFiles
from mangum import Mangum

import agent
import engine
import incident
import ml_risk
import portal
import services
import storage
import weather
from events import (
    Analyze,
    Approve,
    CheckinRequest,
    Disruption,
    Edit,
    Incident,
    Invite,
    Reply,
    Restore,
    compute_health,
    initial_state,
    new_version,
    now,
)

app = FastAPI(title="Ripple", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["authorization", "content-type"],
)

# The portal path contains a secret. Do not retain these requests in access logs.
for name in ("uvicorn.access", "mangum.http"):
    logging.getLogger(name).addFilter(lambda record: "/api/portal/" not in record.getMessage())


@app.middleware("http")
async def private_responses(request: Request, call_next):
    response = await call_next(request)
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "private, no-store"
    return response


@app.exception_handler(storage.Conflict)
def conflict(request, exc):
    return JSONResponse({"detail": "The event changed. Refresh and try again."}, status_code=409)


@app.exception_handler(storage.StorageLimit)
def full(request, exc):
    return JSONResponse({"detail": "The event history reached its storage limit."}, status_code=507)


@app.exception_handler(RequestValidationError)
def invalid(request, exc):
    problem = exc.errors()[0]
    message = problem["msg"].removeprefix("Value error, ")
    path = ".".join(str(item) for item in problem["loc"][1:])
    return JSONResponse({"detail": f"{path}: {message}" if path else message}, status_code=422)


def unavailable(request, exc):
    return JSONResponse({"detail": "An AWS service is unavailable. Please try again."}, status_code=503)


for error_type in services.AWS_ERRORS:
    app.add_exception_handler(error_type, unavailable)


def organiser(request: Request):
    if not storage.cloud():
        return portal.digest("local-demo")
    context = request.scope.get("aws.event", {}).get("requestContext", {})
    claims = context.get("authorizer", {}).get("jwt", {}).get("claims", {})
    if not claims.get("sub") or claims.get("token_use") != "access":
        raise HTTPException(401, "Sign in with your organiser account.")
    return portal.digest(claims["sub"])


Key = Annotated[str, Depends(organiser)]


def read(key, expected=None):
    state, revision = storage.get(key)
    if state is None:
        state = initial_state(engine.RESOURCES, demo=not storage.cloud())
        if storage.cloud():
            state["_pass_secret"] = secrets.token_hex(32)
        try:
            storage.save(key, state, 0)
            revision = 1
        except storage.Conflict:
            state, revision = storage.get(key)
    if expected is not None and expected != revision:
        raise storage.Conflict()
    return state, revision


def present(state, revision):
    result = {key: value for key, value in state.items() if not key.startswith("_")}
    result["revision"] = revision
    result["sourceAvailable"] = not storage.cloud() and (static / "Ripple.zip").is_file()
    if "event" in result:
        result["health"] = compute_health(state)
        result["ml_risk"] = ml_risk.predict(state["event"], state.get("weather"))
    for person in result.get("stakeholders", []):
        if person["expiresAt"] and person["expiresAt"] <= now():
            person["expiresAt"] = None
    return result


def commit(key, state, revision):
    storage.save(key, state, revision)
    return present(state, revision + 1)


@app.get("/api/state")
@app.get("/api/event")
def current(key: Key, since: int | None = None):
    state, revision = read(key)
    if revision == since:
        # Weather age changes even when nobody edits the event. Avoid sending
        # all 300 guests, plan drafts and historical snapshots on every poll.
        return {"revision": revision, "unchanged": True,
                "ml_risk": ml_risk.predict(state["event"], state.get("weather"))}
    return present(state, revision)


@app.post("/api/event")
def update(key: Key, body: Edit):
    state, revision = read(key, body.revision)
    event = body.event.model_dump(mode="json")
    event["requiredResources"] = state["event"].get("requiredResources", [])
    # Preserve seeded operational manifests if client didn't modify them explicitly.
    for field in ("zones", "guests_manifest", "exclude_pairs", "shuttles", "timeline_tasks"):
        if not event.get(field) and state["event"].get(field):
            event[field] = state["event"][field]
    new_version(state, event, "Event arrangements updated")
    return commit(key, state, revision)


def _cold_forecast(state):
    forecast = state.get("weather") or {}
    if forecast.get("source") == "live":
        risk = ml_risk.predict(state["event"], forecast)
        if not risk["is_stale"] and risk["temperature_c"] < engine.COLD_THRESHOLD_C:
            return max(-30, floor(risk["temperature_c"]))
    return None


def _run_disruption_analysis(key: str, state: dict, revision: int, disruption: dict, simulate: bool, stream=False):
    event = state["event"]
    # Timeline controls specify exact IDs. Avoid guessing a vendor or a stage from its title.
    if task_id := disruption.get("taskId"):
        task = next((t for t in event.get("timeline_tasks", []) if t["id"] == task_id), None)
        minutes = disruption.get("amount")
        if not task or disruption["type"] != "delay" or not minutes or not 1 <= minutes <= 1440:
            raise HTTPException(422, "Choose an existing stage and a delay of 1 to 1,440 minutes.")
        facts = incident.Entities(timeline_node=task_id, delay_minutes=minutes)
        disruption.update(nodeId=task["node_id"], note=f"{task['title']} delayed by {minutes} min",
                          incident={**facts.model_dump(), "types": ["delay"], "source": "timeline",
                                    "nodes": [task["node_id"]]})
    node_id = disruption.get("nodeId")
    if node_id and not any(n["id"] == node_id for n in event["nodes"]):
        raise HTTPException(422, "Choose an arrangement from this event.")
    limits = {"guests": 10_000, "vip_surge": 5_000, "delay": 1_440, "fog_delay": 1_440, "fog": 1_440, "budget": 100}
    limit = limits.get(disruption["type"])
    if limit and disruption.get("amount", 1) <= 0:
        raise HTTPException(422, "Enter a positive amount.")
    if event["guests"] + disruption.get("incident", {}).get("guest_delta", 0) > 100_000:
        raise HTTPException(422, "Total guests cannot exceed 100,000.")
    if limit and (disruption.get("amount") or 0) > limit:
        raise HTTPException(422, f"Choose an amount up to {limit}.")
    if disruption["type"] in ("guests", "vip_surge"):
        default_add = 25
        if event["guests"] + (disruption.get("amount") or default_add) > 100_000:
            raise HTTPException(422, "Total guests cannot exceed 100,000.")
    if disruption["type"] == "delay":
        start = datetime.fromisoformat(f"{event['date']}T{event['time']}")
        if (start + timedelta(minutes=disruption.get("amount") or 120)).year > 2100:
            raise HTTPException(422, "The revised date must be in 2100 or earlier.")

    if (cold := _cold_forecast(state)) is not None:
        disruption["forecast_temperature"] = cold
    args = (key, state, revision, disruption, simulate)
    if stream and not storage.cloud():
        return StreamingResponse(_stream_council(args), media_type="application/x-ndjson")
    return _solve(*args)


async def _stream_council(args):
    """Deliver actual completed stages as they run on the local server."""
    loop = asyncio.get_running_loop()
    queue = asyncio.Queue()

    def send(step):
        loop.call_soon_threadsafe(queue.put_nowait, {"step": step})

    async def work():
        try:
            result = await run_in_threadpool(_solve, *args, send)
            await queue.put({"analysis": result})
        except storage.Conflict:
            await queue.put({"error": "The event changed. Refresh and try again."})
        except Exception:
            logging.exception("Council stream failed")
            await queue.put({"error": "Could not complete this analysis. Please retry."})

    task = asyncio.create_task(work())
    while True:
        message = await queue.get()
        yield json.dumps(message, ensure_ascii=False) + "\n"
        if "step" not in message:
            break
    await task


def _solve(key, state, revision, disruption, simulate, emit=None):
    previous_gate = (state.get("analysis") or {}).get("approvalGate")
    analysis = services.plan(state["event"], disruption)
    if disruption.get("incident"):
        analysis["incident"] = disruption["incident"]
    agent.triage_disruption(analysis, state["stakeholders"], state.get("weather"), emit)
    if not simulate:
        if previous_gate:
            services.fail_approval_flow(previous_gate, "Replaced by a newer disruption report.", organiser_key=key)
        gate = uuid4().hex
        execution_arn = services.start_approval_flow(key, gate, analysis)
        if execution_arn:
            analysis["stepFunctionsExecutionArn"] = execution_arn
            analysis["approvalGate"] = gate
        state["analysis"] = analysis
        storage.save(key, state, revision)
    return analysis


@app.post("/api/analyze")
def analyze(key: Key, body: Analyze):
    state, revision = read(key, body.revision)
    disruption = body.disruption.model_dump(exclude_none=True)
    return _run_disruption_analysis(key, state, revision, disruption, body.simulate)


@app.post("/api/disrupt")
def disrupt(key: Key, body: dict = Body(...), stream: bool = False):
    """Trigger winter disruption triage + Strands agent + Step Functions gate."""
    try:
        if "disruption" in body:
            parsed = Analyze.model_validate(body)
            state, revision = read(key, parsed.revision)
            disruption = parsed.disruption.model_dump(exclude_none=True)
            simulate = parsed.simulate
        else:
            simulate = bool(body.pop("simulate", False))
            rev = body.pop("revision", None)
            parsed_d = Disruption.model_validate(body)
            state, revision = read(key, rev)
            disruption = parsed_d.model_dump(exclude_none=True)
    except ValidationError as exc:
        raise HTTPException(422, exc.errors()[0]["msg"]) from exc
    return _run_disruption_analysis(key, state, revision, disruption, simulate, stream)


@app.post("/api/incident")
def report_incident(key: Key, body: Incident, stream: bool = False):
    state, revision = read(key, body.revision)
    try:
        disruption = incident.parse(body.text, state["event"], agent.consult)
    except (ValueError, OverflowError) as exc:
        raise HTTPException(422, "Check the incident, delay (up to 24 hours) and additional guests.") from exc
    return _run_disruption_analysis(key, state, revision, disruption, body.simulate, stream)


@app.delete("/api/analysis")
def dismiss(key: Key, revision: int):
    state, revision = read(key, revision)
    gate = (state.get("analysis") or {}).get("approvalGate")
    state["analysis"] = None
    result = commit(key, state, revision)
    if gate:
        services.fail_approval_flow(gate, "Disruption report dismissed by organiser.", organiser_key=key)
    return result


def _commit_approval(key: str, state: dict, revision: int, plan_id: str):
    analysis = state["analysis"]
    if not analysis:
        raise HTTPException(409, "Report a disruption before approving a recovery plan.")
    plan = next((item for item in analysis["plans"] if item["id"] == plan_id), None)
    if not plan:
        raise HTTPException(404, "Choose a plan for the current disruption.")
    if not plan["eligible"] or not all(check["passed"] for check in plan["checks"]):
        raise HTTPException(422, "Resolve every failed validation check before approval.")
    try:
        event = engine.apply_plan(state["event"], analysis, plan)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if (cold := _cold_forecast(state)) is not None:
        heated = {z["id"] for z in event["zones"] if z["kind"] == "INDOOR_HEATED"}
        if any((g["elderly"] or g["wheelchair"]) and g["zone_id"] not in heated
               for g in event["guests_manifest"]):
            raise HTTPException(409, "The forecast is now below 8°C. Reanalyse the report for indoor seating.")
        event["temperature"] = min(event["temperature"], cold)
    # Personal messages stay on the recipient's pass and in private storage.
    # Never include them in a shared SNS topic or duplicate them in history.
    messages = {item["guest_id"]: item for item in plan.get("guest_packets", [])}
    for guest in event["guests_manifest"]:
        if guest["id"] in messages:
            packet = messages[guest["id"]]
            guest["alert_reason"] = packet["en"] + " · " + packet["hi"]
    for packet in plan.get("stakeholder_packets", []):
        for node in event["nodes"]:
            if node["id"] == packet["node_id"]:
                node["detail"] = (packet["en"] + " · " + packet["hi"])[:500]
    snapshot = {k: v for k, v in plan.items() if k not in {"guest_packets", "stakeholder_packets"}}
    new_version(state, event, plan["title"], snapshot)
    manifest_ref = services.export_manifest(key, plan_id, state, plan)
    state.setdefault("manifests", []).append(manifest_ref)
    result = commit(key, state, revision)
    services.complete_approval_flow(analysis.get("approvalGate", plan_id), {
        "approved": True,
        "planId": plan_id,
        "version": state["version"],
        "manifest": manifest_ref["name"],
    }, legacy_id=plan_id, organiser_key=key)
    affected_roles = [
        p["role"] for p in state.get("stakeholders", [])
        if p.get("nodeId") in plan.get("changes", {})
    ]
    services.notify(
        f"Ripple recovery approved: {plan['title']}",
        f"Organiser approved '{plan['title']}' (v{state['version']}). Manifest {manifest_ref['name']} exported.",
        affected_roles or None,
    )
    return result


@app.post("/api/approve")
def approve(key: Key, body: Approve):
    state, revision = read(key, body.revision)
    return _commit_approval(key, state, revision, body.plan_variant or body.planId)


@app.post("/api/approve/{plan_id}")
def approve_by_id(key: Key, plan_id: str, body: dict = Body(default={})):
    expected = body.get("revision") if isinstance(body, dict) else None
    state, revision = read(key, expected)
    choice = body.get("plan_variant", plan_id)
    if not isinstance(choice, str) or ("plan_variant" in body and choice not in engine.VARIANTS):
        raise HTTPException(422, "Unknown plan variant.")
    return _commit_approval(key, state, revision, choice)


@app.post("/api/restore")
def restore(key: Key, body: Restore):
    state, revision = read(key, body.revision)
    snapshot = next((v for v in state["versions"] if v["version"] == body.version), None)
    if not snapshot:
        raise HTTPException(404, "Version not found.")
    current_event, old = state["event"], snapshot["event"]
    if (cold := _cold_forecast(state)) is not None:
        current_event = {**current_event, "temperature": min(cold, current_event["temperature"])}
    checks = engine.validate_restore(current_event, old)
    response = {"checks": checks}
    if body.confirm and checks and all(check["passed"] for check in checks):
        event = engine.restore_event(current_event, old)
        new_version(state, event, f"Restored version {body.version}")
        response["state"] = commit(key, state, revision)
        services.notify("Ripple event restored", "An organiser restored an earlier event version.")
    return response


@app.post("/api/stakeholders")
def invite(key: Key, body: Invite):
    state, revision = read(key, body.revision)
    node = next((item for item in state["event"]["nodes"] if item["id"] == body.nodeId), None)
    if node is None:
        raise HTTPException(422, "Select an existing arrangement from the approved event.")
    identifier = uuid4().hex
    state["stakeholders"].insert(0, {
        "id": identifier, "name": body.name, "role": node["label"], "nodeId": node["id"],
        "status": "pending", "history": [], "expiresAt": None,
    })
    state.setdefault("_joined", {})[identifier] = state["version"]
    return commit(key, state, revision)


@app.post("/api/links/{stakeholder_id}")
def link(key: Key, stakeholder_id: str):
    return portal.issue(key, *read(key), stakeholder_id)


@app.delete("/api/links/{stakeholder_id}")
def revoke(key: Key, stakeholder_id: str):
    return portal.issue(key, *read(key), stakeholder_id, revoke=True)


@app.get("/api/portal/{token}")
def assignment(token: str):
    _, state, _, person = portal.lookup(token)
    return portal.view(state, person)


@app.post("/api/portal/{token}")
def reply(token: str, body: Reply):
    return portal.respond(token, body)


def _resolve_guest_workspace(request: Request, guest_id: str):
    if not storage.cloud():
        key = portal.digest("local-demo")
        return key, *read(key)
    context = request.scope.get("aws.event", {}).get("requestContext", {})
    claims = context.get("authorizer", {}).get("jwt", {}).get("claims", {})
    if claims.get("sub") and claims.get("token_use") == "access":
        key = portal.digest(claims["sub"])
        return key, *read(key)
    auth = request.headers.get("authorization", "")
    return portal.read_guest(auth.removeprefix("RipplePass "), guest_id)


@app.post("/api/guest-links/{guest_id}")
def issue_guest_link(key: Key, guest_id: str):
    state, revision = read(key)
    card = _build_guest_pass(state, guest_id)
    token = ""
    if storage.cloud():
        # Migrate existing events on first authenticated access.
        if not state.get("_pass_secret"):
            state["_pass_secret"] = secrets.token_hex(32)
            storage.save(key, state, revision)
        token = portal.guest_token(key, state, card["guest_id"])
    return {"pass": card, "token": token}


@app.delete("/api/guest-links/{guest_id}")
def rotate_guest_link(key: Key, guest_id: str):
    if not storage.cloud():
        raise HTTPException(400, "Local sample passes do not require private links.")
    state, revision = read(key)
    card = _build_guest_pass(state, guest_id)
    state.setdefault("_pass_secret", secrets.token_hex(32))
    state.setdefault("_pass_revocations", {})[card["guest_id"]] = secrets.token_hex(16)
    token = portal.guest_token(key, state, card["guest_id"])
    storage.save(key, state, revision)
    return {"pass": card, "token": token}


def _build_guest_pass(state: dict, guest_id: str) -> dict:
    event = state["event"]
    guests = event.get("guests_manifest", [])
    guest = next((g for g in guests if g["id"].lower() == guest_id.lower()), None)
    if not guest:
        raise HTTPException(404, f"Guest pass '{guest_id}' not found.")
    zone = next((z for z in event.get("zones", []) if z["id"] == guest["zone_id"]), None)
    shuttle = next((s for s in event.get("shuttles", []) if s["id"] == guest["shuttle_wave"]), None)
    return {
        "guest_id": guest["id"],
        "name": guest["name"],
        "family_group": guest["family_group"],
        "elderly": guest["elderly"],
        "wheelchair": guest["wheelchair"],
        "vip": guest["vip"],
        "event_name": event["name"],
        "venue": event["venue"],
        "city": event["city"],
        "date": event["date"],
        "time": event["time"],
        "version": state["version"],
        "zone_id": guest["zone_id"],
        "zone_name": zone["name"] if zone else guest["zone_id"],
        "zone_kind": zone["kind"] if zone else "INDOOR_HEATED",
        "heaters": zone.get("heaters", 0) if zone else 0,
        "near_exit": any(t["id"] == guest["table_id"] and t["near_exit"] for t in zone["tables"]) if zone else False,
        "table_id": guest["table_id"],
        "arrival_leg": guest["arrival_leg"],
        "shuttle_wave": guest["shuttle_wave"],
        "shuttle_time": shuttle["scheduled_time"] if shuttle else event["time"],
        "fog_buffer_min": shuttle.get("fog_buffer_min", 0) if shuttle else 0,
        "ceremony_schedule": [
            {"id": t["id"], "title": t["title"], "start_time": t["start_time"], "status": t["status"],
             "day_offset": t.get("day_offset", 0)}
            for t in event.get("timeline_tasks", [])
        ],
        "checked_in": guest.get("checked_in", False),
        "needs_assistance": guest.get("needs_assistance", False),
        "alert_reason": guest.get("alert_reason", ""),
        "qr_payload": f"RIPPLE:{event['date']}:{guest['id']}:{guest['zone_id']}:{guest['table_id']}:v{state['version']}",
    }


@app.get("/api/pass/{guest_id}")
def guest_pass(guest_id: str, request: Request):
    _, state, _ = _resolve_guest_workspace(request, guest_id)
    return _build_guest_pass(state, guest_id)


@app.post("/api/pass/{guest_id}/checkin")
def guest_checkin(guest_id: str, body: CheckinRequest, request: Request):
    key, state, revision = _resolve_guest_workspace(request, guest_id)
    guests = state["event"].get("guests_manifest", [])
    guest = next((g for g in guests if g["id"].lower() == guest_id.lower()), None)
    if not guest:
        raise HTTPException(404, f"Guest pass '{guest_id}' not found.")
    # Keep seating and transport guidance visible after check-in. Repeated
    # taps must not broadcast duplicate requests or advance the revision.
    # Guests can ask for help before arrival. Change only the specified flag,
    # so a stale pass cannot silently undo a newer check-in or request.
    fields = body.model_fields_set
    arrived = body.checked_in if "checked_in" in fields or "needs_assistance" not in fields else guest["checked_in"]
    assistance = body.needs_assistance if "needs_assistance" in fields else guest["needs_assistance"]
    new_request = assistance and not guest["needs_assistance"]
    if (guest["checked_in"] == arrived and guest["needs_assistance"] == assistance
            and (not body.note or guest.get("checkin_note") == body.note)):
        return _build_guest_pass(state, guest_id)
    guest["checked_in"] = arrived
    guest["needs_assistance"] = assistance
    if body.note:
        guest["checkin_note"] = body.note
    storage.save(key, state, revision)
    if new_request:
        services.notify(
            "Ripple guest assistance requested",
            "A guest requested arrival assistance. Open the organiser dashboard for details.",
        )
    return _build_guest_pass(state, guest_id)


@app.post("/api/weather")
def forecast(key: Key):
    try:
        return services.refresh(key, *read(key))
    except weather.WeatherError as exc:
        raise HTTPException(503, str(exc)) from exc


@app.post("/api/documents")
async def add_document(key: Key, name: str, request: Request):
    if (not name.strip() or len(name) > 180 or any(ord(c) < 32 or c in "/\\" for c in name)):
        raise HTTPException(422, "Choose a valid filename of up to 180 characters.")
    data = bytearray()
    async for part in request.stream():
        if len(data) + len(part) > services.MAX_FILE_SIZE:
            raise HTTPException(413, "Choose a file up to 3 MiB.")
        data.extend(part)
    state, revision = await run_in_threadpool(read, key)
    await run_in_threadpool(
        services.upload, key, state, revision, name, request.headers.get("content-type"), bytes(data),
    )
    return present(state, revision + 1)


@app.get("/api/documents/{identifier}")
def document(key: Key, identifier: str):
    state, _ = read(key)
    name, data = services.download(key, state, identifier)
    return Response(
        data, media_type="application/octet-stream",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"},
    )


@app.get("/api/manifests/{identifier}")
def manifest(key: Key, identifier: str, format: Literal["json", "csv"] = "json"):
    state, _ = read(key)
    name, data, media_type = services.download_manifest(key, state, identifier, format)
    return Response(
        data,
        media_type=media_type,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"},
    )


static = Path(__file__).resolve().parents[1] / "frontend" / "out"
if not storage.cloud() and static.is_dir():
    @app.get("/pass")
    def guest_page():
        return FileResponse(static / "pass.html")

    app.mount("/", StaticFiles(directory=static, html=True), name="web")


http = Mangum(app, lifespan="off")


def handler(event, context):
    task = event.get("task")
    if "requestContext" not in event:
        if task == "weather":
            return services.monitor()
        if task == "approval_gate":
            storage.save_task_token(event["planId"], event["organiserKey"], event["taskToken"])
            return {"status": "WAITING_FOR_ORGANIZER", "planId": event["planId"]}
        if task == "commit_broadcast":
            return {"status": "BROADCAST_CONFIRMED", "detail": event}
    return http(event, context)
