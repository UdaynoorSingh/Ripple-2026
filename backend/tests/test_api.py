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


def variants(data):
    return {plan["plan_variant"]: plan for plan in data["plans"] if "plan_variant" in plan}


@pytest.mark.parametrize("variant", ["min_churn", "zero_cold_risk"])
def test_compound_incident_and_commit_chosen_plan(api, variant):
    before = state(api)
    assert before["ml_risk"]["source"] == "offline-fallback"
    response = api.post("/api/incident", json={
        "text": "  CATERER van... stuck 40MINS!!   +15 EARLY guests. ", "revision": before["revision"],
    })
    assert response.status_code == 200
    data = response.json()
    item = data["incident"]
    assert item["guest_delta"] == 15 and item["delay_minutes"] == 40
    assert item["vendor"] == "catering" and item["timeline_node"] == "dinner"
    assert set(item["types"]) == {"vendor", "delay", "guests"}
    assert {"catering", "transport", "seating", "counters"} <= set(data["affected"])
    assert data["event"]["guests"] == 315
    assert {step["agent"] for step in data["council_trace"]} == {"Forecaster", "Optimizer", "Comms"}
    assert all({"step", "timestamp", "tool", "summary"} <= set(step) for step in data["council_trace"])
    choices = variants(data)
    assert set(choices) == {"min_churn", "zero_cold_risk"}
    for plan in choices.values():
        assert plan["eligible"] and not plan["violations"]
        assert plan["moved_guests"] + plan["unchanged_guests"] == 315
        assert plan["delay_minutes"] == 40
        assert {t["id"]: t["after_time"] for t in plan["diffs"]["timeline_shifts"]} == {
            "dinner": "19:40", "bidaai": "21:10"}
        assert all(s["before_time"] == "New wave" for s in plan["diffs"]["shuttle_updates"])
        assert all(p["node_id"] in plan["changes"] for p in plan["stakeholder_packets"])
        assert all(p["en"] and p["hi"] for p in plan["guest_packets"] + plan["stakeholder_packets"])
    compact, heated = choices["min_churn"], choices["zero_cold_risk"]
    assert compact["moved_guests"] == 15 and heated["moved_guests"] == 135
    assert compact["cost_impact"] < heated["cost_impact"]
    assert compact["comfort_score"] < heated["comfort_score"]
    assert not any(p["guest_id"] == "G001" for p in compact["guest_packets"])
    assert any(p["guest_id"] == "G001" and "दादी माँ" in p["hi"] for p in heated["guest_packets"])
    assert state(api)["event"] == before["event"]
    assert api.post("/api/approve", json={"plan_variant": variant, "revision": before["revision"]}).status_code == 409
    result = api.post("/api/approve", json={"plan_variant": variant, "revision": state(api)["revision"]})
    assert result.status_code == 200
    committed = result.json()
    assert committed["versions"][-1]["plan"]["id"] == variant
    assert committed["event"]["budget"] == before["event"]["budget"] - choices[variant]["cost"]
    assert committed["event"]["guests"] == 315
    assert ("Annex" in committed["event"]["requiredResources"]) == (variant == "zero_cold_risk")
    assert committed["event"]["unavailable"] == []
    assert committed["analysis"] is None
    assert api.post("/api/approve/" + variant, json={}).status_code == 409


@pytest.mark.parametrize("kind,amount", [("fog_delay", 115), ("cold_wave", 5), ("vip_surge", 25)])
def test_winter_council_and_approval(api, kind, amount):
    data = api.post("/api/disrupt", json={"type": kind, "amount": amount}).json()
    assert "ml_risk" in data
    compact, warm = variants(data).values()
    assert all(p["eligible"] and p["violations"] == [] for p in (compact, warm))
    assert compact["moved_guests"] < warm["moved_guests"]
    assert len(warm["guest_packets"]) >= 120
    if kind == "cold_wave":
        assert data["ml_risk"]["temperature_c"] == 5
        assert data["ml_risk"]["flags"][0]["level"] == "Red"
        assert all(p["guest_id"] != "G002" for p in compact["guest_packets"])
    result = api.post("/api/approve/zero_cold_risk", json={})
    assert result.status_code == 200
    event = result.json()["event"]
    assert all(g["zone_id"] in {"Hall-A", "Hall-B", "Annex-C"} for g in event["guests_manifest"])
    assert "दादी माँ" in api.get("/api/pass/G001").json()["alert_reason"]


