"""API integration checks use isolated local SQLite databases or stubbed AWS clients."""

from base64 import b64decode, b64encode
from copy import deepcopy
from io import BytesIO
import json

import pytest
from fastapi.testclient import TestClient

import main
import portal
import services
import storage
import weather


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("RIPPLE_DB", str(tmp_path / "ripple.sqlite3"))
    monkeypatch.delenv("APP_MODE", raising=False)
    monkeypatch.delenv("RIPPLE_MODE", raising=False)
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)
    with TestClient(main.app) as client:
        yield client


def state(api):
    result = api.get("/api/event")
    assert result.status_code == 200
    return result.json()


def report(api, simulate=False, scenario=None):
    return api.post("/api/analyze", json={
        "revision": state(api)["revision"], "simulate": simulate,
        "disruption": scenario or {"type": "rain"},
    })


def approve(api, plan_id="split"):
    return api.post("/api/approve", json={"revision": state(api)["revision"], "planId": plan_id})


def edit(api, event, rev=None):
    return api.post("/api/event", json={"event": event, "revision": rev or state(api)["revision"]})


def link(api, role="catering"):
    result = api.post(f"/api/links/{role}")
    assert result.status_code == 200
    return "/api/portal/" + result.json()["token"]


def test_winter_disrupt_approve_and_live_guest_pass_checkin(api):
    initial = state(api)
    assert initial["event"]["guests"] == 300
    assert initial["health"]["seating_heaters"]["status"] == "Green"

    # Before cold wave, Dadi Maa (G001) is enjoying sunlit Lawn-A.
    dadi_before = api.get("/api/pass/G001").json()
    assert dadi_before["zone_id"] == "Lawn-A"
    assert dadi_before["zone_kind"] == "OUTDOOR_EXPOSED"

    # Trigger cold wave via POST /api/disrupt.
    disrupted = api.post("/api/disrupt", json={"type": "cold_wave", "amount": 5})
    assert disrupted.status_code == 200
    body = disrupted.json()
    assert body["agent"]["sdk"] == "strands-agents"
    assert [t["tool"] for t in body["agent"]["tool_trace"]] == [
        "fetch_event_state", "solve_constraints", "draft_stakeholder_packets",
    ]
    assert len(body["agent"]["stakeholder_packets"]) >= 4
    assert state(api)["health"]["seating_heaters"]["status"] == "Red"

    # Approve via POST /api/approve/{plan_id}.
    approved = api.post("/api/approve/indoor_relocate", json={})
    assert approved.status_code == 200
    next_state = approved.json()
    assert next_state["version"] == 2
    assert len(next_state["manifests"]) == 1
    assert next_state["health"]["seating_heaters"]["status"] == "Green"

    # Dadi Maa's mobile QR pass now shows INDOOR_HEATED!
    dadi_after = api.get("/api/pass/G001").json()
    assert dadi_after["zone_id"] in ("Hall-A", "Hall-B")
    assert dadi_after["zone_kind"] == "INDOOR_HEATED"
    assert dadi_after["version"] == 2

    # Guest taps "Need Assistance" on mobile pass -> reflects in organizer health strip.
    checkin = api.post("/api/pass/G001/checkin", json={
        "checked_in": True, "needs_assistance": True, "note": "Need wheelchair escort at gate",
    })
    assert checkin.status_code == 200
    assert checkin.json()["needs_assistance"] is True
    assert state(api)["health"]["guest_arrivals"]["status"] == "Amber"


@pytest.mark.parametrize("payload,plan_id", [
    ({"type": "fog_delay", "amount": 115}, "stagger_shuttles"),
    ({"type": "vip_surge", "amount": 25}, "annex_vip"),
])
def test_fog_delay_and_vip_surge_end_to_end_via_disrupt(api, payload, plan_id):
    res = api.post("/api/disrupt", json=payload)
    assert res.status_code == 200
    data = res.json()
    chosen = next(p for p in data["plans"] if p["id"] == plan_id)
    assert chosen["eligible"] is True
    assert chosen["violations"] == []
    committed = api.post(f"/api/approve/{plan_id}", json={})
    assert committed.status_code == 200
    assert committed.json()["version"] == 2


