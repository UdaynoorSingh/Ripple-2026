"""Ripple HTTP API. Run with uvicorn locally or main.handler behind API Gateway / Step Functions."""

from datetime import datetime, timedelta
import logging
from pathlib import Path
from typing import Annotated
from urllib.parse import quote
from uuid import uuid4

from fastapi import Body, Depends, FastAPI, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from mangum import Mangum

import agent
import engine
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
    for person in result.get("stakeholders", []):
        if person["expiresAt"] and person["expiresAt"] <= now():
            person["expiresAt"] = None
    return result


def commit(key, state, revision):
    storage.save(key, state, revision)
    return present(state, revision + 1)


@app.get("/api/state")
@app.get("/api/event")
def current(key: Key):
    return present(*read(key))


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


def _run_disruption_analysis(key: str, state: dict, revision: int, disruption: dict, simulate: bool):
    event = state["event"]
    node_id = disruption.get("nodeId")
    if node_id and not any(n["id"] == node_id for n in event["nodes"]):
        raise HTTPException(422, "Choose an arrangement from this event.")
    limits = {"guests": 10_000, "vip_surge": 5_000, "delay": 1_440, "fog_delay": 1_440, "budget": 100}
    limit = limits.get(disruption["type"])
    if limit and (disruption.get("amount") or 0) > limit:
        raise HTTPException(422, f"Choose an amount up to {limit}.")
    if disruption["type"] in ("guests", "vip_surge"):
        default_add = 25 if disruption["type"] == "vip_surge" else 100
        if event["guests"] + (disruption.get("amount") or default_add) > 100_000:
            raise HTTPException(422, "Total guests cannot exceed 100,000.")
    if disruption["type"] == "delay":
        start = datetime.fromisoformat(f"{event['date']}T{event['time']}")
        if (start + timedelta(minutes=disruption.get("amount") or 120)).year > 2100:
            raise HTTPException(422, "The revised date must be in 2100 or earlier.")

    analysis = services.plan(event, disruption)
    analysis["agent"] = agent.triage_disruption(event, disruption, analysis, state["stakeholders"], key)
    if not simulate:
        plan_id = analysis.get("planId") or (analysis["plans"][0]["id"] if analysis.get("plans") else "plan")
        execution_arn = services.start_approval_flow(key, plan_id, analysis)
        if execution_arn:
            analysis["stepFunctionsExecutionArn"] = execution_arn
        state["analysis"] = analysis
        storage.save(key, state, revision)
    return analysis


@app.post("/api/analyze")
def analyze(key: Key, body: Analyze):
    state, revision = read(key, body.revision)
    disruption = body.disruption.model_dump(exclude_none=True)
    return _run_disruption_analysis(key, state, revision, disruption, body.simulate)


@app.post("/api/disrupt")
def disrupt(key: Key, body: dict = Body(...)):
    """Trigger winter disruption triage + Strands agent + Step Functions gate."""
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
    return _run_disruption_analysis(key, state, revision, disruption, simulate)


@app.delete("/api/analysis")
def dismiss(key: Key, revision: int):
    state, revision = read(key, revision)
    state["analysis"] = None
    return commit(key, state, revision)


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
    new_version(state, event, plan["title"], plan)
    manifest_ref = services.export_manifest(key, plan_id, state, plan)
    state.setdefault("manifests", []).append(manifest_ref)
    result = commit(key, state, revision)
    services.complete_approval_flow(plan_id, {
        "approved": True,
        "planId": plan_id,
        "version": state["version"],
        "manifest": manifest_ref["name"],
    })
    services.notify(
        f"Ripple recovery approved: {plan['title']}",
        f"Organiser approved '{plan['title']}' (v{state['version']}). Manifest {manifest_ref['name']} exported.",
    )
    return result


@app.post("/api/approve")
def approve(key: Key, body: Approve):
    state, revision = read(key, body.revision)
    return _commit_approval(key, state, revision, body.planId)


@app.post("/api/approve/{plan_id}")
def approve_by_id(key: Key, plan_id: str, body: dict = Body(default={})):
    expected = body.get("revision") if isinstance(body, dict) else None
    state, revision = read(key, expected)
    return _commit_approval(key, state, revision, plan_id)


@app.post("/api/restore")
def restore(key: Key, body: Restore):
    state, revision = read(key, body.revision)
    snapshot = next((v for v in state["versions"] if v["version"] == body.version), None)
    if not snapshot:
        raise HTTPException(404, "Version not found.")
    current_event, old = state["event"], snapshot["event"]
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


def _resolve_guest_workspace(request: Request):
    if not storage.cloud():
        key = portal.digest("local-demo")
        return key, *read(key)
    context = request.scope.get("aws.event", {}).get("requestContext", {})
    claims = context.get("authorizer", {}).get("jwt", {}).get("claims", {})
    if claims.get("sub") and claims.get("token_use") == "access":
        key = portal.digest(claims["sub"])
        return key, *read(key)
    keys = list(storage.event_keys())
    if not keys:
        raise HTTPException(404, "No active event workspace found.")
    key = keys[0]
    state, rev = storage.get(key)
    if not state:
        raise HTTPException(404, "Event not found.")
    return key, state, rev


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
        "near_exit": zone.get("near_exit", False) if zone else False,
        "table_id": guest["table_id"],
        "arrival_leg": guest["arrival_leg"],
        "shuttle_wave": guest["shuttle_wave"],
        "shuttle_time": shuttle["scheduled_time"] if shuttle else event["time"],
        "fog_buffer_min": shuttle.get("fog_buffer_min", 0) if shuttle else 0,
        "ceremony_schedule": [
            {"id": t["id"], "title": t["title"], "start_time": t["start_time"], "status": t["status"]}
            for t in event.get("timeline_tasks", [])
        ],
        "checked_in": guest.get("checked_in", False),
        "needs_assistance": guest.get("needs_assistance", False),
        "alert_reason": guest.get("alert_reason", ""),
        "qr_payload": f"RIPPLE:{event['date']}:{guest['id']}:{guest['zone_id']}:{guest['table_id']}:v{state['version']}",
    }


@app.get("/api/pass/{guest_id}")
def guest_pass(guest_id: str, request: Request):
    _, state, _ = _resolve_guest_workspace(request)
    return _build_guest_pass(state, guest_id)


@app.post("/api/pass/{guest_id}/checkin")
def guest_checkin(guest_id: str, body: CheckinRequest, request: Request):
    key, state, revision = _resolve_guest_workspace(request)
    guests = state["event"].get("guests_manifest", [])
    guest = next((g for g in guests if g["id"].lower() == guest_id.lower()), None)
    if not guest:
        raise HTTPException(404, f"Guest pass '{guest_id}' not found.")
    guest["checked_in"] = body.checked_in
    guest["needs_assistance"] = body.needs_assistance
    if body.note:
        guest["alert_reason"] = body.note
    elif body.needs_assistance:
        guest["alert_reason"] = "Guest requested wheelchair/hospitality assistance at arrival"
    elif body.checked_in:
        guest["alert_reason"] = "Checked in at palace gate"
    storage.save(key, state, revision)
    if body.needs_assistance:
        services.notify(
            "Ripple guest assistance requested",
            f"Guest {guest['name']} ({guest['id']}) requested arrival assistance at {guest['zone_id']}.",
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


static = Path(__file__).resolve().parents[1] / "frontend" / "out"
if not storage.cloud() and static.is_dir():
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