def test_bounded_annex_and_repeated_guest_ids(api):
    for _ in range(2):
        data = api.post("/api/disrupt", json={"type": "vip_surge", "amount": 25}).json()
        assert variants(data)["zero_cold_risk"]["eligible"]
        event = api.post("/api/approve/zero_cold_risk", json={}).json()["event"]
        assert len({g["id"] for g in event["guests_manifest"]}) == event["guests"]
        assert sum(z["id"] == "Annex-C" for z in event["zones"]) == 1
    data = api.post("/api/disrupt", json={"type": "vip_surge", "amount": 25}).json()
    assert not variants(data)["zero_cold_risk"]["eligible"]
    assert api.post("/api/approve/zero_cold_risk", json={}).status_code == 422


def test_incident_stream_leg_zone_and_no_simulation_write(api):
    before = state(api)
    response = api.post("/api/incident?stream=true", json={
        "text": "Vande Bharat 20979 held by fog for 1 hr 10 min, Lawn B", "simulate": True})
    entries = [json.loads(row) for row in response.text.splitlines()]
    result = entries[-1]["analysis"]
    assert [entry["step"] for entry in entries[:-1]] == result["council_trace"]
    assert result["incident"]["zone"] == "Lawn-B"
    assert result["incident"]["delay_minutes"] == 70
    changes = variants(result)["min_churn"]["diffs"]["shuttle_updates"]
    assert [wave["id"] for wave in changes] == ["Wave-3"]
    assert changes[0]["fog_buffer_min"] == 20
    assert state(api)["revision"] == before["revision"]


@pytest.mark.parametrize("text", [" ", "unrecognised issue", "25000 more guests", "90 hours late", "x" * 501])
def test_invalid_incident(api, text):
    assert api.post("/api/incident", json={"text": text}).status_code == 422
    assert state(api)["analysis"] is None


def test_cloud_council_uses_three_scoped_strands_agents_and_offline_fallback(api, monkeypatch):
    event = state(api)
    data = main.engine.analyze(event["event"], {"type": "cold_wave", "amount": 5})
    roles = []
    monkeypatch.setattr(storage, "cloud", lambda: True)
    monkeypatch.setenv("RIPPLE_BEDROCK_MODEL", "test-model")
    monkeypatch.setattr(main.agent, "BedrockModel", lambda **kwargs: object())

    class StubAgent:
        def __init__(self, name, tools, **kwargs):
            self.name = name
            roles.append((name, tools))

        def __call__(self, prompt):
            assert "Kamla Devi" not in prompt
            return {"Forecaster": "Watch Lawn-A.", "Optimizer": "Compare both options.",
                    "Comms": "Review assignments. कृपया जाँचें।"}[self.name]

    monkeypatch.setattr(main.agent, "Agent", StubAgent)
    original = deepcopy(data)
    result = main.agent.triage_disruption(data, event["stakeholders"], event["weather"])
    assert [r[0] for r in roles] == ["Forecaster", "Optimizer", "Comms"]
    assert all(len(tools) == 1 for _, tools in roles)
    assert roles[0][1][0]("Lawn-A") == data["ml_risk"]["zones"]["Lawn-A"]
    assert len(roles[1][1][0]("min_churn")["checks"]) == 7
    assert "Catering Lead" in roles[2][1][0]("zero_cold_risk")["roles"]
    assert result["agent"]["source"] == "strands-bedrock"

    def unavailable(**kwargs):
        raise RuntimeError("offline")

    monkeypatch.setattr(main.agent, "BedrockModel", unavailable)
    fallback = main.agent.triage_disruption(original, event["stakeholders"], event["weather"])
    assert fallback["agent"]["source"] == "strands-local"
    assert all(p["eligible"] for p in variants(fallback).values())


