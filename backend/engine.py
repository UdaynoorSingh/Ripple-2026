"""Ripple's side-effect-free planning pipeline, also callable as two Lambda stages.

The catalogue is the demo venue's inventory and rate card. Bedrock can assemble a
package and describe the trade-offs, but it cannot set prices, capacity, assigned
tasks, or validation results. Approval reconstructs the proposal from scratch.
"""

import json
import logging
import os
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from functools import lru_cache

import boto3
import networkx as nx
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError


RESOURCES = ["Tents", "Annex", "Generator", "Shuttles", "Extra seating", "Backup crew"]
LOG = logging.getLogger(__name__)


def _graph(event):
    graph = nx.DiGraph()
    graph.add_nodes_from(node["id"] for node in event["nodes"])
    graph.add_edges_from(event["edges"])
    if len(graph) != len(event["nodes"]):
        raise ValueError("Check the arrangement IDs and dependency endpoints.")
    return graph


def _impact(event, disruption):
    """Project a change onto a copy. Traverse each root, including custom edges."""
    draft = deepcopy(event)
    graph = _graph(draft)
    kind = disruption["type"]
    amount = disruption.get("amount")
    roots = {"venue"}
    if kind == "guests":
        draft["guests"] += amount or 100
        if draft["guests"] <= draft["capacity"]:
            roots = {"seating", "catering", "transport"}
    elif kind == "fog":
        roots = {"transport"}
    elif kind in ("vendor", "custom"):
        target = disruption.get("nodeId") or ("catering" if kind == "vendor" else "venue")
        roots = {target}
        if kind == "vendor" and target not in draft["unavailable"]:
            draft["unavailable"].append(target)
    elif kind == "delay":
        start = datetime.fromisoformat(f"{draft['date']}T{draft['time']}")
        start += timedelta(minutes=amount or 120)
        draft["date"] = start.date().isoformat()
        draft["time"] = start.strftime("%H:%M")
        draft["minutes"] = min(10_000, draft["minutes"] + (amount or 120))
    elif kind == "budget":
        draft["budget"] = draft["budget"] * (100 - (amount or 20)) // 100
    elif kind != "rain":
        raise ValueError("Unknown disruption type.")
    if not roots.issubset(graph):
        raise ValueError("The affected arrangement is missing.")
    affected = roots.union(*(nx.descendants(graph, root) for root in roots))
    critical = roots.copy()
    if kind == "rain" and draft["guests"] > draft["indoorCapacity"]:
        critical.add("seating")
    for node in draft["nodes"]:
        if node["id"] in affected:
            node["status"] = "critical" if node["id"] in critical else "warning"
    return draft, [key for key in graph if key in affected]


@dataclass(frozen=True)
class Offer:
    id: str
    title: str
    action: str
    cost: int
    minutes: int
    affected: int
    risk: str
    capacity: int
    equipment: tuple[str, ...] = ()
    location: str = ""
    revision_of: str = ""