def test_no_side_effects_from_simulation_or_forged_plans(api):
    before = state(api)
    assert before["analysis"] is None
    assert before["weather"]["source"] == "demo"
    simulation = report(api, True).json()
    assert len(simulation["affected"]) == 13
    assert state(api) == before
    assert approve(api).status_code == 409
    assert report(api).status_code == 200
    pending = state(api)
    assert pending["event"] == before["event"]
    assert approve(api, "hall").status_code == 422
    assert approve(api, "unknown").status_code == 404
    fake = {"revision": pending["revision"], "planId": "hall", "eligible": True}
    assert api.post("/api/approve", json=fake).status_code == 422
    assert state(api) == pending
    assert approve(api).status_code == 200
    updated = state(api)
    assert updated["version"] == 2
    assert updated["event"]["budget"] == 95_000
    assert updated["versions"][0]["event"] == before["event"]
    assert updated["versions"][1]["plan"]["title"] == "Split Indoor Halls (Hall-A + Hall-B)"
    assert all(n["status"] == "resolved" for n in updated["event"]["nodes"])
    assert approve(api).status_code == 409


def test_builder_dag_validation_and_concurrency(api):
    original = state(api)
    event = deepcopy(original["event"])
    event["edges"].append(["photo", "venue"])
    assert edit(api, event).status_code == 422
    event["edges"].pop()
    event["nodes"].append({"id": "crew", "label": "Crew", "status": "ok", "detail": "Adjust start."})
    event["edges"].append(["photo", "crew"])
    assert edit(api, event).status_code == 200
    assert edit(api, original["event"], original["revision"]).status_code == 409
    assert "crew" in report(api).json()["affected"]
    assert report(api, scenario={"type": "budget", "amount": 120}).status_code == 422
    assert report(api, scenario={"type": "vendor", "nodeId": "missing"}).status_code == 422
    rev = state(api)["revision"]
    assert api.delete(f"/api/analysis?revision={rev}").json()["analysis"] is None


def test_restore_rechecks_availability_and_keeps_history(api):
    report(api)
    approve(api, "tents")
    update = state(api)["event"]
    update["resources"] = []
    assert edit(api, update).status_code == 200

    def restore(version, confirm):
        return api.post("/api/restore", json={
            "version": version, "revision": state(api)["revision"], "confirm": confirm,
        }).json()

    failed = restore(2, True)
    assert any(not check["passed"] for check in failed["checks"])
    assert "state" not in failed
    assert "state" not in restore(1, False)
    assert state(api)["version"] == 3
    reverted = restore(1, True)["state"]
    assert reverted["version"] == 4
    assert reverted["event"]["budget"] == 65_000


def test_scoped_links_remain_current_and_auditable(api):
    url = link(api)
    first = api.get(url)
    assert first.headers["cache-control"] == "private, no-store"
    original = first.json()
    assert original["role"] == "Catering Lead"
    assert "_links" not in state(api)
    internal, _ = storage.get(portal.digest("local-demo"))
    assert url.split("/")[-1] not in json.dumps(internal)
    report(api)
    approve(api)
    current = api.get(url).json()
    assert current["previous"] == original["current"]
    assert "Hall-A" in current["current"]
    assert current["status"] == "pending"
    answer = {"status": "accepted", "version": 1, "note": "Ready"}
    assert api.post(url, json=answer).status_code == 409
    answer["version"] = 2
    accepted = api.post(url, json=answer).json()
    assert accepted["status"] == "accepted"
    assert api.post(url, json=answer).json() == accepted
    answer.update(status="assistance", note="Need an extra table")
    assert api.post(url, json=answer).json()["status"] == "assistance"
    answer.update(status="issue", note="Kitchen not ready")
    issue = api.post(url, json=answer).json()
    assert issue["history"][-1]["note"] == answer["note"]
    assert state(api)["analysis"]["disruption"]["nodeId"] == "catering"
    assert set(state(api)["analysis"]["affected"]) == {"catering", "counters", "power"}
    new_url = link(api)
    assert api.get(url).status_code == 404
    assert api.get(new_url).json() == issue
    api.delete("/api/links/catering")
    assert api.get(new_url).status_code == 404


def test_weather_scheduled_alert_and_failure(api, monkeypatch):
    original = state(api)
    sent = []
    monkeypatch.setattr(services, "notify", lambda *args: sent.append(args))
    live = {**original["weather"], "source": "live", "temperature": 6}
    monkeypatch.setattr(weather, "fetch_weather", lambda event: live)
    assert main.handler({"task": "weather"}, None)["updated"] == 1
    assert api.post("/api/weather").json() == live
    assert len(sent) == 1

    def broken(event):
        raise weather.WeatherError("Service unavailable.")

    monkeypatch.setattr(weather, "fetch_weather", broken)
    assert api.post("/api/weather").status_code == 503


def test_private_documents(api):
    def send(name, data):
        return api.post("/api/documents", params={"name": name}, content=data,
                        headers={"Content-Type": "application/pdf"})

    pdf = b"%PDF-1.4\nexample"
    assert send("../bad", pdf).status_code == 422
    assert send("bad.pdf", b"not a pdf").status_code == 415
    assert send("large.pdf", pdf + bytes(services.MAX_FILE_SIZE)).status_code == 413
    response = send("Floor plan.pdf", pdf)
    assert response.status_code == 200
    document = state(api)["documents"][0]
    download = api.get(f"/api/documents/{document['id']}")
    assert download.content == pdf


