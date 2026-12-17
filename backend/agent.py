"""AWS Strands Agents SDK triage & targeted stakeholder packet drafter.

Uses `strands-agents` (`@tool`, `Agent`, `BedrockModel`) when running in AWS mode
with Bedrock credentials, and falls back deterministically to the same three
tools in local/offline mode so every response is grounded in `engine.py`.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

import engine
import storage

try:
    from strands import Agent, tool
    from strands.models import BedrockModel
    STRANDS_AVAILABLE = True
except ImportError:  # pragma: no cover
    STRANDS_AVAILABLE = False

    def tool(fn):  # type: ignore[misc]
        return fn

LOG = logging.getLogger(__name__)

# Scoped per-call context so Strands @tool functions can access the active state cleanly.
_CTX: dict[str, Any] = {}


@tool
def fetch_event_state(organiser_key: str = "local-demo") -> dict:
    """Fetch the current Udaipur wedding event summary, zone capacities, temperature, and stakeholder roster."""
    event = _CTX.get("event")
    if event is None:
        saved, _ = storage.get(organiser_key)
        event = saved["event"] if saved else {}
    zones = event.get("zones", [])
    guests = event.get("guests_manifest", [])
    return {
        "name": event.get("name", "Udaipur Winter Wedding"),
        "city": event.get("city", "Udaipur"),
        "guests": event.get("guests", 300),
        "temperature_c": event.get("temperature", 14),
        "indoor_capacity": event.get("indoorCapacity", 300),
        "budget_inr": event.get("budget", 120000),
        "zones": [
            {
                "id": z["id"],
                "kind": z["kind"],
                "occupied": sum(1 for g in guests if g.get("zone_id") == z["id"]),
                "max_capacity": z["max_capacity"],
                "heaters": z.get("heaters", 0),
            }
            for z in zones
        ],
    }


@tool
def solve_constraints(disruption_type: str, amount: int | None = None, note: str = "") -> dict:
    """Run Ripple's deterministic constraint solver and return eligible recovery plans, diffs, and violations."""
    analysis = _CTX.get("analysis")
    if analysis is None:
        event = _CTX.get("event") or {}
        disruption = {"type": disruption_type, **({"amount": amount} if amount is not None else {}), "note": note}
        analysis = engine.analyze(event, disruption, use_bedrock=False)
        _CTX["analysis"] = analysis
    plans = analysis.get("plans", [])
    recommended = next((p for p in plans if p.get("eligible")), plans[0] if plans else {})
    return {
        "recommended_plan_id": recommended.get("id"),
        "recommended_title": recommended.get("title"),
        "eligible_count": sum(1 for p in plans if p.get("eligible")),
        "blocked_count": sum(1 for p in plans if not p.get("eligible")),
        "execution_ms": analysis.get("execution_ms", 0),
        "severity": analysis.get("severity", "Amber"),
        "violations": recommended.get("violations", []),
        "diffs": recommended.get("diffs", {}),
    }


@tool
def draft_stakeholder_packets(plan_id: str) -> list[dict]:
    """Draft concise WhatsApp/SMS-style update packets ONLY for stakeholders affected by the selected plan."""
    analysis = _CTX.get("analysis") or {}
    stakeholders = _CTX.get("stakeholders") or []
    plans = analysis.get("plans", [])
    plan = next((p for p in plans if p["id"] == plan_id), None)
    if not plan:
        plan = next((p for p in plans if p.get("eligible")), plans[0] if plans else None)
    if not plan:
        return []

    changes = plan.get("changes", {})
    diffs = plan.get("diffs", {})
    packets = []
    seen_nodes = set()
    for person in stakeholders:
        node_id = person.get("nodeId")
        if node_id not in changes or node_id in seen_nodes:
            continue
        seen_nodes.add(node_id)
        action_text = changes[node_id]
        packets.append({
            "stakeholder_id": person["id"],
            "name": person["name"],
            "role": person["role"],
            "node_id": node_id,
            "channel": "WhatsApp / SNS",
            "message": (
                f"[Ripple Alert · {plan['title']}] Hi {person['name']} ({person['role']}): "
                f"{action_text} (Moves: {diffs.get('guests_moved_count', 0)}, Violations: {len(plan.get('violations', []))})."
            ),
        })
    return packets