def test_chosen_variant_resumes_original_gate(api, monkeypatch):
    calls = []
    monkeypatch.setattr(services, "start_approval_flow", lambda key, gate, analysis: "test-execution")
    monkeypatch.setattr(services, "complete_approval_flow",
                        lambda gate, result, **kwargs: calls.append((gate, result["planId"])))
    data = api.post("/api/incident", json={"text": "Lawn A cold wave at 4°C"}).json()
    assert data["planId"] == "min_churn"
    approved = api.post("/api/approve/zero_cold_risk", json={"revision": state(api)["revision"]})
    assert approved.status_code == 200
    assert calls == [(data["approvalGate"], "zero_cold_risk")]


def test_cloud_parser_rejects_unknown_nodes_and_respects_explicit_numbers(api):
    event = state(api)["event"]
    parsed = main.incident.parse("caterer held for 1h10m", event, lambda *_: '{"vendor":"missing"}')
    assert parsed["incident"]["source"] == "local" and parsed["incident"]["delay_minutes"] == 70
    parsed = main.incident.parse("15 extra guests, cake is late", event,
                                 lambda *_: '{"vendor":"catering","guest_delta":70}')
    assert parsed["incident"]["source"] == "bedrock"
    assert parsed["incident"]["guest_delta"] == 15 and parsed["nodeId"] == "catering"


def test_stale_and_live_weather_in_disruption(api, monkeypatch):
    snap = {**state(api)["weather"], "source": "live", "temperature": 5}
    monkeypatch.setattr(weather, "fetch_weather", lambda _: snap)
    api.post("/api/weather")
    data = api.post("/api/incident", json={"text": "Caterer stuck 30 min", "simulate": True}).json()
    assert data["ml_risk"]["source"] == "open-meteo-live"
    assert variants(data)["min_churn"]["moved_guests"] > 0
    snap["stale"] = True
    api.post("/api/weather")
    assert state(api)["ml_risk"]["source"] == "offline-fallback"


def test_timeline_cycle_cannot_be_approved(api):
    event = state(api)["event"]
    event["timeline_tasks"][0]["depends_on"] = ["bidaai"]
    assert edit(api, event).status_code == 200
    data = api.post("/api/disrupt", json={"type": "fog_delay", "amount": 115}).json()
    for plan in variants(data).values():
        assert not plan["eligible"] and any("Timeline" in v for v in plan["violations"])
        assert api.post("/api/approve/" + plan["id"], json={}).status_code == 422


def test_missing_humidity_does_not_suppress_a_live_cold_warning(api, monkeypatch):
    sample = {**state(api)["weather"], "source": "live", "temperature": 4}
    del sample["relative_humidity_2m"]
    monkeypatch.setattr(weather, "fetch_weather", lambda _: sample)
    api.post("/api/weather")
    data = api.post("/api/incident", json={"text": "dinner delayed by 30 min"}).json()
    assert data["ml_risk"]["source"] == "offline-fallback"
    assert data["ml_risk"]["temperature_c"] == 4
    assert variants(data)["min_churn"]["moved_guests"] > 0
    assert api.post("/api/approve/min_churn", json={}).status_code == 200
    assert api.get("/api/pass/G001").json()["zone_kind"] == "INDOOR_HEATED"


def test_seat_limits_and_new_rsvps_are_checked_on_approval(api):
    initial = state(api)["event"]
    tables = {(z["id"], t["id"]): t["capacity"] for z in initial["zones"] for t in z["tables"]}
    for g in initial["guests_manifest"]:
        tables[(g["zone_id"], g["table_id"])] -= 1
    assert min(tables.values()) >= 0
    initial["guests_manifest"][1]["table_id"] = "missing"
    edit(api, initial)
    data = api.post("/api/incident", json={"text": "15 more guests"}).json()
    assert not variants(data)["min_churn"]["eligible"]
    assert api.post("/api/approve/min_churn", json={}).status_code == 422


