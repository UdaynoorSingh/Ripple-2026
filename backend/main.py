"""Ripple HTTP API. Run with uvicorn locally or main.handler behind API Gateway."""

import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Annotated
from urllib.parse import quote
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from mangum import Mangum

import engine
import portal
import services
import storage
import weather
from events import Analyze, Approve, Edit, Invite, Reply, Restore, initial_state, new_version, now

app = FastAPI(title="Ripple", docs_url=None, redoc_url=None, openapi_url=None)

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
    # Only the API Gateway integration supplies aws.event. Never trust identity
    # headers or client-supplied organiser IDs.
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
    for person in result["stakeholders"]:
        if person["expiresAt"] and person["expiresAt"] <= now():
            person["expiresAt"] = None
    return result


def commit(key, state, revision):
    storage.save(key, state, revision)
    return present(state, revision + 1)


@app.get("/api/state")
def current(key: Key):
    return present(*read(key))


@app.post("/api/event")
def update(key: Key, body: Edit):
    state, revision = read(key, body.revision)
    event = body.event.model_dump(mode="json")
    # Resource commitments are derived by the server at approval time.
    event["requiredResources"] = state["event"].get("requiredResources", [])
    new_version(state, event, "Event arrangements updated")
    return commit(key, state, revision)


@app.post("/api/analyze")
def analyze(key: Key, body: Analyze):
    state, revision = read(key, body.revision)
    event = state["event"]
    disruption = body.disruption.model_dump(exclude_none=True)
    node_id = disruption.get("nodeId")
    if node_id and not any(n["id"] == node_id for n in event["nodes"]):
        raise HTTPException(422, "Choose an arrangement from this event.")
    limits = {"guests": 10_000, "delay": 1_440, "budget": 100}
    limit = limits.get(disruption["type"])
    if limit and disruption.get("amount", 0) > limit:
        raise HTTPException(422, f"Choose an amount up to {limit}.")
    if disruption["type"] == "guests" and event["guests"] + disruption.get("amount", 100) > 100_000:
        raise HTTPException(422, "Total guests cannot exceed 100,000.")
    if disruption["type"] == "delay":
        start = datetime.fromisoformat(f"{event['date']}T{event['time']}")
        if (start + timedelta(minutes=disruption.get("amount", 120))).year > 2100:
            raise HTTPException(422, "The revised date must be in 2100 or earlier.")
    analysis = services.plan(event, disruption)
    if not body.simulate:
        state["analysis"] = analysis
        storage.save(key, state, revision)
    return analysis


@app.delete("/api/analysis")
def dismiss(key: Key, revision: int):
    state, revision = read(key, revision)
    state["analysis"] = None
    return commit(key, state, revision)


@app.post("/api/approve")
def approve(key: Key, body: Approve):
    state, revision = read(key, body.revision)
    analysis = state["analysis"]
    if not analysis:
        raise HTTPException(409, "Report a disruption before approving a recovery plan.")
    plan = next((item for item in analysis["plans"] if item["id"] == body.planId), None)
    if not plan:
        raise HTTPException(404, "Choose a plan for the current disruption.")
    if not plan["eligible"] or not all(check["passed"] for check in plan["checks"]):
        raise HTTPException(422, "Resolve every failed validation check before approval.")
    try:
        event = engine.apply_plan(state["event"], analysis, plan)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    new_version(state, event, plan["title"], plan)
    result = commit(key, state, revision)
    services.notify("Ripple recovery approved", "An organiser approved a recovery plan. Check Ripple for updates.")
    return result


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
    if event.get("task") == "weather" and "requestContext" not in event:
        return services.monitor()
    return http(event, context)