def test_cloud_never_trusts_identity_headers(api, monkeypatch):
    monkeypatch.setenv("APP_MODE", "aws")
    fake = {"x-user-id": "admin", "Authorization": "Bearer invalid"}
    assert api.get("/api/state", headers=fake).status_code == 401
    assert api.get("/api/portal/invalid").status_code == 404
    assert api.post("/api/weather", headers=fake).status_code == 401


def test_gateway_lambda_and_step_functions_task_token_end_to_end(api, monkeypatch):
    """Verify HTTP API v2, DynamoDB CAS, Step Functions .waitForTaskToken, S3 manifests, and SNS."""
    monkeypatch.setenv("APP_MODE", "aws")
    for variable in (
        "RIPPLE_TABLE", "RIPPLE_WORKFLOW_ARN", "RIPPLE_APPROVAL_FLOW_ARN",
        "RIPPLE_TOPIC_ARN", "RIPPLE_BUCKET",
    ):
        monkeypatch.setenv(variable, variable)
    blobs, events, alerts, sfn_calls = {}, {}, [], []

    class AWS:
        def get_item(self, **kw):
            return {"Item": events.get(kw["Key"]["id"]["S"])}

        def put_item(self, **kw):
            item = kw["Item"]
            key = item["id"]["S"]
            if not key.startswith("TASK#"):
                if key in events:
                    assert kw["ExpressionAttributeValues"][":rev"] == events[key]["revision"]
                else:
                    assert kw["ConditionExpression"] == "attribute_not_exists(#id)"
            events[key] = item

        def delete_item(self, **kw):
            events.pop(kw["Key"]["id"]["S"], None)

        def put_object(self, **kw):
            blobs[kw["Key"]] = kw["Body"]

        def get_object(self, **kw):
            return {"Body": BytesIO(blobs[kw["Key"]])}

        def publish(self, **kw):
            alerts.append(kw)

        def start_sync_execution(self, **kw):
            return {"status": "TIMED_OUT"}

        def start_execution(self, **kw):
            sfn_calls.append(("start_execution", json.loads(kw["input"])))
            return {"executionArn": "arn:aws:states:ap-south-1:123:execution:flow:1"}

        def send_task_success(self, **kw):
            sfn_calls.append(("send_task_success", kw["taskToken"], json.loads(kw["output"])))

    monkeypatch.setattr(storage, "client", lambda service: AWS())

    def call(method, path, sub="alice", data=None):
        ctx = {"http": {"method": method, "path": path.split("?")[0], "sourceIp": "127.0.0.1"}}
        if sub:
            ctx["authorizer"] = {"jwt": {"claims": {"sub": sub, "token_use": "access"}}}
        binary = isinstance(data, bytes)
        event = {
            "version": "2.0", "requestContext": ctx,
            "headers": {"content-type": "application/pdf" if binary else "application/json"},
            "rawQueryString": path.partition("?")[2], "isBase64Encoded": binary,
            "body": b64encode(data).decode() if binary else json.dumps(data),
        }
        result = main.handler(event, None)
        if result["statusCode"] != 200:
            return result["statusCode"]
        return b64decode(result["body"]) if result["isBase64Encoded"] else json.loads(result["body"])

    assert call("GET", "/api/state", None) == 401
    state_a = call("GET", "/api/event")
    assert state_a["revision"] == 1

    # 1. Trigger cold_wave disruption -> starts Step Functions execution.
    disrupt_res = call("POST", "/api/disrupt", data={"type": "cold_wave", "amount": 5})
    assert disrupt_res["stepFunctionsExecutionArn"].startswith("arn:aws:states:")
    assert sfn_calls[0][0] == "start_execution"

    # 2. Simulate Step Functions invoking Lambda with .waitForTaskToken.
    gate = main.handler({
        "task": "approval_gate",
        "taskToken": "tok-xyz-123",
        "planId": "indoor_relocate",
        "organiserKey": portal.digest("alice"),
    }, None)
    assert gate["status"] == "WAITING_FOR_ORGANIZER"

    # 3. Organizer approves -> DynamoDB CAS write, S3 manifest export, SNS notify, SendTaskSuccess.
    approved = call("POST", "/api/approve/indoor_relocate", data={})
    assert approved["version"] == 2
    assert len(alerts) == 1
    assert any(k.endswith("manifest-v2-indoor_relocate.json") for k in blobs)
    assert sfn_calls[1][0] == "send_task_success"
    assert sfn_calls[1][1] == "tok-xyz-123"