def test_cloud_guest_pass_scope_rotation_expiry_and_no_workspace_scan(api, monkeypatch):
    original = state(api)
    workspaces = {portal.digest(name): deepcopy(original) for name in ["alice", "bob"]}
    for snapshot in workspaces.values():
        snapshot.pop("ml_risk")
    monkeypatch.setattr(storage, "cloud", lambda: True)
    monkeypatch.setattr(storage, "get", lambda key: (workspaces.get(key), 1))
    monkeypatch.setattr(storage, "save", lambda key, data, revision: workspaces.update({key: data}))
    monkeypatch.setattr(storage, "event_keys", lambda: pytest.fail("No workspace scan for a guest pass"))
    monkeypatch.setattr(services, "notify", lambda *args: None)
    assert api.post("/api/guest-links/G003").status_code == 401
    assert api.get("/api/pass/G003").status_code == 404
    assert api.post("/api/pass/G003/checkin", json={}).status_code == 404
    alice = portal.digest("alice")
    bob = portal.digest("bob")
    main.app.dependency_overrides[main.organiser] = lambda: alice
    try:
        issued = api.post("/api/guest-links/G003").json()
        assert issued["pass"]["guest_id"] == "G003"
        assert "_pass_secret" not in state(api)
        headers = {"Authorization": "RipplePass " + issued["token"]}
        assert api.get("/api/pass/G003", headers=headers).status_code == 200
        assert api.get("/api/pass/G001", headers=headers).status_code == 404
        assert api.post("/api/pass/G001/checkin", headers=headers, json={}).status_code == 404
        other = {"Authorization": headers["Authorization"].replace(alice, bob)}
        assert api.get("/api/pass/G003", headers=other).status_code == 404
        assert api.post("/api/pass/G003/checkin", headers=headers, json={}).status_code == 200
        assert workspaces[alice]["event"]["guests_manifest"][2]["checked_in"]
        assert not workspaces[bob]["event"]["guests_manifest"][2]["checked_in"]
        rotated = api.delete("/api/guest-links/G003").json()
        assert api.get("/api/pass/G003", headers=headers).status_code == 404
        replacement = {"Authorization": "RipplePass " + rotated["token"]}
        assert api.get("/api/pass/G003", headers=replacement).status_code == 200
        monkeypatch.setattr(portal, "now", lambda: "2101-01-01T00:00:00+00:00")
        assert api.get("/api/pass/G003", headers=replacement).status_code == 404
    finally:
        main.app.dependency_overrides.pop(main.organiser)


def test_attendance_change_preserved_after_approval_and_duplicate_help_is_idempotent(api, monkeypatch):
    alerts = []
    monkeypatch.setattr(services, "notify", lambda *args: alerts.append(args))
    before = state(api)
    record = api.post("/api/disrupt", json={"type": "cold_wave", "amount": 5}).json()
    assert record["agent"]["tool_calls"] == 4
    assert [s["tool"] for s in record["council_trace"] if s.get("runtime") == "Strands SDK"] == [
        "predict_risk", "solve_constraints", "solve_constraints", "draft_stakeholder_packets"]
    body = {"checked_in": True, "needs_assistance": True, "note": "Wheelchair escort"}
    assert not api.get("/api/pass/G001").json()["near_exit"]
    first = api.post("/api/pass/G001/checkin", json=body)
    assert first.status_code == 200
    pending = state(api)
    assert api.post("/api/pass/G001/checkin", json=body).json() == first.json()
    assert state(api)["revision"] == pending["revision"]
    assert len(alerts) == 1 and "G001" not in str(alerts)
    assert api.post("/api/approve/min_churn", json={"revision": before["revision"]}).status_code == 409
    approved = api.post("/api/approve/min_churn", json={"revision": pending["revision"]})
    assert approved.status_code == 200
    card = api.get("/api/pass/G001").json()
    assert card["checked_in"] and card["needs_assistance"] and "दादी" in card["alert_reason"]
    resolved = api.post("/api/pass/G001/checkin", json={"checked_in": True, "needs_assistance": False}).json()
    assert not resolved["needs_assistance"] and resolved["alert_reason"] == card["alert_reason"]