def _offers(event, disruption):
    guests, capacity = event["guests"], event["capacity"]
    indoor = event["indoorCapacity"]
    kind = disruption["type"]
    half = (guests + 1) // 2
    if kind == "rain":
        return [
            Offer("hall", "Indoor relocation", "Move everyone to Banquet Hall B and reuse the indoor stage.",
                  35000, 90, max(guests - indoor, 0), "Medium", indoor, (), "Banquet Hall B"),
            Offer("tents", "Waterproof tents", "Cover the lawn and walkways with weatherproof tents. Keep the original seating.",
                  55000, 120, 0, "Low", capacity, ("Tents", "Generator"), "Covered lawn"),
            Offer("split", "Split venues", "Divide guests between Hall B and the garden pavilion. Run an accessible shuttle.",
                  25000, 60, min(250, max(half, guests - indoor)), "High", min(100_000, indoor + 250),
                  ("Annex", "Shuttles"), "Hall B and garden pavilion"),
        ]
    if kind == "fog":
        return [
            Offer("stagger", "Stagger pickups", "Hold vehicles until visibility is safe. Text each group its revised pickup slot.",
                  8500, 40, half, "Medium", capacity),
            Offer("transfer", "Hotel transfers", "Stage smaller shuttle groups at the hotel and confirm visibility before departure.",
                  19000, 55, guests // 4, "Low", capacity, ("Shuttles",)),
            Offer("wait", "Sheltered pickup", "Keep guests in the hotel lobby until drivers clear the route. Suspend outdoor pickup.",
                  4000, 30, guests, "High", capacity),
        ]
    if kind == "guests":
        extra = disruption.get("amount") or 100
        # A booked room contributes to current capacity already.
        booked = event.get("requiredResources", [])
        annex = 0 if "Annex" in booked else 200
        marquee = 0 if "Tents" in booked else 100
        return [
            Offer("reseat", "Use spare seats", "Assign unused seats and extend meal counts without changing the floor plan.",
                  150 * extra, 25, extra, "Medium", capacity),
            Offer("wing", "Open the annex", "Seat overflow guests in the 200-seat annex and add a second service station.",
                  12500 + 180 * extra, 65, extra, "Low", min(100_000, capacity + annex), ("Annex", "Extra seating")),
            Offer("extend", "Extend covered seating", "Add up to 100 seats under a marquee and extend the buffet line.",
                  18000 + 110 * extra, 50, extra + guests // 10, "Medium", min(100_000, capacity + marquee),
                  ("Tents", "Extra seating", "Generator")),
        ]
    if kind == "delay":
        return [
            Offer("shift", "Shift the schedule", "Move every cue to the revised start and extend the staff shift.",
                  75 * (disruption.get("amount") or 120), 30, guests, "Low", capacity),
            Offer("welcome", "Host a reception", "Provide a staffed welcome lounge and refreshments until the new start.",
                  50 * guests, 55, guests // 5, "Low", capacity, ("Backup crew",)),
            Offer("shorten", "Shorten the programme", "Drop optional segments, keep all meal services and reconfirm pickup times.",
                  3000, 20, half, "Medium", capacity),
        ]
    if kind == "budget":
        return [
            Offer("reuse", "Reuse booked supplies", "Freeze new purchases, reuse decorations and keep existing food and access commitments.",
                  0, 45, guests // 10, "Low", capacity),
            Offer("combine", "Consolidate services", "Merge optional stations and move attendants to the remaining counters.",
                  1500, 25, half, "Medium", capacity),
            Offer("simplify", "Simplify the programme", "Cancel optional extras and reissue the core run sheet.",
                  500, 15, guests, "High", capacity),
        ]
    if kind == "vendor":
        return [
            Offer("standby", "Activate standby team", "Hand over the full brief and supplies to the standby team.",
                  22000, 60, guests // 10, "Low", capacity, ("Backup crew",)),
            Offer("limited", "Prioritise essentials", "Give the reserve crew the essential duties and pause optional services.",
                  9500, 35, half, "Medium", capacity, ("Backup crew",)),
            Offer("relay", "Divide the shift", "Start with replacement staff and rotate in the reserve crew for the second shift.",
                  14500, 25, guests // 3, "High", capacity, ("Backup crew",)),
        ]
    return [
        Offer("parallel", "Set up a parallel station", "Have the backup crew prepare a parallel station and check it before handover.",
              14000, 50, guests // 5, "Low", capacity, ("Backup crew",)),
        Offer("reroute", "Reroute operations", "Redirect the affected work to the staffed service point and update signs.",
              6000, 30, half, "Medium", capacity),
        Offer("manual", "Use manual coordination", "Run a manual checklist and have each team confirm its handover by phone.",
              2000, 20, guests, "High", capacity),
    ]


def _resources(event, offer):
    existing = set(event.get("requiredResources", []))
    if offer.location:
        # A move releases the room and its equipment, but staffing and transport
        # commitments from prior approvals continue.
        existing -= {"Annex", "Extra seating", "Tents", "Generator"}
    return existing.union(offer.equipment)


def _missing_vendors(event, disruption):
    missing = set(event["unavailable"])
    if disruption["type"] == "vendor":
        # All vendor options explicitly book the replacement crew.
        missing.discard(disruption.get("nodeId") or "catering")
    return missing


def _checks(event, disruption, offer):
    """The only source of approval eligibility, independent of model output."""
    def check(name, passed, detail):
        return {"name": name, "passed": passed, "detail": detail}

    required = _resources(event, offer)
    missing = required.difference(event["resources"])
    equipment = sorted(missing - {"Generator"})
    vendors = sorted(_missing_vendors(event, disruption))
    if disruption["type"] == "vendor" and "Backup crew" in missing:
        vendors.append("replacement crew")
    dependencies = []
    if "Generator" in missing:
        dependencies.append("Temporary lighting needs a generator")
    if not nx.is_directed_acyclic_graph(_graph(event)):
        dependencies.append("Break the circular arrangement dependency")
    return [
        check("Capacity", event["guests"] <= offer.capacity,
              f"{event['guests']:,} guests for {offer.capacity:,} seats"),
        check("Budget", offer.cost <= event["budget"],
              f"₹{offer.cost:,} needed · ₹{event['budget']:,} available"),
        check("Time", offer.minutes <= event["minutes"],
              f"{offer.minutes} min needed · {event['minutes']} min available"),
        check("Resources", not equipment,
              "Missing " + ", ".join(equipment) if equipment else
              ", ".join(sorted(required - {"Generator"})) or "No extra equipment required"),
        check("Vendor availability", not vendors,
              "Unavailable team(s) – " + ", ".join(vendors) if vendors else
              "Replacement assigned" if disruption["type"] == "vendor"
              else "No outstanding cancellations"),
        check("Accessibility", event["accessible"],
              "Step-free route available" if event["accessible"] else "Confirm a step-free route"),
        check("Dependencies", not dependencies,
              ". ".join(dependencies) or "Prerequisites satisfied"),
    ]


def _changes(event, disruption, affected, offer):
    guests = event["guests"]
    start = event["time"]
    begins = datetime.fromisoformat(f"{event['date']}T{start}")
    setup_time = begins - timedelta(minutes=offer.minutes)
    setup = setup_time.strftime("%H:%M" if setup_time.date() == begins.date() else "%d %b %H:%M")
    if offer.location:
        location = offer.location
        split = offer.id.startswith("split")
        added = " Open two extra counters." if split else ""
        allocation = f"Set {guests} seats at {location}."
        if split:
            allocation = f"Seat {guests - offer.affected} in Hall B and {offer.affected} in the garden pavilion."
        elif offer.id == "annex":
            allocation = f"Seat {guests - offer.affected} in Hall B and {offer.affected} in the indoor annex."
        actions = {
            "venue": f"{location} · {guests} guests. Complete setup before {start}.",
            "seating": allocation + " Keep aisles clear.",
            "guests": f"Send {guests} guests the {location} seating map and {start} start time.",
            "access": f"Verify the step-free route to {location} and mark accessible seats.",
            "catering": f"Start setup at {location} at {setup} for {guests} guests.{added}",
            "counters": f"Station food counters at {location}.{added} Check queue space.",
            "power": f"Load-test the {'generator' if 'Generator' in offer.equipment else 'indoor supply'} at {location}.",
            "decor": f"Move the floral backdrop and signs to {location} starting at {setup}.",
            "lighting": f"Test lighting and dry cable runs at {location} before doors open.",
            "photo": f"Scout {location} at {setup}. Shoot arrivals before the {start} ceremony.",
            "transport": f"Run accessible shuttles to {location}." if split
                         else f"Redirect vehicles to the sheltered drop-off for {location}.",
            "parking": f"Mark vehicle lanes and sheltered pickup points for {location}.",
            "directions": f"Send the updated entrance for {location} with the {start} schedule.",
        }
    else:
        location = next(n["label"] for n in event["nodes"] if n["id"] == "venue")
        actions = {}
        if disruption["type"] == "guests":
            actions = {
                "venue": f"{location} · {guests} guests. {offer.action}",
                "seating": f"Update the floor plan for {guests} guests. {offer.action}",
                "guests": f"Share updated assignments for {guests} guests at {location}.",
                "catering": f"Prepare {guests} portions and confirm dietary needs before {start}.",
                "transport": f"Update transfer manifests to cover {guests} guests.",
                "counters": f"Scale buffet service to {guests} people and check queues.",
            }
        elif disruption["type"] == "vendor":
            # Keep the handover tied to the existing booking and location.
            for node in event["nodes"]:
                if node["id"] in affected:
                    actions[node["id"]] = f"{offer.action} Brief for {node['label']} at {location} by {start}."
    context = {
        "delay": f"New start {event['date']} at {start} · {location}",
        "guests": f"Revised headcount {guests}",
    }.get(disruption["type"], offer.title)
    result = {}
    for node in event["nodes"]:
        key = node["id"]
        if key in affected:
            result[key] = actions.get(key, f"{node['label']} · {context}. {offer.action}")
    return result


def _packages(offers):
    """Bookable delivery options. Bedrock may customise each of the three strategies."""
    packages = {offer.id: offer for offer in offers}
    for offer in offers:
        if "Backup crew" not in offer.equipment and offer.minutes >= 30:
            key = offer.id + "-parallel"
            packages[key] = replace(
                offer, id=key, title=offer.title + " with extra crew",
                action="Use the reserve crew for parallel setup. " + offer.action,
                cost=offer.cost + 7500, minutes=(offer.minutes * 2 + 2) // 3,
                equipment=(*offer.equipment, "Backup crew"),
            )
    return packages


def _repairs(event, offers, conflicts):
    """One bounded repair round. Only relax constraints via costed operations."""
    candidates = []
    for offer in offers:
        failed = conflicts.get(offer.id, [])
        if "Capacity" in failed and offer.id in {"hall", "hall-parallel"}:
            candidates.append(Offer(
                "annex", "Hall B with annex", "Connect Hall B to a 200-seat overflow room with a step-free walkway.",
                48000, 105, offer.affected, "Medium", min(100_000, event["indoorCapacity"] + 200),
                ("Annex", "Extra seating"), "Hall B and indoor annex", offer.id,
            ))
        if "Capacity" in failed and offer.id == "reseat":
            reserved = event.get("requiredResources", [])
            if "Annex" not in reserved and "Tents" not in reserved:
                candidates.append(Offer(
                    "combined", "Annex and marquee", "Open both overflow areas and staff a buffet in each.",
                    28000 + 120 * offer.affected, 85, offer.affected, "Medium",
                    min(100_000, event["capacity"] + 300),
                    ("Annex", "Extra seating", "Tents", "Generator"), revision_of=offer.id,
                ))
        if "Time" in failed:
            faster = _packages([offer]).get(offer.id + "-parallel")
            if faster:
                candidates.append(replace(faster, revision_of=offer.id))
        if "Budget" in failed:
            candidates.append(replace(
                offer, id=offer.id + "-basic", title=offer.title + " at the economy rate",
                action="Use the venue's slower shared setup service. " + offer.action,
                cost=offer.cost * 4 // 5, minutes=offer.minutes + 30, risk="High",
                revision_of=offer.id,
            ))
    return candidates


def _plan(event, disruption, affected, offer, summary=None):
    checks = _checks(event, disruption, offer)
    return {
        "id": offer.id, "title": offer.title, "summary": summary or offer.action,
        "cost": offer.cost, "minutes": offer.minutes,
        "affected": min(event["guests"], offer.affected), "risk": offer.risk,
        "checks": checks, "eligible": all(c["passed"] for c in checks),
        "changes": _changes(event, disruption, affected, offer),
        **({"revisionOf": offer.revision_of} if offer.revision_of else {}),
    }


@lru_cache(maxsize=1)
def _bedrock():
    return boto3.client("bedrock-runtime", config=Config(
        connect_timeout=1, read_timeout=6, retries={"total_max_attempts": 1},
    ))


def _propose(event, disruption, offers, conflicts=None):
    """Converse receives only the catalogue and non-identifying constraints.

    The first response specifies the execution order and brief for three
    strategies. The second selects a targeted revision against PVL feedback.
    No vendor text, custom labels, event names or link tokens leave the engine.
    """
    expected = 1 if conflicts else len(offers)
    packages = {o.id: o for o in offers} if conflicts else _packages(offers)
    constraints = {key: event[key] for key in ("guests", "budget", "minutes", "accessible")}
    constraints["resources"] = sorted(set(RESOURCES).intersection(event["resources"]))
    constraints["affectedTeams"] = [n["id"] for n in event["nodes"]
                                    if n["status"] in {"critical", "warning"} and n["id"] in
                                    {"venue", "catering", "seating", "transport", "photo", "decor"}]
    request = {
        "scenario": disruption["type"], "limits": constraints, "failedChecks": conflicts or {},
        "packages": [vars(o) for o in packages.values()],
    }
    instruction = (
        "Plan recovery for a wedding in India. Choose one package per strategy. "
        "A '-parallel' package is a speed upgrade. Choose it only if the base package "
        "cannot meet the deadline. Never return both the base package and its upgrade. "
        "Prioritise feasibility, guest comfort and low disruption. Use only listed operations. "
        "Generate a short, concrete execution brief for each plan, including the trade-off. "
        "Never claim approval. If given failed checks, select the best corrective package. "
        f"Return exactly {expected} plan(s) in priority order as a JSON array only. "
        'Each item must be {"id":"package id","summary":"one sentence under 180 characters"}.'
    )
    response = _bedrock().converse(
        modelId=os.environ["RIPPLE_BEDROCK_MODEL"],
        system=[{"text": instruction}],
        messages=[{"role": "user", "content": [{"text": json.dumps(request)}]}],
        inferenceConfig={"maxTokens": 480, "temperature": 0.2},
    )
    answer = response["output"]["message"]["content"][0]["text"].strip()
    items = json.loads(answer.removeprefix("```json").removeprefix("```").removesuffix("```"))
    if not isinstance(items, list) or len(items) != expected:
        raise ValueError("Incomplete proposal.")
    result = {}
    for row in items:
        if (not isinstance(row, dict) or set(row) != {"id", "summary"}
                or row["id"] not in packages or row["id"] in result
                or not isinstance(row["summary"], str) or not 1 <= len(row["summary"].strip()) <= 240):
            raise ValueError("Invalid proposal.")
        result[row["id"]] = row["summary"].strip()
    if len({key.removesuffix("-parallel") for key in result}) != expected:
        raise ValueError("Duplicate strategy.")
    return result


def _safe_propose(*args):
    try:
        return _propose(*args)
    except (BotoCoreError, ClientError, KeyError, TypeError, IndexError, AttributeError, ValueError) as exc:
        # Never log a model response or the event.
        LOG.warning("Using venue catalogue after Bedrock error (%s)", type(exc).__name__)
        return {}


def _draft(event, disruption, use_bedrock=None):
    draft, affected = _impact(event, disruption)
    use_bedrock = os.getenv("RIPPLE_MODE") == "aws" if use_bedrock is None else use_bedrock
    proposals = {}
    if use_bedrock and os.getenv("RIPPLE_BEDROCK_MODEL"):
        proposals = _safe_propose(draft, disruption, _offers(draft, disruption))
    return {
        "event": draft, "disruption": disruption, "affected": affected,
        "proposals": proposals, "requested": use_bedrock,
    }


def _failed(plans):
    return {p["id"]: [c["name"] for c in p["checks"] if not c["passed"]]
            for p in plans if not p["eligible"]}


def _validate(event, disruption, affected, proposals, requested):
    offers = _offers(event, disruption)
    if proposals:
        packages = _packages(offers)
        offers = [packages[key] for key in proposals]
    plans = [_plan(event, disruption, affected, o, proposals.get(o.id)) for o in offers]
    conflicts = _failed(plans)
    revisions = _repairs(event, offers, conflicts)
    notices = []
    if requested and not proposals:
        notices.append("Bedrock was unavailable or returned an invalid response. Used the local catalogue.")
    if revisions:
        repairs = [_plan(event, disruption, affected, o) for o in revisions]
        suggestions = _safe_propose(event, disruption, revisions, conflicts) if proposals else {}
        if proposals and not suggestions:
            notices.append("Used local rules for the revision.")
        # A failed revision must never hide a feasible one, even if preferred by the model.
        best = min(repairs, key=lambda p: (
            sum(not c["passed"] for c in p["checks"]), p["id"] not in suggestions, p["cost"]
        ))
        if best["id"] in suggestions:
            best["summary"] = suggestions[best["id"]]
        plans.append(best)
    if not any(p["eligible"] for p in plans):
        closest = min(plans, key=lambda p: sum(not c["passed"] for c in p["checks"]))
        reasons = [c["detail"] for c in closest["checks"] if not c["passed"]]
        notices.append(f"No plan passed. To unblock {closest['title']}, review " + " · ".join(reasons) + ".")
    analysis = {
        "event": event, "disruption": disruption, "affected": affected,
        "plans": plans, "source": "bedrock" if proposals else "local",
    }
    if notices:
        analysis["message"] = " ".join(notices)
    return analysis


def analyze(event, disruption, use_bedrock=None):
    return _validate(**_draft(event, disruption, use_bedrock))


def handler(event, context):
    """Entry point for the two states in the Express workflow."""
    if event["task"] == "plan":
        payload = event["payload"]
        return _draft(payload["event"], payload["disruption"])
    if event["task"] == "validate":
        return _validate(**event["payload"])
    raise ValueError("Unknown workflow task.")


def apply_plan(event, analysis, plan):
    """Optimistic concurrency is enforced by the API. Recheck PVL at commit."""
    disruption = analysis["disruption"]
    draft, affected = _impact(event, disruption)
    if draft != analysis["event"] or affected != analysis["affected"] or plan not in analysis["plans"]:
        raise ValueError("The event has changed. Run the analysis again.")
    packages = _packages(_offers(draft, disruption))
    offers = [packages[p["id"]] for p in analysis["plans"]
              if not p.get("revisionOf") and p["id"] in packages]
    originals = [_plan(draft, disruption, affected, o) for o in offers]
    options = offers + _repairs(draft, offers, _failed(originals))
    offer = next((o for o in options if o.id == plan["id"]), None)
    if not offer:
        raise ValueError("Unknown plan.")
    trusted = _plan(draft, disruption, affected, offer, plan["summary"])
    if not trusted["eligible"] or trusted != plan:
        raise ValueError("The plan no longer passes validation.")
    draft["budget"] -= offer.cost
    draft["capacity"] = offer.capacity
    draft["requiredResources"] = sorted(_resources(draft, offer))
    draft["unavailable"] = sorted(_missing_vendors(draft, disruption))
    for node in draft["nodes"]:
        if node["id"] in affected:
            node.update(status="resolved", detail=trusted["changes"][node["id"]])
            if node["id"] == "venue" and offer.location:
                node["label"] = offer.location
    return draft


def restore_event(current, old):
    """Reinstate a snapshot, keeping current physical constraints and commitments."""
    result = deepcopy(old)
    for key in ("resources", "unavailable", "accessible", "minutes", "budget"):
        result[key] = deepcopy(current[key])
    return result


def validate_restore(current, old):
    event = restore_event(current, old)
    # Rolling back the room booking must not strand newly confirmed guests.
    event["guests"] = max(old["guests"], current["guests"])
    # Recovery spend is not reimbursed by undoing a change. An in-place restore
    # of the original assignments is modelled as having no new booking charge.
    revert = Offer("restore", "Restore", "", 0, 0, 0, "Low", event["capacity"])
    return _checks(event, {"type": "restore"}, revert)
