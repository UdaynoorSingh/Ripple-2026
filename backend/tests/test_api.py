"""API integration checks use isolated local SQLite databases, never live AWS."""

import json
from copy import deepcopy
from io import BytesIO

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
    monkeypatch.delenv("RIPPLE_MODE", raising=False)
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)
    with TestClient(main.app) as client:
        yield client


def state(api):
    result = api.get("/api/state")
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
    assert pending["analysis"] == simulation
    assert approve(api, "hall").status_code == 422
    assert approve(api, "unknown").status_code == 404
    fake = {"revision": pending["revision"], "planId": "hall", "eligible": True}
    assert api.post("/api/approve", json=fake).status_code == 422
    assert state(api) == pending
    assert approve(api).status_code == 200
    updated = state(api)
    assert updated["version"] == 2
    assert updated["event"]["budget"] == 35_000
    assert updated["versions"][0]["event"] == before["event"]
    assert updated["versions"][1]["plan"]["title"] == "Split venues"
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
    assert reverted["event"]["budget"] == 5_000
    assert reverted["event"]["nodes"] == reverted["versions"][0]["event"]["nodes"]


def test_scoped_links_remain_current_and_auditable(api):
    url = link(api)
    first = api.get(url)
    assert first.headers["cache-control"] == "private, no-store"
    original = first.json()
    assert original["role"] == "Catering"
    assert set(original) == {
        "name", "role", "eventName", "date", "time", "expiresAt", "current", "previous",
        "history", "venue", "version", "status",
    }
    assert "_links" not in state(api)
    internal, _ = storage.get(portal.digest("local-demo"))
    assert url.split("/")[-1] not in json.dumps(internal)
    report(api)
    approve(api)
    current = api.get(url).json()
    assert current["previous"] == original["current"]
    assert "Hall B" in current["current"]
    assert current["status"] == "pending"
    answer = {"status": "accepted", "version": 1, "note": "Ready"}
    assert api.post(url, json=answer).status_code == 409
    answer["version"] = 2
    accepted = api.post(url, json=answer).json()
    assert accepted["status"] == "accepted"
    assert api.post(url, json=answer).json() == accepted
    answer.update(status="assistance", note="Need an extra table")
    assert api.post(url, json=answer).json()["status"] == "assistance"
    assert state(api)["analysis"] is None
    answer.update(status="issue", note="Kitchen not ready")
    issue = api.post(url, json=answer).json()
    assert issue["history"][-1]["note"] == answer["note"]
    assert state(api)["analysis"]["disruption"]["nodeId"] == "catering"
    assert set(state(api)["analysis"]["affected"]) == {"catering", "counters", "power"}
    assert answer["note"] not in api.get(link(api, "transport")).text
    new_url = link(api)
    assert api.get(url).status_code == 404
    assert api.get(new_url).json() == issue
    api.delete("/api/links/catering")
    assert api.get(new_url).status_code == 404
    assert api.post(new_url, json=answer).status_code == 404


def test_expiry_and_event_boundaries(api):
    url = link(api)
    event = state(api)["event"]
    event["date"] = "2020-01-02"
    assert edit(api, event).status_code == 200
    assert api.get(url).status_code == 404
    assert api.post("/api/links/catering").status_code == 410
    event["date"] = "2045-09-01"
    assert edit(api, event).status_code == 200
    assert api.get(url).status_code == 404