def test_small_poll_and_anonymous_simulation_leave_pending_report_untouched(api):
    api.post("/api/incident", json={"text": "Caterer stuck 40 min, 15 early guests"})
    before = state(api)
    rev = before["revision"]
    full = api.get(f"/api/state?since={rev - 1}")
    small = api.get(f"/api/state?since={rev}")
    assert full.json()["analysis"]["incident"]["guest_delta"] == 15
    assert small.json() == {"revision": rev, "unchanged": True, "ml_risk": before["ml_risk"]}
    assert len(small.content) < len(full.content) / 50
    for payload in [{"type": "cold_wave"}, {"type": "vip_surge"}, {"type": "fog_delay"}]:
        response = api.post("/api/disrupt", json={**payload, "simulate": True, "revision": rev})
        assert response.status_code == 200
        assert len(variants(response.json())) == 2
    assert state(api)["analysis"] == before["analysis"]
    assert state(api)["revision"] == rev


def test_assistance_before_arrival_is_independent_of_checkin(api):
    route = "/api/pass/G003/checkin"
    help_first = api.post(route, json={"needs_assistance": True}).json()
    assert help_first["needs_assistance"] and not help_first["checked_in"]
    assert "120/300 arrived" in state(api)["health"]["guest_arrivals"]["detail"]
    arrived = api.post(route, json={"checked_in": True}).json()
    assert arrived["needs_assistance"] and arrived["checked_in"]
    resolved = api.post(route, json={"needs_assistance": False}).json()
    assert not resolved["needs_assistance"] and resolved["checked_in"]
    assert "121/300 checked in" in state(api)["health"]["guest_arrivals"]["detail"]


def test_vendor_issue_is_logged_without_replacing_pending_decision(api):
    url = link(api)
    pending = report(api, scenario={"type": "cold_wave", "amount": 5}).json()
    answer = {"version": 1, "status": "issue", "note": "Kitchen closed"}
    assert api.post(url, json=answer).json()["status"] == "issue"
    current = state(api)
    assert current["analysis"] == pending
    vendor = next(p for p in current["stakeholders"] if p["id"] == "catering")
    assert vendor["history"][-1]["note"] == "Kitchen closed"


def test_restore_keeps_actual_arrivals_requests_and_budget(api):
    report(api, scenario={"type": "fog_delay", "amount": 115})
    committed = approve(api, "min_churn").json()
    api.post("/api/pass/G003/checkin", json={"checked_in": True, "needs_assistance": True, "note": "At gate"})
    result = api.post("/api/restore", json={
        "version": 1, "revision": state(api)["revision"], "confirm": True,
    }).json()
    assert "state" in result, result["checks"]
    restored = result["state"]["event"]
    assert restored["budget"] == committed["event"]["budget"]
    assert restored["shuttles"][0]["scheduled_time"] == "15:20"
    guest = next(g for g in restored["guests_manifest"] if g["id"] == "G003")
    assert guest["checked_in"] and guest["needs_assistance"] and guest["checkin_note"] == "At gate"


@pytest.mark.parametrize("kind,check", [("cold_wave", "Accessibility"), ("vip_surge", "Capacity")])
def test_restore_cannot_expose_vulnerable_guests_or_drop_help_requests(api, kind, check):
    report(api, scenario={"type": kind})
    assert approve(api, "min_churn").status_code == 200
    if kind == "vip_surge":
        assert api.post("/api/pass/VIP01/checkin", json={"needs_assistance": True}).status_code == 200
    before = state(api)
    result = api.post("/api/restore", json={
        "version": 1, "revision": before["revision"], "confirm": True,
    }).json()
    assert "state" not in result
    assert check in [c["name"] for c in result["checks"] if not c["passed"]]
    assert state(api)["revision"] == before["revision"]


