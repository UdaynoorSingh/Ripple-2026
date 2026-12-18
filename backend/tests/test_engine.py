"""Domain & deterministic constraint-solver tests (<200ms, no live AWS calls)."""

import json
from copy import deepcopy
from unittest.mock import Mock

import pytest

import engine
from events import Event, initial_state


@pytest.fixture
def event(monkeypatch):
    monkeypatch.delenv("APP_MODE", raising=False)
    monkeypatch.delenv("RIPPLE_MODE", raising=False)
    return initial_state(engine.RESOURCES, demo=False)["event"]


def by_id(analysis, key):
    return next(plan for plan in analysis["plans"] if plan["id"] == key)


def failed_checks(plan):
    return {check["name"] for check in plan["checks"] if not check["passed"]}


def test_seed_dataset_has_300_guests_and_valid_schema(event):
    Event.model_validate(event)
    assert event["guests"] == 300
    assert len(event["guests_manifest"]) == 300
    assert len(event["zones"]) == 4
    assert len(event["exclude_pairs"]) == 6
    assert all(s["max_seats"] <= 12 for s in event["shuttles"])
    assert len(event["timeline_tasks"]) == 6


def test_cold_wave_moves_elderly_wheelchair_indoors_with_minimal_churn_and_zero_violations(event):
    result = engine.analyze(event, {"type": "cold_wave", "amount": 5})
    assert result["execution_ms"] < 200
    plan = by_id(result, "indoor_relocate")
    assert plan["eligible"] is True
    assert plan["violations"] == []
    assert plan["diffs"]["guests_moved_count"] == 120
    assert plan["diffs"]["unchanged_guests"] == 180
    assert plan["diffs"]["zone_counts"]["Hall-A"]["after"] <= 160
    assert plan["diffs"]["zone_counts"]["Hall-B"]["after"] <= 140
    assert plan["diffs"]["zone_counts"]["Lawn-A"]["after"] == 0
    assert plan["diffs"]["zone_counts"]["Lawn-B"]["after"] == 0

    booked = engine.apply_plan(event, result, plan)
    Event.model_validate(booked)
    # Verify G001 (Dadi Maa, wheelchair + elderly) moved to INDOOR_HEATED near-exit table.
    dadi = next(g for g in booked["guests_manifest"] if g["id"] == "G001")
    assert dadi["zone_id"] in ("Hall-A", "Hall-B")
    # Verify no rival pair shares a table.
    pos = {g["id"]: (g["zone_id"], g["table_id"]) for g in booked["guests_manifest"]}
    for a, b in booked["exclude_pairs"]:
        assert pos[a] != pos[b]


def test_fog_delay_applies_20m_buffer_12_seat_shuttles_and_timeline_propagation(event):
    result = engine.analyze(event, {"type": "fog_delay", "amount": 115})
    assert result["execution_ms"] < 200
    plan = by_id(result, "stagger_shuttles")
    assert plan["eligible"] is True
    assert plan["violations"] == []
    shuttles = plan["diffs"]["shuttle_updates"]
    assert len(shuttles) == 2
    assert all(s["fog_buffer_min"] == 20 and s["max_seats"] == 12 for s in shuttles)
    shifts = {t["id"]: t for t in plan["diffs"]["timeline_shifts"]}
    assert shifts["arrival"]["after_time"] > shifts["arrival"]["before_time"]
    assert shifts["varmala"]["after_time"] > shifts["varmala"]["before_time"]

    booked = engine.apply_plan(event, result, plan)
    Event.model_validate(booked)
    assert all(n["status"] == "resolved" for n in booked["nodes"] if n["id"] in result["affected"])


def test_vip_surge_blocks_indoor_squeeze_and_unlocks_heated_annex(event):
    result = engine.analyze(event, {"type": "vip_surge", "amount": 25})
    assert result["execution_ms"] < 200
    blocked = by_id(result, "indoor_only_vip")
    assert blocked["eligible"] is False
    assert "Capacity" in failed_checks(blocked)
    with pytest.raises(ValueError):
        engine.apply_plan(event, result, blocked)

    annex = by_id(result, "annex_vip")
    assert annex["eligible"] is True
    assert annex["violations"] == []
    assert annex["diffs"]["guests_moved_count"] == 25
    assert annex["diffs"]["unchanged_guests"] == 300

    booked = engine.apply_plan(event, result, annex)
    assert booked["guests"] == 325
    assert len(booked["guests_manifest"]) == 325
    assert booked["indoorCapacity"] == 360
    assert "Annex" in booked["requiredResources"]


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


@pytest.mark.parametrize(
    "kind",
    ["fog_delay", "cold_wave", "vip_surge", "rain", "fog", "guests", "vendor", "delay", "budget", "custom"],
)
def test_each_type_produces_validated_bounded_choices_and_a_bookable_event(event, kind):
    result = engine.analyze(event, {"type": kind})
    assert 3 <= len(result["plans"]) <= 4
    assert result["source"] == "local"
    assert result["execution_ms"] < 200
    assert any(p["eligible"] for p in result["plans"])
    for plan in result["plans"]:
        assert len(plan["checks"]) == 7
        assert set(plan["changes"]) == set(result["affected"])
        if plan["eligible"]:
            assert not failed_checks(plan)
            assert plan["violations"] == []
            updated = engine.apply_plan(event, result, plan)
            Event.model_validate(updated)
            assert updated["budget"] == result["event"]["budget"] - plan["cost"]
        else:
            assert failed_checks(plan) or plan["violations"]
            with pytest.raises(ValueError):
                engine.apply_plan(event, result, plan)


def test_pvl_can_block_each_check_and_explains_human_intervention(event):
    event.update(guests=700, minutes=10, budget=10, accessible=False, resources=[], unavailable=["photo"])
    result = engine.analyze(event, {"type": "rain"})
    assert failed_checks(by_id(result, "tents")) == {
        "Capacity", "Budget", "Time", "Resources", "Vendor availability",
        "Accessibility", "Dependencies",
    }
    assert all(not plan["eligible"] for plan in result["plans"])
    assert "No plan passed" in result["message"]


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
    plan["cost"] = 1
    with pytest.raises(ValueError):
        engine.apply_plan(event, result, plan)
    hall = by_id(result, "hall")
    hall["eligible"] = True
    for check in hall["checks"]:
        check["passed"] = True
    with pytest.raises(ValueError):
        engine.apply_plan(event, result, hall)


def test_restore_checks_current_reservations_and_does_not_refund_spend(event):
    analysis = engine.analyze(event, {"type": "rain"})
    tents = engine.apply_plan(event, analysis, by_id(analysis, "tents"))
    assert engine.restore_event(tents, event)["budget"] == 65_000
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
    monkeypatch.setenv("APP_MODE", "aws")
    monkeypatch.setenv("RIPPLE_BEDROCK_MODEL", "example-model")
    event["minutes"] = 110
    event["budget"] = 70000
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


def test_heater_power_load_constraint_blocks_insufficient_supply(event):
    event["power_kw"] = 25
    result = engine.analyze(event, {"type": "cold_wave", "amount": 5})
    plan = by_id(result, "indoor_relocate")
    assert plan["eligible"] is False
    assert "Dependencies" in failed_checks(plan)
    assert any("Heater power load" in v for v in plan["violations"])
    assert plan["diffs"]["heater_kw"] == 36
    assert plan["diffs"]["available_kw"] == 25