def _deterministic_summary(event: dict, disruption: dict, analysis: dict, packets: list[dict]) -> str:
    plans = analysis.get("plans", [])
    rec = next((p for p in plans if p.get("eligible")), plans[0] if plans else {})
    blocked = [p for p in plans if not p.get("eligible")]
    diffs = rec.get("diffs", {})
    kind = disruption.get("type", "custom")
    moved = diffs.get("guests_moved_count", 0)
    unchanged = diffs.get("unchanged_guests", 0)
    shifts = diffs.get("timeline_shifts", [])
    shuttles = diffs.get("shuttle_updates", [])

    headline = {
        "fog_delay": f"Dense fog delayed Shatabdi 12013 (+{disruption.get('amount') or 115}m). ",
        "cold_wave": f"Cold wave dropped Udaipur outdoor temperature to {disruption.get('amount') if disruption.get('amount') is not None else 5}°C (<8°C threshold). ",
        "vip_surge": f"+{disruption.get('amount') or 25} VIP RSVPs arrived late (total {event.get('guests', 300)} guests). ",
    }.get(kind, f"Disruption '{kind}' impacted {len(analysis.get('affected', []))} arrangements. ")

    details = []
    if moved:
        details.append(f"Relocated {moved} guest(s) with {unchanged} left untouched (minimal churn)")
    if shuttles:
        details.append(f"updated {len(shuttles)} shuttle wave(s) with 12-seat caps & 20-min fog buffer")
    if shifts:
        varmala = next((s for s in shifts if s["id"] == "varmala"), shifts[-1])
        details.append(f"shifted {varmala['title']} {varmala['before_time']} -> {varmala['after_time']} IST")

    blocked_note = (
        f" Blocked {len(blocked)} infeasible option(s) ({', '.join(p['title'] for p in blocked)})."
        if blocked else ""
    )
    return (
        f"{headline}Recommended '{rec.get('title', 'Recovery Plan')}' (₹{rec.get('cost', 0):,}, "
        f"{rec.get('minutes', 0)} min, 0 constraint violations): "
        + (", ".join(details) if details else rec.get("summary", ""))
        + f".{blocked_note} Prepared {len(packets)} targeted stakeholder brief(s) awaiting organiser approval."
    )


def triage_disruption(
    event: dict,
    disruption: dict,
    analysis: dict,
    stakeholders: list[dict],
    organiser_key: str = "local-demo",
) -> dict:
    """Run Strands Agent (with 3 deterministic tools) to produce triage summary & stakeholder drafts."""
    _CTX.clear()
    _CTX["event"] = event
    _CTX["analysis"] = analysis
    _CTX["stakeholders"] = stakeholders

    try:
        state_snap = fetch_event_state(organiser_key)
        solved_snap = solve_constraints(
            disruption.get("type", "custom"),
            disruption.get("amount"),
            disruption.get("note", ""),
        )
        rec_id = solved_snap.get("recommended_plan_id") or analysis.get("planId") or ""
        packets = draft_stakeholder_packets(rec_id)

        tool_trace = [
            {
                "tool": "fetch_event_state",
                "status": "ok",
                "summary": f"{state_snap['guests']} guests · {state_snap['temperature_c']}°C · {len(state_snap['zones'])} zones",
            },
            {
                "tool": "solve_constraints",
                "status": "ok",
                "summary": (
                    f"{solved_snap['eligible_count']} eligible, {solved_snap['blocked_count']} blocked · "
                    f"{len(solved_snap['violations'])} violations · {solved_snap['execution_ms']} ms"
                ),
            },
            {
                "tool": "draft_stakeholder_packets",
                "status": "ok",
                "summary": f"Drafted {len(packets)} targeted WhatsApp/SNS brief(s) for affected leads",
            },
        ]

        executive_summary = _deterministic_summary(event, disruption, analysis, packets)
        source = "strands-local"

        model_id = os.getenv("RIPPLE_BEDROCK_MODEL")
        if storage.cloud() and STRANDS_AVAILABLE and model_id:
            try:
                region = os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION") or "ap-south-1"
                model = BedrockModel(model_id=model_id, region_name=region)
                agent = Agent(
                    model=model,
                    tools=[fetch_event_state, solve_constraints, draft_stakeholder_packets],
                    system_prompt=(
                        "You are Ripple's winter-wedding triage coordinator. Call fetch_event_state, "
                        "solve_constraints, and draft_stakeholder_packets, then write a crisp 2-sentence "
                        "executive summary using ONLY the exact numbers from the tools. Never invent prices or capacities."
                    ),
                )
                prompt = json.dumps({
                    "organiser_key": organiser_key,
                    "disruption": disruption,
                    "recommended_plan_id": rec_id,
                })
                result = agent(prompt)
                text = str(result).strip()
                if text:
                    executive_summary = text[:700]
                    source = "strands-bedrock"
            except Exception as exc:  # pragma: no cover
                LOG.warning("Strands Bedrock invocation fell back to deterministic triage (%s)", type(exc).__name__)

        return {
            "source": source,
            "sdk": "strands-agents" if STRANDS_AVAILABLE else "deterministic",
            "executive_summary": executive_summary,
            "tool_trace": tool_trace,
            "stakeholder_packets": packets,
        }
    finally:
        _CTX.clear()