def test_weather_scheduled_alert_and_failure(api, monkeypatch):
    original = state(api)
    sent = []
    monkeypatch.setattr(services, "notify", lambda *args: sent.append(args))
    live = {**original["weather"], "source": "live"}
    monkeypatch.setattr(weather, "fetch_weather", lambda event: live)
    assert main.handler({"task": "weather"}, None)["updated"] == 1
    assert api.post("/api/weather").json() == live
    assert len(sent) == 1

    def broken(event):
        raise weather.WeatherError("Service unavailable.")

    monkeypatch.setattr(weather, "fetch_weather", broken)
    assert api.post("/api/weather").status_code == 503
    assert state(api)["weather"] == live
    event = state(api)["event"]
    event["city"] = "Mumbai"
    assert edit(api, event).json()["weather"] is None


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
    assert document["size"] == len(pdf)
    download = api.get(f"/api/documents/{document['id']}")
    assert download.content == pdf
    assert "attachment" in download.headers["content-disposition"]
    assert api.get("/api/documents/unknown").status_code == 404
    assert "Floor plan" not in api.get(link(api)).text


def test_storage_compare_and_swap(api):
    key = portal.digest("local-demo")
    original = state(api)
    snapshot, rev = storage.get(key)
    assert original["revision"] == rev
    storage.save(key, snapshot, rev)
    with pytest.raises(storage.Conflict):
        storage.save(key, snapshot, rev)
    with pytest.raises(storage.Conflict):
        storage.save(key, snapshot, 0)


def test_cloud_never_trusts_identity_headers(api, monkeypatch):
    monkeypatch.setenv("RIPPLE_MODE", "aws")
    fake = {"x-user-id": "admin", "Authorization": "Bearer invalid"}
    assert api.get("/api/state", headers=fake).status_code == 401
    assert api.get("/api/portal/invalid").status_code == 404
    assert api.post("/api/weather", headers=fake).status_code == 401


def test_workflow_receives_only_event_and_disruption(api, monkeypatch):
    link(api)
    before = state(api)
    calls = []

    class Workflow:
        def start_sync_execution(self, **kw):
            calls.append(json.loads(kw["input"]))
            return {"status": "SUCCEEDED", "output": '{"source":"bedrock"}'}

    monkeypatch.setenv("RIPPLE_MODE", "aws")
    monkeypatch.setenv("RIPPLE_WORKFLOW_ARN", "test-arn")
    monkeypatch.setattr(storage, "client", lambda service: Workflow())
    assert services.plan(before["event"], {"type": "rain"})["source"] == "bedrock"
    assert calls == [{"event": before["event"], "disruption": {"type": "rain"}}]


def test_gateway_lambda_end_to_end_with_stubbed_cloud_services(api, monkeypatch):
    """Verify the API Gateway HTTP v2 envelope through Mangum, including binary files."""
    from base64 import b64decode, b64encode

    monkeypatch.setenv("RIPPLE_MODE", "aws")
    for variable in ("RIPPLE_TABLE", "RIPPLE_WORKFLOW_ARN", "RIPPLE_TOPIC_ARN", "RIPPLE_BUCKET"):
        monkeypatch.setenv(variable, variable)
    blobs, events, alerts = {}, {}, []

    class AWS:
        def get_item(self, **kw):
            return {"Item": events.get(kw["Key"]["id"]["S"])}

        def put_item(self, **kw):
            item = kw["Item"]
            key = item["id"]["S"]
            if key in events:
                assert kw["ExpressionAttributeValues"][":rev"] == events[key]["revision"]
            else:
                assert kw["ConditionExpression"] == "attribute_not_exists(#id)"
            events[key] = item

        def put_object(self, **kw):
            blobs[kw["Key"]] = kw["Body"]

        def get_object(self, **kw):
            return {"Body": BytesIO(blobs[kw["Key"]])}

        def publish(self, **kw):
            alerts.append(kw)

        def start_sync_execution(self, **kw):
            return {"status": "TIMED_OUT"}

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
        if result["isBase64Encoded"]:
            return b64decode(result["body"])
        return json.loads(result["body"])

    assert call("GET", "/api/state", None) == 401
    state_a = call("GET", "/api/state")
    assert state_a["revision"] == 1 and state_a["weather"] is None
    assert set(events) == {portal.digest("alice")}
    analysis = call("POST", "/api/analyze", data={
        "revision": 1, "simulate": False, "disruption": {"type": "rain"},
    })
    assert analysis["source"] == "local"
    assert "workflow unavailable" in analysis["message"]
    changed = call("POST", "/api/approve", data={"revision": 2, "planId": "split"})
    assert changed["version"] == 2 and len(alerts) == 1
    assert call("GET", "/api/state", "bob")["version"] == 1
    token = call("POST", "/api/links/catering")["token"]
    assert call("GET", "/api/portal/" + token, None)["version"] == 2
    file = b"%PDF-1.4\nSample data"
    uploaded = call("POST", "/api/documents?name=Kitchen.pdf", data=file)
    path = "/api/documents/" + uploaded["documents"][0]["id"]
    assert set(blobs) == {portal.digest("alice") + path.removeprefix("/api")}
    assert call("GET", path) == file
    assert call("GET", path, "bob") == 404