def test_new_forecast_below_eight_invalidates_exposed_plan_even_when_rounded(api, monkeypatch):
    report(api, scenario={"type": "fog_delay", "amount": 115})
    sample = {**state(api)["weather"], "source": "live", "temperature": 8, "temperature_2m": 7.9}
    monkeypatch.setattr(weather, "fetch_weather", lambda event: sample)
    api.post("/api/weather")
    assert approve(api, "min_churn").status_code == 409
    assert state(api)["version"] == 1
    result = report(api, scenario={"type": "fog_delay", "amount": 115}).json()
    assert result["ml_risk"]["temperature_c"] == 7.9
    assert variants(result)["min_churn"]["moved_guests"] == 23
    assert approve(api, "min_churn").status_code == 200



@pytest.mark.parametrize("task,minutes,expected", [
    ("dinner", 15, {"dinner": 15}),
    ("dinner", 40, {"dinner": 40, "bidaai": 10}),
    ("checkin", 60, {"checkin": 60, "baraat": 45, "varmala": 30, "dinner": 10}),
    ("arrival", 90, {"arrival": 90, "checkin": 90, "baraat": 75, "varmala": 60, "dinner": 40, "bidaai": 10}),
])
def test_timeline_stage_preview_and_commit(api, task, minutes, expected):
    before = state(api)
    body = {"type": "delay", "taskId": task, "amount": minutes}
    response = api.post("/api/disrupt", json={"disruption": body, "simulate": True, "revision": before["revision"]})
    assert response.status_code == 200, response.text[:200]
    preview = response.json()
    assert preview["incident"]["timeline_node"] == task
    assert preview["incident"]["source"] == "timeline"
    assert state(api)["revision"] == before["revision"]
    assert state(api)["analysis"] is None
    for plan in variants(preview).values():
        assert {s["id"]: s["shift_min"] for s in plan["diffs"]["timeline_shifts"]} == expected
    assert report(api, scenario=body).status_code == 200
    after = approve(api, "min_churn").json()
    assert after["version"] == 2 and after["event"]["time"] == before["event"]["time"]
    assert after["event"]["guests"] == before["event"]["guests"]
    assert after["event"]["shuttles"] == before["event"]["shuttles"]
    guest = api.get("/api/pass/G003").json()["ceremony_schedule"]
    times = {s["id"]: s["start_time"] for s in guest}
    for change in variants(preview)["min_churn"]["diffs"]["timeline_shifts"]:
        assert times[change["id"]] == change["after_time"]


def test_timeline_midnight_pass_and_second_approval(api):
    for minutes in (180, 15):
        assert report(api, scenario={"type": "delay", "taskId": "bidaai", "amount": minutes}).status_code == 200
        assert approve(api, "min_churn").status_code == 200
    schedule = api.get("/api/pass/G003").json()["ceremony_schedule"]
    departure = next(row for row in schedule if row["id"] == "bidaai")
    assert departure["start_time"] == "00:15" and departure["day_offset"] == 1


@pytest.mark.parametrize("kind,task,minutes", [
    ("delay", "unknown", 45), ("delay", "dinner", 0), ("delay", "bidaai", 1441), ("rain", "arrival", 30),
])
def test_invalid_stage_does_not_replace_report(api, kind, task, minutes):
    report(api, scenario={"type": "cold_wave"})
    saved = state(api)
    result = report(api, scenario={"type": kind, "taskId": task, "amount": minutes})
    assert result.status_code == 422
    assert state(api)["revision"] == saved["revision"]


