"""Domain tests. No calls to AWS or a forecast service."""
import json
from copy import deepcopy
from unittest.mock import Mock

import pytest

import engine
from events import Event, initial_state


@pytest.fixture
def event(monkeypatch):
    monkeypatch.delenv("RIPPLE_MODE", raising=False)
    return initial_state(engine.RESOURCES, demo=False)["event"]


def by_id(analysis, key):
    return next(plan for plan in analysis["plans"] if plan["id"] == key)


def failed_checks(plan):
    return {check["name"] for check in plan["checks"] if not check["passed"]}


def test_graph_traverses_new_branches_and_deduplicates_shared_descendants(event):
    event["nodes"].append(dict(id="cake", label="Cake", detail="", status="ok"))
    event["edges"].extend([["counters", "cake"], ["power", "cake"]])
    before = deepcopy(event)
    result = engine.analyze(event, {"type": "vendor", "nodeId": "catering"})
    assert event == before
    assert result["affected"] == ["catering", "counters", "power", "cake"]
    statuses = {n["id"]: n["status"] for n in result["event"]["nodes"]}
    assert statuses["catering"] == "critical"
    assert statuses["cake"] == "warning"
    assert statuses["decor"] == "ok"
    booked = engine.apply_plan(event, result, by_id(result, "limited"))
    assert booked["unavailable"] == []
    assert booked["nodes"][-1]["status"] == "resolved"
    assert event == before


@pytest.mark.parametrize("kind", ["rain", "fog", "guests", "vendor", "delay", "budget", "custom"])
def test_each_type_produces_validated_bounded_choices_and_a_bookable_event(event, kind):
    result = engine.analyze(event, {"type": kind})
    assert 3 <= len(result["plans"]) <= 4
    assert result["source"] == "local"
    assert any(p["eligible"] for p in result["plans"])
    for plan in result["plans"]:
        assert len(plan["checks"]) == 7
        assert set(plan["changes"]) == set(result["affected"])
        assert 0 <= plan["affected"] <= result["event"]["guests"]
        if plan["eligible"]:
            assert not failed_checks(plan)
            updated = engine.apply_plan(event, result, plan)
            Event.model_validate(updated)
            assert updated["budget"] == result["event"]["budget"] - plan["cost"]
            for node in updated["nodes"]:
                if node["id"] in plan["changes"]:
                    assert node["status"] == "resolved"
                    assert node["detail"] == plan["changes"][node["id"]]
        else:
            assert failed_checks(plan)
            with pytest.raises(ValueError):
                engine.apply_plan(event, result, plan)


def test_repair_keeps_blocked_proposal_for_explanation(event):
    result = engine.analyze(event, {"type": "rain"})
    assert len(result["affected"]) == len(event["nodes"])
    assert failed_checks(by_id(result, "hall")) == {"Capacity"}
    assert "350 seats" in by_id(result, "hall")["checks"][0]["detail"]
    annex = by_id(result, "annex")
    assert annex["revisionOf"] == "hall" and annex["eligible"]
    assert "150" in annex["changes"]["seating"]
    booked = engine.apply_plan(event, result, annex)
    assert booked["budget"] == 12000 and booked["capacity"] == 550
    assert "annex" in booked["nodes"][0]["label"]
    assert set(booked["requiredResources"]) == {"Annex", "Extra seating"}


def test_pvl_can_block_each_check_and_explains_human_intervention(event):
    event.update(guests=700, minutes=10, budget=10, accessible=False, resources=[], unavailable=["photo"])
    result = engine.analyze(event, {"type": "rain"})
    assert failed_checks(by_id(result, "tents")) == {
        "Capacity", "Budget", "Time", "Resources", "Vendor availability",
        "Accessibility", "Dependencies",
    }
    assert all(not plan["eligible"] for plan in result["plans"])
    assert "No plan passed" in result["message"]
    assert "step-free" in result["message"]


def test_cycles_do_not_hang_or_pass_validation(event):
    event["edges"].append(["access", "venue"])
    result = engine.analyze(event, {"type": "rain"})
    assert all("Dependencies" in failed_checks(plan) for plan in result["plans"])


def test_invalid_targets_and_unknown_disruptions_are_rejected(event):
    for disruption in [{"type": "custom", "nodeId": "missing"}, {"type": "unknown"}]:
        with pytest.raises(ValueError):
            engine.analyze(event, disruption)


def test_approval_rechecks_the_catalogue_and_event(event):
    result = engine.analyze(event, {"type": "rain"})
    plan = by_id(result, "tents")
    with pytest.raises(ValueError):
        engine.apply_plan({**event, "budget": 500}, result, plan)
    plan["cost"] = 1  # Even a corrupted stored analysis cannot change the price.
    with pytest.raises(ValueError):
        engine.apply_plan(event, result, plan)
    hall = by_id(result, "hall")
    hall["eligible"] = True
    for check in hall["checks"]:
        check["passed"] = True
    with pytest.raises(ValueError):
        engine.apply_plan(event, result, hall)


def test_disruption_projection_uses_explicit_amounts_and_rolls_dates(event):
    event.update(date="2026-12-31", time="23:30")
    delayed = engine.analyze(event, {"type": "delay", "amount": 60})["event"]
    assert (delayed["date"], delayed["time"]) == ("2027-01-01", "00:30")
    assert delayed["minutes"] == 240
    guests = engine.analyze(event, {"type": "guests", "amount": 30})
    assert guests["event"]["guests"] == 530
    assert "venue" not in guests["affected"]
    cut = engine.analyze(event, {"type": "budget", "amount": 15})["event"]
    assert cut["budget"] == 51000


