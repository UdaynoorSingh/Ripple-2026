"""Request-local council. Models advise, only the solver can approve a seat or cost."""
import asyncio
import json
import logging
import os
from time import perf_counter

from botocore.config import Config

import engine
import ml_risk
import storage
from events import now

try:
    from strands import Agent, tool
    from strands.models import BedrockModel
    STRANDS_AVAILABLE = True
except ImportError:  # pragma: no cover
    STRANDS_AVAILABLE = False

LOG = logging.getLogger(__name__)


def consult(role, instructions, facts, lookup=None):
    """One Strands agent per role. Never share event state across requests."""
    model_id = os.getenv("RIPPLE_BEDROCK_MODEL")
    if not (storage.cloud() and STRANDS_AVAILABLE and model_id):
        return ""
    try:
        model = BedrockModel(
            model_id=model_id, region_name=os.getenv("AWS_REGION", "ap-south-1"),
            streaming=False, max_tokens=240, temperature=0,
            boto_client_config=Config(connect_timeout=1, read_timeout=4, retries={"total_max_attempts": 1}),
        )
        agent = Agent(name=role, model=model, callback_handler=None, retry_strategy=None,
                      tools=[tool(lookup)] if lookup else [],
                      system_prompt=f"You are Ripple's {role}. {instructions} Never claim approval or delivery.")
        return str(agent(json.dumps(facts, ensure_ascii=False))).strip().removeprefix(
            "```json").removeprefix("```").removesuffix("```").strip()
    except Exception as exc:
        LOG.warning("%s used local rules (%s)", role, type(exc).__name__)
        return ""


def _stakeholders(event, stakeholders, plan):
    diffs = plan["diffs"]
    count = event["guests"]
    hindi = {
        "catering": f"{count} मेहमानों के लिए भोजन तैयार करें और परोसने का समय जाँचें।",
        "seating": f"{diffs['guests_moved_count']} नई सीटों की पुष्टि करें और निकास मार्ग खुला रखें।",
        "transport": "12 सीटों वाली गाड़ियों और पिकअप के समय की पुष्टि करें। " + " · ".join(
            f"{s['id']} {s['after_time']}" for s in diffs["shuttle_updates"]),
        "venue": f"{count} मेहमानों के लिए हॉल और हीटर जाँचें।",
        "decor": "सजावट और लाइट की व्यवस्था नए कार्यक्रम के अनुसार जाँचें।",
        "photo": "नए कार्यक्रम के अनुसार फ़ोटोग्राफ़ी का समय और स्थान जाँचें।",
    }
    for shift in diffs["timeline_shifts"]:
        node = next(t["node_id"] for t in event["timeline_tasks"] if t["id"] == shift["id"])
        hindi[node] = hindi.get(node, "") + f" {shift['id']} का नया समय {shift['after_time']} बजे है।"
    packets = []
    for person in stakeholders:
        node = person["nodeId"]
        if node not in plan["changes"]:
            continue
        en = plan["changes"][node]
        hi = hindi.get(node, "कृपया अपनी संशोधित ज़िम्मेदारी की पुष्टि करें।")
        if "Activate backup" in en:
            hi = "बैकअप टीम को बुलाएँ। " + hi
        if "Annex-C" in en:
            hi += " Annex-C खोलें।"
        packets.append({"stakeholder_id": person["id"], "role": person["role"], "name": person["name"],
                        "node_id": node, "channel": "Stakeholder portal", "message": en, "en": en, "hi": hi})
    return packets