def test_new_stakeholder_on_existing_arrangement_hides_earlier_instructions(api):
    assert report(api).status_code == 200
    assert approve(api).status_code == 200
    initial = state(api)
    body = {"revision": initial["revision"], "nodeId": "catering", "name": "  Isha Bose  "}
    assert api.post("/api/stakeholders", json={**body, "nodeId": "missing"}).status_code == 422
    assert api.post("/api/stakeholders", json={**body, "name": "  "}).status_code == 422
    added = api.post("/api/stakeholders", json=body).json()
    assert added["stakeholders"][1:] == initial["stakeholders"]
    assert added["version"] == initial["version"]
    assert api.post("/api/stakeholders", json=body).status_code == 409
    person = added["stakeholders"][0]
    assert person["name"] == "Isha Bose" and person["role"] == "Catering"
    assert person["id"] != "catering" and person["status"] == "pending"
    assert not any(k.startswith("_") for k in added)
    url = link(api, person["id"])
    assignment = api.get(url).json()
    assert assignment["previous"] == "" and assignment["history"] == []
    event = added["event"]
    next(node for node in event["nodes"] if node["id"] == "catering")["detail"] = "Use stage right"
    assert edit(api, event).status_code == 200
    assert api.get(url).json()["previous"] == assignment["current"]


@pytest.mark.parametrize("restore", [True, False])
def test_disappearing_custom_node_revokes_link_and_archives_history(api, restore):
    original = state(api)
    event = deepcopy(original["event"])
    event["nodes"].append({"id": "sound", "label": "Sound", "status": "ok", "detail": "Test microphones"})
    current = edit(api, event).json()
    added = api.post("/api/stakeholders", json={
        "revision": current["revision"], "name": "Ria", "nodeId": "sound",
    }).json()
    person_id = added["stakeholders"][0]["id"]
    url = link(api, person_id)
    assert api.get(url).json()["previous"] == ""
    assert api.post(url, json={"version": 2, "status": "accepted", "note": "Ready"}).status_code == 200
    if restore:
        result = api.post("/api/restore", json={
            "version": 1, "confirm": True, "revision": state(api)["revision"],
        }).json()["state"]
    else:
        result = edit(api, original["event"]).json()
    assert result["stakeholders"] == original["stakeholders"]
    assert "_archive" not in result and "_joined" not in result
    assert api.get(url).status_code == 404
    internal, _ = storage.get(portal.digest("local-demo"))
    assert internal["_archive"][0]["history"][0]["note"] == "Ready"
    assert person_id not in internal["_links"]
    assert edit(api, event).status_code == 200
    assert api.get(url).status_code == 404


def test_source_archive_is_advertised_only_when_local(api, tmp_path, monkeypatch):
    monkeypatch.setattr(main, "static", tmp_path)
    assert not state(api)["sourceAvailable"]
    (tmp_path / "Ripple.zip").write_bytes(b"test")
    assert state(api)["sourceAvailable"]
    monkeypatch.setenv("RIPPLE_MODE", "aws")
    assert not main.present({"stakeholders": []}, 1)["sourceAvailable"]