def test_manifest_download_json_and_csv(api):
    assert api.post("/api/disrupt", json={"type": "cold_wave", "amount": 5}).status_code == 200
    committed = api.post("/api/approve/min_churn", json={}).json()
    manifest = committed["manifests"][0]

    json_resp = api.get(f"/api/manifests/{manifest['id']}?format=json")
    assert json_resp.status_code == 200
    assert json_resp.headers["content-type"].startswith("application/json")
    payload = json_resp.json()
    assert payload["planId"] == "min_churn"
    assert len(payload["guests"]) == 300

    csv_resp = api.get(f"/api/manifests/{manifest['id']}?format=csv")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    lines = csv_resp.text.strip().splitlines()
    assert lines[0] == "guest_id,name,zone_id,table_id,shuttle_wave,elderly,wheelchair,vip"
    assert len(lines) == 301
    assert api.get("/api/manifests/missing").status_code == 404


def test_step_functions_gate_cancelled_on_dismiss_and_replace_and_sns_attributes(api, monkeypatch):
    monkeypatch.setenv("APP_MODE", "aws")
    for variable in (
        "RIPPLE_TABLE", "RIPPLE_WORKFLOW_ARN", "RIPPLE_APPROVAL_FLOW_ARN",
        "RIPPLE_TOPIC_ARN", "RIPPLE_BUCKET",
    ):
        monkeypatch.setenv(variable, variable)
    events, blobs, alerts, sfn_calls = {}, {}, [], []

    class AWS:
        def get_item(self, **kw):
            return {"Item": events.get(kw["Key"]["id"]["S"])}

        def put_item(self, **kw):
            item = kw["Item"]
            events[item["id"]["S"]] = item

        def delete_item(self, **kw):
            events.pop(kw["Key"]["id"]["S"], None)

        def put_object(self, **kw):
            blobs[kw["Key"]] = kw["Body"]

        def publish(self, **kw):
            alerts.append(kw)

        def start_sync_execution(self, **kw):
            return {"status": "TIMED_OUT"}

        def start_execution(self, **kw):
            sfn_calls.append(("start_execution", json.loads(kw["input"])))
            return {"executionArn": f"arn:aws:states:ap-south-1:123:execution:flow:{len(sfn_calls)}"}

        def send_task_failure(self, **kw):
            sfn_calls.append(("send_task_failure", kw["taskToken"], kw["error"]))

        def send_task_success(self, **kw):
            sfn_calls.append(("send_task_success", kw["taskToken"]))

    monkeypatch.setattr(storage, "client", lambda service: AWS())

    def call(method, path, data=None):
        ctx = {"http": {"method": method, "path": path.split("?")[0], "sourceIp": "127.0.0.1"},
               "authorizer": {"jwt": {"claims": {"sub": "alice", "token_use": "access"}}}}
        event = {
            "version": "2.0", "requestContext": ctx,
            "headers": {"content-type": "application/json"},
            "rawQueryString": path.partition("?")[2], "isBase64Encoded": False,
            "body": json.dumps(data) if data is not None else "",
        }
        res = main.handler(event, None)
        return json.loads(res["body"])

    call("GET", "/api/event")
    d1 = call("POST", "/api/disrupt", {"type": "cold_wave", "amount": 5})
    main.handler({"task": "approval_gate", "taskToken": "tok-1", "planId": d1["approvalGate"],
                  "organiserKey": portal.digest("alice")}, None)

    # Replacing pending disruption closes the first Step Functions gate cleanly.
    d2 = call("POST", "/api/disrupt", {"type": "fog_delay", "amount": 115})
    assert ("send_task_failure", "tok-1", "SupersededOrDismissed") in sfn_calls

    main.handler({"task": "approval_gate", "taskToken": "tok-2", "planId": d2["approvalGate"],
                  "organiserKey": portal.digest("alice")}, None)
    call("DELETE", "/api/analysis?revision=3")
    assert ("send_task_failure", "tok-2", "SupersededOrDismissed") in sfn_calls

    # Approving publishes SNS MessageAttributes for targeted stakeholder filtering.
    call("POST", "/api/disrupt", {"type": "cold_wave", "amount": 5})
    call("POST", "/api/approve/min_churn", {})
    assert "affectedRoles" in alerts[-1]["MessageAttributes"]