def _guests(event, solved):
    """Use the full assignment diff, never the twelve-person display sample."""
    before = {g["id"]: g for g in event["guests_manifest"]}
    waves = {s["id"]: s for s in solved["diffs"]["shuttle_updates"]}
    alerts = []
    for guest in solved["guests_manifest"]:
        gid, seat = guest["id"], guest["zone_id"] + " · " + guest["table_id"]
        old = before.get(gid, {})
        moved = any(old.get(k) != guest[k] for k in ("zone_id", "table_id"))
        wave = waves.get(guest["shuttle_wave"])
        if not (moved or wave):
            continue
        en = "Dadi Maa, " if gid == "G001" else "Welcome, "
        hi = "दादी माँ, " if gid == "G001" else "नमस्ते, "
        if moved:
            en += f"your new seat is {seat}. "
            hi += f"आपकी नई सीट {seat} है। "
            if guest["wheelchair"]:
                en += "Our team can escort you. "
                hi += "हमारी टीम आपको सीट तक पहुँचाने में मदद करेगी। "
        if wave:
            en += f"Pickup at {wave['after_time']} IST ({wave['id']})."
            hi += f"आपकी गाड़ी {wave['after_time']} बजे है ({wave['id']})।"
        alerts.append({"guest_id": gid, "name": guest["name"], "en": en.strip(), "hi": hi.strip()})
    return alerts


async def _dispatch(fn, call_id, inputs):
    """Validate and run a scoped tool through the Strands SDK without model credentials."""
    bound = tool(fn)
    call = {"name": bound.tool_name, "toolUseId": call_id, "input": inputs}
    async for event in bound.stream(call, {}):
        if event.get("type") == "tool_result":
            if event.exception:
                raise event.exception
            result = event["tool_result"]
            if result["status"] != "success":
                raise ValueError(f"{bound.tool_name} did not complete.")
            return json.loads(result["content"][0]["text"])
    raise RuntimeError("Strands returned no tool result.")


def triage_disruption(analysis, stakeholders, forecast, emit=None):
    with asyncio.Runner(loop_factory=asyncio.new_event_loop) as runner:
        return _council(analysis, stakeholders, forecast, emit, runner)