def test_restore_checks_current_reservations_and_does_not_refund_spend(event):
    analysis = engine.analyze(event, {"type": "rain"})
    tents = engine.apply_plan(event, analysis, by_id(analysis, "tents"))
    assert engine.restore_event(tents, event)["budget"] == 5000
    assert all(c["passed"] for c in engine.validate_restore(tents, event))
    no_power = {**event, "resources": ["Tents"]}
    assert "Dependencies" in failed_checks({"checks": engine.validate_restore(no_power, tents)})


def converse_reply(*keys):
    rows = [{"id": key, "summary": f"Execution brief for {key}."} for key in keys]
    return {"output": {"message": {"content": [{"text": json.dumps(rows)}]}}}


def test_workflow_uses_bedrock_then_returns_conflicts_for_revision(event, monkeypatch):
    client = Mock()
    client.converse.side_effect = [
        converse_reply("split", "hall", "tents-parallel"), converse_reply("annex"),
    ]
    monkeypatch.setattr(engine, "_bedrock", lambda: client)
    monkeypatch.setenv("RIPPLE_MODE", "aws")
    monkeypatch.setenv("RIPPLE_BEDROCK_MODEL", "example-model")
    event["minutes"] = 110
    event["budget"] = 65000
    payload = {"event": event, "disruption": {"type": "rain", "note": "private note"}}
    draft = engine.handler({"task": "plan", "payload": payload}, None)
    result = engine.handler({"task": "validate", "payload": json.loads(json.dumps(draft))}, None)
    assert result["source"] == "bedrock"
    assert client.converse.call_count == 2
    feedback = client.converse.call_args.kwargs["messages"][0]["content"][0]["text"]
    assert json.loads(feedback)["failedChecks"] == {"hall": ["Capacity"]}
    for call in client.converse.call_args_list:
        assert "private note" not in str(call)
        assert event["name"] not in str(call)
    assert by_id(result, "annex")["summary"] == "Execution brief for annex."
    expedited = by_id(result, "tents-parallel")
    assert expedited["cost"] == 62500 and expedited["minutes"] == 80
    booked = engine.apply_plan(event, result, expedited)
    assert "Backup crew" in booked["requiredResources"]


@pytest.mark.parametrize("reply", [
    converse_reply("hall", "hall-parallel", "tents"),
    converse_reply("hall", "tents", "imaginary"),
    {"output": {"message": {"content": [{"text": "not JSON"}]}}},
    {"output": {"message": {"content": [{"text": '[{"eligible":true}]'}]}}},
])
def test_untrusted_model_answers_use_local_fallback(event, monkeypatch, reply):
    client = Mock()
    client.converse.return_value = reply
    monkeypatch.setattr(engine, "_bedrock", lambda: client)
    monkeypatch.setenv("RIPPLE_BEDROCK_MODEL", "example-model")
    result = engine.analyze(event, {"type": "rain"}, use_bedrock=True)
    assert result["source"] == "local"
    assert "Bedrock" in result["message"]
    assert failed_checks(by_id(result, "hall")) == {"Capacity"}


def test_max_length_builder_values_stay_editable_after_approval(event):
    for node in event["nodes"]:
        node.update(label="x" * 120, detail="y" * 500)
    event.update(minutes=10000, indoorCapacity=100000, capacity=100000)
    for kind in ("rain", "fog", "guests", "delay", "vendor", "budget", "custom"):
        result = engine.analyze(event, {"type": kind})
        for plan in result["plans"]:
            assert max(map(len, plan["changes"].values())) <= 500
            if plan["eligible"]:
                approved = engine.apply_plan(event, result, plan)
                assert Event.model_validate(approved).model_dump(mode="json") == approved


def test_room_capacity_cannot_be_counted_twice(event):
    analysis = engine.analyze(event, {"type": "guests", "amount": 250})
    expanded = engine.apply_plan(event, analysis, by_id(analysis, "wing"))
    assert expanded["capacity"] == 750
    second = engine.analyze(expanded, {"type": "guests", "amount": 20})
    assert "Capacity" in failed_checks(by_id(second, "wing"))
    checks = engine.validate_restore(expanded, event)
    assert "Capacity" in failed_checks({"checks": checks})


def test_guest_capacity_feedback_combines_unused_spaces(event):
    analysis = engine.analyze(event, {"type": "guests", "amount": 260})
    combined = by_id(analysis, "combined")
    assert combined["revisionOf"] == "reseat"
    assert [p["id"] for p in analysis["plans"] if p["eligible"]] == ["combined"]
    updated = engine.apply_plan(event, analysis, combined)
    assert updated["capacity"] == 850 and updated["guests"] == 760


def test_no_standby_team_blocks_vendor_replacement(event):
    event["resources"].remove("Backup crew")
    result = engine.analyze(event, {"type": "vendor", "nodeId": "transport"})
    for plan in result["plans"]:
        assert failed_checks(plan) == {"Resources", "Vendor availability"}


def test_short_setup_window_triggers_parallel_booking(event):
    event["minutes"] = 45
    result = engine.analyze(event, {"type": "rain"})
    revision = by_id(result, "split-parallel")
    assert revision["eligible"] and revision["revisionOf"] == "split"
    approved = engine.apply_plan(event, result, revision)
    assert "Backup crew" in approved["requiredResources"]
    assert "17:20" in revision["changes"]["catering"]