def _council(analysis, stakeholders, forecast, emit, runner):
    event, disruption = analysis["event"], analysis["disruption"]
    trace = []
    legacy = []
    runs = []

    def execute(fn, **inputs):
        started = perf_counter()
        if STRANDS_AVAILABLE:
            output = runner.run(_dispatch(fn, f"ripple-{len(runs) + 1}", inputs))
        else:
            output = fn(**inputs)
        runs.append({"tool": fn.__name__, "runtime": "Strands SDK" if STRANDS_AVAILABLE else "Python",
                     "duration_ms": round((perf_counter() - started) * 1000, 2)})
        return output

    def step(role, name, summary, advice=""):
        item = {"agent": role, "step": len(trace) + 1, "tool": name, "summary": summary,
                "timestamp": now(), "source": "bedrock" if advice else "local"}
        if advice:
            item["advice"] = advice[:300]
        if runs and runs[-1]["tool"] == name:
            item.update(runs[-1])
        trace.append(item)
        if emit:
            emit(item)

    cold = disruption["type"] == "cold_wave" or disruption.get("incident", {}).get("temperature_c") is not None
    def predict_risk() -> dict:
        """Estimate fog and zone exposure for this report's weather snapshot."""
        return ml_risk.predict(event, forecast, temperature_override=event["temperature"] if cold else None)

    risk = execute(predict_risk)
    analysis["ml_risk"] = risk
    flags = ", ".join(f"{f['target']} ({f['level']})" for f in risk["flags"]) or "No elevated model scores"
    summary = f"{risk['temperature_c']}°C · {risk['source']} · {flags}."
    def inspect_risk(target: str) -> dict:
        """Look up a single venue zone or arrival leg and its uncertainty interval."""
        return risk["zones"].get(target) or risk["arrival_legs"].get(target, {})

    advice = consult("Forecaster", "In one short sentence identify the highest flagged exposure or uncertainty. "
                     "Use only supplied estimates.", risk, inspect_risk)
    step("Forecaster", "predict_risk", summary, advice)
    legacy.append({"tool": "fetch_event_state", "status": "ok", "summary": summary})

    choices = []
    solutions = {}
    def solve_constraints(variant: str) -> dict:
        """Solve a named policy and retain its manifest privately for the communications step."""
        proposal, solved = engine.solve_variant(analysis, variant, risk["temperature_c"])
        solutions[variant] = solved
        return proposal

    for variant in engine.VARIANTS:
        plan = execute(solve_constraints, variant=variant)
        choices.append(plan)
        step("Optimizer", "solve_constraints",
             f"{plan['title']} · {plan['moved_guests']} moves · {plan['delay_minutes']} min delay · "
             f"₹{plan['cost']:,} · {len(plan['violations'])} violations.")
    metrics = [{k: p[k] for k in ("id", "eligible", "cost", "comfort_score", "moved_guests", "delay_minutes")}
               for p in choices]
    def inspect_constraints(variant: str) -> dict:
        """Read the seven verified constraints and zone totals for min_churn or zero_cold_risk."""
        for choice in choices:
            if choice["id"] == variant:
                return {"checks": choice["checks"], "zones": choice["diffs"]["zone_counts"]}
        return {}

    advice = consult("Optimizer", "Explain the cost and exposure trade-off between eligible options in one "
                     "sentence. Only quote supplied metrics.", {"flags": risk["flags"], "plans": metrics},
                     inspect_constraints)
    summary = f"{sum(p['eligible'] for p in choices)} of 2 strategies passed all seven checks."
    step("Optimizer", "compare_plans", summary, advice)
    legacy.append({"tool": "solve_constraints", "status": "ok", "summary": summary})

    def draft_stakeholder_packets() -> dict:
        """Draft alerts from actual assignments and expose only audience sizes to the model."""
        for choice in choices:
            solved = solutions[choice["id"]]
            choice["stakeholder_packets"] = _stakeholders(event, stakeholders, choice) if choice["eligible"] else []
            choice["guest_packets"] = _guests(event, solved) if choice["eligible"] else []
        return {p["id"]: {"leads": len(p["stakeholder_packets"]), "guests": len(p["guest_packets"])}
                for p in choices}

    counts = execute(draft_stakeholder_packets)
    def inspect_audience(variant: str) -> dict:
        """Return only affected team roles, without guest names or destinations."""
        for choice in choices:
            if choice["id"] == variant:
                return {"roles": [p["role"] for p in choice["stakeholder_packets"]]}
        return {}

    advice = consult("Comms", "Draft a one-line English and Hindi reminder for affected teams to check their "
                     "updated assignment before service. No names, numbers or delivery claims.", counts,
                     inspect_audience)
    if advice and not (any("\u0900" <= c <= "\u097f" for c in advice) and any(c.isascii() and c.isalpha() for c in advice)):
        advice = ""
    summary = " · ".join(f"{engine.VARIANTS[k]} — {v['leads']} leads, {v['guests']} guests" for k, v in counts.items())
    step("Comms", "draft_stakeholder_packets", summary, advice)
    legacy.append({"tool": "draft_stakeholder_packets", "status": "ok", "summary": summary})
    recommended = next((p for p in choices if p["eligible"]), choices[0])
    analysis["plans"] = choices + analysis["plans"]
    analysis["planId"] = recommended["id"]
    if recommended["eligible"] and "No plan passed" in analysis.get("message", ""):
        analysis["message"] = "The original catalogue options failed checks. Review the council choices above."
    analysis["severity"] = recommended["severity"]
    analysis["execution_ms"] = round(analysis["execution_ms"] + sum(p["execution_ms"] for p in choices), 2)
    analysis["council_trace"] = trace
    analysis["agent"] = {
        "sdk": "strands-agents" if STRANDS_AVAILABLE else "deterministic",
        "tool_calls": len(runs) if STRANDS_AVAILABLE else 0,
        "source": "strands-bedrock" if any(t["source"] == "bedrock" for t in trace) else "strands-local",
        "executive_summary": f"{flags}. {legacy[1]['summary']}",
        "tool_trace": legacy, "stakeholder_packets": recommended["stakeholder_packets"],
        "guest_packets": recommended["guest_packets"],
    }
    return analysis
