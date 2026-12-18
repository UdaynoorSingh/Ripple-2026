"""Ripple's deterministic constraint-solving & ripple-propagation engine (<200ms).

Combines graph reachability with hard-constraint verification (zone capacity,
elderly/wheelchair indoor heating below 8°C, rival exclude_pairs, 12-seat shuttle
limits + 20-min fog buffer, and acyclic timeline propagation). Bedrock / Strands
can summarize trade-offs and draft messages, but Python deterministically owns
every number, guest placement, diff, and approval eligibility check.
"""

from collections import Counter, defaultdict
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from functools import lru_cache
import json
import logging
import math
import os
import time

import boto3
import networkx as nx
import ml_risk
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

RESOURCES = ["Tents", "Annex", "Generator", "Shuttles", "Extra seating", "Backup crew"]
LOG = logging.getLogger(__name__)
COLD_THRESHOLD_C = 8
SHUTTLE_SEAT_LIMIT = 12
FOG_BUFFER_MIN = 20


def _graph(event):
    graph = nx.DiGraph()
    graph.add_nodes_from(node["id"] for node in event["nodes"])
    graph.add_edges_from(event["edges"])
    if len(graph) != len(event["nodes"]):
        raise ValueError("Check the arrangement IDs and dependency endpoints.")
    return graph


def _parse_hhmm(hhmm: str, base_date: str = "2026-12-19") -> datetime:
    return datetime.fromisoformat(f"{base_date}T{hhmm}")


def _fmt_hhmm(dt: datetime) -> str:
    return dt.strftime("%H:%M")


def _impact(event, disruption):
    """Project a disruption onto a copy of the event and propagate graph impact."""
    draft = deepcopy(event)
    graph = _graph(draft)
    kind = disruption["type"]
    amount = disruption.get("amount")
    roots = {"venue"}
    incident = disruption.get("incident", {})
    if "forecast_temperature" in disruption:
        draft["temperature"] = disruption["forecast_temperature"]

    if incident:
        roots = set(incident["nodes"])
        draft["guests"] += incident["guest_delta"]
        if incident["temperature_c"] is not None:
            draft["temperature"] = incident["temperature_c"]
        if incident["budget_cut"]:
            draft["budget"] = draft["budget"] * (100 - incident["budget_cut"]) // 100
        if incident["vendor"] and incident["vendor"] not in draft["unavailable"]:
            draft["unavailable"].append(incident["vendor"])
        if (incident["timeline_node"] == "arrival" and kind == "delay" and not incident["arrival_leg"]
                and not disruption.get("taskId")):
            start = datetime.fromisoformat(f"{draft['date']}T{draft['time']}") + timedelta(minutes=amount)
            draft.update(date=start.date().isoformat(), time=start.strftime("%H:%M"))
    elif kind in ("fog_delay", "fog"):
        delay_min = amount if amount is not None else (115 if kind == "fog_delay" else 60)
        roots = {"transport"}
        draft["minutes"] = min(10_000, draft["minutes"] + 30)
        if delay_min >= 90:
            roots.add("guests")
    elif kind == "cold_wave":
        target_temp = amount if (amount is not None and amount <= 15) else 5
        draft["temperature"] = target_temp
        roots = {"venue", "seating", "access", "power"}
    elif kind == "vip_surge":
        extra = amount if amount is not None else 25
        draft["guests"] += extra
        roots = {"seating", "catering", "transport", "guests"}
    elif kind == "guests":
        extra = amount or 25
        draft["guests"] += extra
        if draft["guests"] <= draft["capacity"]:
            roots = {"seating", "catering", "transport"}
    elif kind in ("vendor", "custom"):
        target = disruption.get("nodeId") or ("catering" if kind == "vendor" else "venue")
        roots = {target}
        if kind == "vendor" and target not in draft["unavailable"]:
            draft["unavailable"].append(target)
    elif kind == "delay":
        delta = amount or 120
        start = datetime.fromisoformat(f"{draft['date']}T{draft['time']}") + timedelta(minutes=delta)
        draft["date"] = start.date().isoformat()
        draft["time"] = start.strftime("%H:%M")
        draft["minutes"] = min(10_000, draft["minutes"] + delta)
    elif kind == "budget":
        draft["budget"] = draft["budget"] * (100 - (amount or 20)) // 100
    elif kind == "rain":
        roots = {"venue"}
    else:
        raise ValueError("Unknown disruption type.")

    if not roots.issubset(graph):
        raise ValueError("The affected arrangement is missing.")

    affected = roots.union(*(nx.descendants(graph, root) for root in roots))
    critical = roots.copy()
    if kind in ("rain", "cold_wave") and draft["guests"] > draft["indoorCapacity"]:
        critical.add("seating")
    if kind == "cold_wave" and draft.get("temperature", 14) < COLD_THRESHOLD_C:
        critical.update({"seating", "access"})
    if kind == "vip_surge" and draft["guests"] > draft["indoorCapacity"]:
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
    indoor_delta: int = 0
    move_all_indoor: bool = False
    move_vulnerable_indoor: bool = False
    add_heated_marquee: bool = False
    fog_delay_shift: int = 0


def _offers(event, disruption):
    guests, capacity = event["guests"], event["capacity"]
    indoor = event["indoorCapacity"]
    kind = disruption["type"]
    half = (guests + 1) // 2

    if kind == "fog_delay":
        delay_min = disruption.get("amount") or 115
        return [
            Offer(
                "stagger_shuttles",
                "Stagger 12-Seat Shuttles + 20m Fog Buffer",
                f"Hold Shatabdi 12013 shuttles with a 20-min fog buffer, shift Baraat & Varmala +{delay_min // 2}m, and serve warm lobby refreshments.",
                14500, 35, 48, "Low", capacity, ("Shuttles",), fog_delay_shift=delay_min,
            ),
            Offer(
                "express_convoy",
                "Fog Convoy & Parallel Check-in",
                "Deploy reserve crew + pilot shuttles with 20-min fog buffer for rapid gate check-in so dinner stays near schedule.",
                24000, 25, 48, "Low", capacity, ("Shuttles", "Backup crew"), fog_delay_shift=max(45, delay_min - 25),
            ),
            Offer(
                "split_dinner",
                "Two-Wave Hospitality & Live Counters",
                "Keep local guests on time for Varmala; stage Shatabdi 12013 guests in heated lounge with Wave-2 buffet.",
                19000, 30, 84, "Medium", capacity, ("Shuttles",), fog_delay_shift=delay_min,
            ),
        ]

    if kind == "cold_wave":
        return [
            Offer(
                "indoor_relocate",
                "Full Indoor Relocation (Hall-A + Hall-B)",
                "Move all 120 lawn guests into heated Hall-A & Hall-B; place elderly & wheelchair guests at near-exit tables.",
                18000, 45, 120, "Low", indoor, (), "Hall-A & Hall-B", move_all_indoor=True,
            ),
            Offer(
                "priority_heaters",
                "Priority Elderly Indoor + Heated Marquee",
                "Move elderly & wheelchair guests indoors near exits; enclose Lawn-A with heated tents & generator backup.",
                42000, 75, 40, "Low", capacity, ("Tents", "Generator"), "Hall-A/B & Heated Lawn-A",
                move_vulnerable_indoor=True, add_heated_marquee=True,
            ),
            Offer(
                "courtyard_compact",
                "Close Lawn-B + Compact Heated Lawn-A",
                "Close exposed Lawn-B, move vulnerable guests to Hall-A/B near exits, and heat enclosed Lawn-A.",
                26000, 55, 70, "Medium", capacity - 80, ("Tents",), "Hall-A/B & Enclosed Lawn-A",
                move_vulnerable_indoor=True, add_heated_marquee=True,
            ),
        ]

    if kind == "vip_surge":
        extra = disruption.get("amount") or 25
        booked = event.get("requiredResources", [])
        annex_add = 0 if "Annex" in booked else 60
        marquee_add = 0 if "Tents" in booked else 100
        return [
            Offer(
                "indoor_only_vip",
                "Squeeze into Hall-A & Hall-B Only",
                f"Attempt to absorb +{extra} VIPs inside existing 300-seat Hall-A and Hall-B without overflow.",
                9000, 25, extra, "High", indoor, (),
            ),
            Offer(
                "annex_vip",
                "Open Heated Annex + VIP Shuttle Wave",
                f"Unlock the 60-seat Heated Annex, add {math.ceil(extra / 12)} VIP 12-seat shuttles, and scale catering +{extra} plates.",
                32000, 55, extra, "Low", capacity + annex_add, ("Annex", "Extra seating", "Shuttles"),
                indoor_delta=annex_add,
            ),
            Offer(
                "marquee_vip",
                "Heated VIP Marquee + Split Buffet",
                f"Erect an enclosed heated marquee on Lawn-A with generator, extra seating, and +{extra} plates.",
                44000, 70, extra + 20, "Medium", capacity + marquee_add,
                ("Tents", "Extra seating", "Generator", "Shuttles"), add_heated_marquee=True,
            ),
        ]

    if kind == "rain":
        return [
            Offer(
                "hall",
                "Pichola Hall B Only",
                "Move everyone into Pichola Hall B alone to keep one indoor room.",
                35000, 90, max(guests - 140, 0), "Medium", 140, (), "Pichola Hall B",
            ),
            Offer(
                "tents",
                "Waterproof Heated Tents",
                "Cover Lawn-A and walkways with weatherproof heated tents and generator power.",
                55000, 120, 0, "Low", capacity, ("Tents", "Generator"), "Covered Lakeview Lawn",
                add_heated_marquee=True,
            ),
            Offer(
                "split",
                "Split Indoor Halls (Hall-A + Hall-B)",
                "Relocate lawn tables across Hall-A (160) and Hall-B (140) with accessible exit seating.",
                25000, 60, 120, "Low", indoor, ("Shuttles",), "Hall-A & Hall-B", move_all_indoor=True,
            ),
        ]

    if kind == "fog":
        return [
            Offer("stagger", "Stagger pickups", "Hold 12-seat shuttles with a 20-min fog buffer and push revised pickup QR alerts.",
                  8500, 40, half, "Medium", capacity, ("Shuttles",), fog_delay_shift=60),
            Offer("transfer", "Hotel transfers", "Stage smaller shuttle groups at the hotel and confirm visibility before departure.",
                  19000, 55, guests // 4, "Low", capacity, ("Shuttles",), fog_delay_shift=45),
            Offer("wait", "Sheltered pickup", "Keep guests in the heated lobby until drivers clear the route.",
                  4000, 30, guests, "High", capacity, fog_delay_shift=60),
        ]

    if kind == "guests":
        extra = disruption.get("amount") or 25
        booked = event.get("requiredResources", [])
        annex = 0 if "Annex" in booked else 200
        marquee = 0 if "Tents" in booked else 100
        return [
            Offer("reseat", "Use spare seats", "Assign unused seats and extend meal counts without changing the floor plan.",
                  150 * extra, 25, extra, "Medium", capacity),
            Offer("wing", "Open the annex", "Seat overflow guests in the heated annex and add a second service station.",
                  12500 + 180 * extra, 65, extra, "Low", min(100_000, capacity + annex), ("Annex", "Extra seating"),
                  indoor_delta=annex),
            Offer("extend", "Extend covered seating", "Add covered seats under a heated marquee and extend the buffet line.",
                  18000 + 110 * extra, 50, extra + guests // 10, "Medium", min(100_000, capacity + marquee),
                  ("Tents", "Extra seating", "Generator"), add_heated_marquee=True),
        ]

    if kind == "delay":
        return [
            Offer("shift", "Shift the schedule", "Move every cue to the revised start and extend the staff shift.",
                  75 * (disruption.get("amount") or 120), 30, guests, "Low", capacity,
                  fog_delay_shift=disruption.get("amount") or 120),
            Offer("welcome", "Host a warm reception", "Provide a staffed heated welcome lounge and refreshments until the new start.",
                  50 * guests, 55, guests // 5, "Low", capacity, ("Backup crew",),
                  fog_delay_shift=disruption.get("amount") or 120),
            Offer("shorten", "Shorten the programme", "Drop optional segments, keep all meal services and reconfirm pickup times.",
                  3000, 20, half, "Medium", capacity, fog_delay_shift=60),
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
        existing -= {"Annex", "Extra seating", "Tents", "Generator"}
    return existing.union(offer.equipment)


def _missing_vendors(event, disruption):
    missing = set(event["unavailable"])
    if disruption["type"] == "vendor":
        missing.discard(disruption.get("nodeId") or "catering")
    missing.discard(disruption.get("incident", {}).get("vendor"))
    return missing


def _solve_constraints(event, disruption, offer: Offer):
    """Deterministically solve guest seating, shuttles, and timeline dependencies (<200ms)."""
    t0 = time.perf_counter()
    zones = deepcopy(event.get("zones", []))
    guests = deepcopy(event.get("guests_manifest", []))
    shuttles = deepcopy(event.get("shuttles", []))
    timeline = deepcopy(event.get("timeline_tasks", []))
    exclude_pairs = [tuple(p) for p in event.get("exclude_pairs", [])]

    before_zone_counts = Counter(g["zone_id"] for g in guests)
    before_positions = {g["id"]: (g["zone_id"], g["table_id"]) for g in guests}
    before_times = {t["id"]: t["start_time"] for t in timeline}

    # Apply offer infrastructure adjustments to zones.
    if offer.indoor_delta > 0 and zones and not any(z["id"] == "Annex-C" for z in zones):
        zones.append({
            "id": "Annex-C",
            "name": "Heated Annex C",
            "kind": "INDOOR_HEATED",
            "max_capacity": offer.indoor_delta,
            "heaters": 4,
            "near_exit": True,
            "wheelchair_accessible": True,
            "tables": [
                {"id": f"AN{i}", "capacity": 10, "near_exit": i <= 2}
                for i in range(1, (offer.indoor_delta // 10) + 1)
            ],
        })
    if offer.add_heated_marquee:
        for z in zones:
            if z["id"] == "Lawn-A":
                z["kind"] = "INDOOR_HEATED"
                z["heaters"] = max(z.get("heaters", 0), 6)

    zone_map = {z["id"]: z for z in zones}

    # If vip_surge or guests increased headcount beyond manifest length, materialize new VIP records.
    # Do not materialise thousands of unseatable guests in a blocked plan.
    free = max(0, sum(z["max_capacity"] for z in zones) - len(guests))
    # A restore must verify the exact snapshot without inventing new seats.
    restoring = disruption["type"] == "restore"
    needed_new = 0 if restoring else max(0, min(event["guests"] - len(guests), free, 600))
    if needed_new > 0:
        vip = disruption["type"] == "vip_surge" or disruption.get("incident", {}).get("vip", False)
        prefix = "VIP" if vip else "RSVP"
        offset = sum(g["id"].startswith(prefix) for g in guests)
        vip_wave_id = f"Wave-{len(shuttles) + 1}-{prefix}"
        leg = "VIP Charter / Palace Loop" if vip else "Extra guest shuttle"
        vans_needed = max(1, math.ceil(needed_new / SHUTTLE_SEAT_LIMIT))
        shuttles.append({
            "id": vip_wave_id,
            "train_leg": leg,
            "scheduled_time": "17:10",
            "max_seats": SHUTTLE_SEAT_LIMIT,
            "vans": vans_needed,
            "fog_buffer_min": 0,
            "guest_ids": [],
        })
        for n in range(needed_new):
            gid = f"{prefix}{offset + n + 1:02d}"
            shuttles[-1]["guest_ids"].append(gid)
            guests.append({
                "id": gid,
                "name": f"{prefix} Guest {offset + n + 1}",
                "family_group": prefix,
                "elderly": vip and n < 2,
                "wheelchair": vip and n == 0,
                "vip": vip,
                "zone_id": "UNASSIGNED",
                "table_id": "UNASSIGNED",
                "arrival_leg": leg,
                "shuttle_wave": vip_wave_id,
                "checked_in": False,
                "needs_assistance": False,
                "alert_reason": "New seat and shuttle assignment",
            })

    # Build rival lookup for exclude_pairs.
    rivals = defaultdict(set)
    for a, b in exclude_pairs:
        rivals[a].add(b)
        rivals[b].add(a)

    temp = event.get("temperature", 14)
    kind = disruption["type"]

    # Determine which guests must be relocated (minimize churn: leave unaffected guests put!).
    to_move = []
    for g in guests:
        z = zone_map.get(g["zone_id"])
        must_move = g["zone_id"] == "UNASSIGNED"
        if offer.move_all_indoor and z and z["kind"] != "INDOOR_HEATED":
            must_move = True
        elif (offer.move_vulnerable_indoor or temp < COLD_THRESHOLD_C) and (g.get("elderly") or g.get("wheelchair")) and z and z["kind"] != "INDOOR_HEATED":
            must_move = True
        elif offer.id == "courtyard_compact" and g["zone_id"] == "Lawn-B":
            must_move = True
        elif offer.id == "hall" and g["zone_id"] != "Hall-B":
            must_move = True
        elif offer.id == "indoor_only_vip" and g["zone_id"] == "UNASSIGNED":
            must_move = True
        if must_move and not restoring:
            to_move.append(g)

    # Track current occupancy of guests who are NOT moving.
    moving_ids = {g["id"] for g in to_move}
    zone_counts = Counter()
    table_occupants = defaultdict(set)
    for g in guests:
        if g["id"] not in moving_ids and g["zone_id"] in zone_map:
            zone_counts[g["zone_id"]] += 1
            table_occupants[(g["zone_id"], g["table_id"])].add(g["id"])

    # Determine allowed target zones for moving guests.
    def _allowed_zones(g):
        if offer.id == "hall":
            candidates = [z for z in zones if z["id"] == "Hall-B"]
        elif offer.id == "indoor_only_vip":
            candidates = [z for z in zones if z["id"] in ("Hall-A", "Hall-B")]
        elif offer.move_all_indoor or ((temp < COLD_THRESHOLD_C or kind == "cold_wave") and (g.get("elderly") or g.get("wheelchair"))):
            candidates = [z for z in zones if z["kind"] == "INDOOR_HEATED"]
        elif offer.id == "courtyard_compact":
            candidates = [z for z in zones if z["id"] != "Lawn-B"]
        else:
            candidates = [z for z in zones if z["kind"] == "INDOOR_HEATED"] + [z for z in zones if z["kind"] != "INDOOR_HEATED"]

        if g.get("wheelchair"):
            candidates = [z for z in candidates if z.get("wheelchair_accessible", True)]
        if g.get("wheelchair") or g.get("elderly"):
            candidates.sort(key=lambda z: not any(
                t.get("near_exit") and len(table_occupants[(z["id"], t["id"])]) < t["capacity"]
                for t in z.get("tables", [])
            ))
        return candidates

    # Prioritize wheelchair & elderly guests first so they get near-exit tables.
    to_move.sort(key=lambda g: (not g.get("wheelchair"), not g.get("elderly"), not g.get("vip"), g["id"]))

    unplaced = []
    for g in to_move:
        placed = False
        need_exit = bool(g.get("wheelchair") or g.get("elderly"))
        for z in _allowed_zones(g):
            if zone_counts[z["id"]] >= z["max_capacity"]:
                continue
            tables = sorted(z.get("tables", []), key=lambda t: (not (need_exit and t.get("near_exit")), t["id"]))
            for t in tables:
                occ = table_occupants[(z["id"], t["id"])]
                if len(occ) >= t["capacity"]:
                    continue
                if rivals[g["id"]].intersection(occ):
                    continue
                g["zone_id"] = z["id"]
                g["table_id"] = t["id"]
                g["alert_reason"] = offer.title
                zone_counts[z["id"]] += 1
                occ.add(g["id"])
                placed = True
                break
            if placed:
                break
        if not placed:
            unplaced.append(g["id"])

    # Shuttle wave updates (12-seat limit + 20-min fog buffer).
    shuttle_updates = []
    incident = disruption.get("incident", {})
    delayed_leg = incident.get("arrival_leg")
    fog = kind in ("fog_delay", "fog")
    if fog or (delayed_leg and incident.get("delay_minutes")):
        shift_min = incident.get("delay_minutes") or offer.fog_delay_shift or 60
        for s in shuttles:
            if (s["train_leg"] == delayed_leg if delayed_leg else "Shatabdi" in s["train_leg"] or kind == "fog"):
                before_t = s["scheduled_time"]
                dt = _parse_hhmm(before_t) + timedelta(minutes=shift_min)
                s["scheduled_time"] = _fmt_hhmm(dt)
                s["fog_buffer_min"] = FOG_BUFFER_MIN if fog else 0
                s["vans"] = max(s["vans"], math.ceil(len(s["guest_ids"]) / SHUTTLE_SEAT_LIMIT))
                shuttle_updates.append({
                    "id": s["id"],
                    "train_leg": s["train_leg"],
                    "before_time": before_t,
                    "after_time": s["scheduled_time"],
                    "passengers": len(s["guest_ids"]),
                    "vans": s["vans"],
                    "max_seats": s["max_seats"],
                    "fog_buffer_min": s["fog_buffer_min"],
                })
                for gid in s["guest_ids"]:
                    for g in guests:
                        if g["id"] == gid:
                            g["alert_reason"] = f"Shuttle {s['id']} shifted to {s['scheduled_time']} IST" + (" (+20m fog buffer)" if fog else "")
    if needed_new > 0 and shuttles:
        s = shuttles[-1]
        shuttle_updates.append({
            "id": s["id"],
            "train_leg": s["train_leg"],
            "before_time": "New wave",
            "after_time": s["scheduled_time"],
            "passengers": len(s["guest_ids"]),
            "vans": s["vans"],
            "max_seats": s["max_seats"],
            "fog_buffer_min": s["fog_buffer_min"],
        })

    # Timeline DAG delay propagation.
    timeline_shifts = []
    timeline_valid = True
    if timeline:
        t_map = {t["id"]: t for t in timeline}
        t_graph = nx.DiGraph()
        for t in timeline:
            t_graph.add_node(t["id"])
            for dep in t.get("depends_on", []):
                if dep in t_map:
                    t_graph.add_edge(dep, t["id"])

        shift = 0
        if incident:
            shift = incident["delay_minutes"]
        elif kind in ("fog_delay", "fog"):
            shift = 45 if offer.id == "express_convoy" else (0 if offer.id == "split_dinner" else 60)
        elif kind == "delay":
            shift = offer.fog_delay_shift or 60

        timeline_valid = (nx.is_directed_acyclic_graph(t_graph)
                          and all(dep in t_map for t in timeline for dep in t.get("depends_on", [])))
        target = incident.get("timeline_node")
        if shift > 0 and timeline_valid:
            end_times = {}
            for tid in nx.topological_sort(t_graph):
                task = t_map[tid]
                day = task.get("day_offset", 0)
                orig_start = _parse_hhmm(task["start_time"]) + timedelta(days=day)
                direct = tid == target if target else not task.get("depends_on")
                new_start = orig_start + timedelta(minutes=shift if direct else 0)
                for dep in task.get("depends_on", []):
                    new_start = max(new_start, end_times[dep])
                end_times[tid] = new_start + timedelta(minutes=task["duration_min"])
                after_str = _fmt_hhmm(new_start)
                if new_start != orig_start:
                    task["start_time"] = after_str
                    new_day = day + (new_start.date() - orig_start.date()).days
                    if new_day:
                        task["day_offset"] = new_day
                    task["status"] = "resolved"
                    delta_m = int((new_start - orig_start).total_seconds() // 60)
                    timeline_shifts.append({
                        "id": tid,
                        "title": task["title"],
                        "before_time": before_times[tid] + (f" +{day}d" if day else ""),
                        "after_time": after_str + (f" +{new_day}d" if new_day else ""),
                        "shift_min": delta_m,
                    })

    # Independent Hard-Constraint Verifier.
    violations = []
    if not timeline_valid:
        violations.append("Timeline dependencies contain a cycle or missing task")
    if len(guests) != event["guests"] or len({g["id"] for g in guests}) != len(guests):
        violations.append("Seating capacity or manifest count does not match headcount")
    known_tables = {(z["id"], table["id"]) for z in zones for table in z["tables"]}
    if any((g["zone_id"], g["table_id"]) not in known_tables for g in guests):
        violations.append("Guests must be seated at a known table")
    for z in zones:
        for table in z["tables"]:
            if len(table_occupants[(z["id"], table["id"])]) > table["capacity"]:
                violations.append(f"Table {table['id']} exceeds capacity")
    if unplaced:
        violations.append(f"{len(unplaced)} guest(s) could not be seated within capacity and constraint limits")

    if temp < COLD_THRESHOLD_C or kind == "cold_wave":
        exposed_vuln = [
            g["id"] for g in guests
            if (g.get("elderly") or g.get("wheelchair"))
            and zone_map.get(g["zone_id"], {}).get("kind") != "INDOOR_HEATED"
        ]
        if exposed_vuln:
            violations.append(f"{len(exposed_vuln)} elderly/wheelchair guest(s) remain outside heated indoor zones below 8°C")
    bad_wheelchair = [
        g["id"] for g in guests
        if g.get("wheelchair") and not zone_map.get(g["zone_id"], {}).get("wheelchair_accessible", True)
    ]
    if bad_wheelchair:
        violations.append(f"{len(bad_wheelchair)} wheelchair guest(s) assigned to non-accessible zone")

    for z in zones:
        cnt = sum(1 for g in guests if g["zone_id"] == z["id"])
        if cnt > z["max_capacity"]:
            violations.append(f"Zone {z['id']} exceeds max_capacity ({cnt}/{z['max_capacity']})")

    pos_table = {g["id"]: (g["zone_id"], g["table_id"]) for g in guests}
    for a, b in exclude_pairs:
        if pos_table.get(a) == pos_table.get(b) and pos_table.get(a) not in (None, ("UNASSIGNED", "UNASSIGNED")):
            violations.append(f"Rival pair ({a}, {b}) placed at same table {pos_table[a]}")

    for s in shuttles:
        if s["max_seats"] > SHUTTLE_SEAT_LIMIT or len(s["guest_ids"]) > s["vans"] * s["max_seats"]:
            violations.append(f"Shuttle {s['id']} exceeds 12-seat vehicle limit")
        if fog and (s["train_leg"] == delayed_leg if delayed_leg else "Shatabdi" in s["train_leg"]) and s["fog_buffer_min"] < FOG_BUFFER_MIN:
            violations.append(f"Shuttle {s['id']} lacks 20-min fog buffer")

    total_heaters = sum(z.get("heaters", 0) for z in zones)
    heater_kw = total_heaters * 2
    base_kw = event.get("power_kw", 60)
    gen_bonus = 30 if ("Generator" in offer.equipment and "Generator" in event.get("resources", []) and "Generator" not in event.get("requiredResources", [])) else 0
    available_kw = base_kw + gen_bonus
    if zones and heater_kw > available_kw:
        violations.append(f"Heater power load ({heater_kw} kW) exceeds available supply ({available_kw} kW)")

    # Compute structured Before vs. After diffs.
    guests_moved = []
    unchanged_guests = 0
    for g in guests:
        prev = before_positions.get(g["id"])
        curr = (g["zone_id"], g["table_id"])
        if prev is None:
            guests_moved.append({
                "id": g["id"],
                "name": g["name"],
                "elderly": g["elderly"],
                "wheelchair": g["wheelchair"],
                "from_zone": "New RSVP",
                "from_table": "—",
                "to_zone": g["zone_id"],
                "to_table": g["table_id"],
                "reason": "New RSVP placement",
            })
        elif prev != curr:
            guests_moved.append({
                "id": g["id"],
                "name": g["name"],
                "elderly": g["elderly"],
                "wheelchair": g["wheelchair"],
                "from_zone": prev[0],
                "from_table": prev[1],
                "to_zone": curr[0],
                "to_table": curr[1],
                "reason": "Heated near-exit move" if (g["elderly"] or g["wheelchair"]) else "Zone rebalance",
            })
        else:
            unchanged_guests += 1

    after_zone_counts = Counter(g["zone_id"] for g in guests)
    zone_diffs = {
        z["id"]: {
            "name": z["name"],
            "kind": z["kind"],
            "before": before_zone_counts.get(z["id"], 0),
            "after": after_zone_counts.get(z["id"], 0),
            "max_capacity": z["max_capacity"],
            "heaters": z.get("heaters", 0),
        }
        for z in zones
    }

    severity = "Red" if violations or len(guests_moved) > 80 else ("Amber" if guests_moved or timeline_shifts or shuttle_updates else "Green")
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)

    return {
        "zones": zones,
        "guests_manifest": guests,
        "shuttles": shuttles,
        "timeline_tasks": timeline,
        "violations": violations,
        "execution_ms": elapsed_ms,
        "severity": severity,
        "diffs": {
            "guests_moved_count": len(guests_moved),
            "guests_moved_sample": guests_moved[:12],
            "unchanged_guests": unchanged_guests,
            "zone_counts": zone_diffs,
            "timeline_shifts": timeline_shifts,
            "shuttle_updates": shuttle_updates,
            "exclude_pairs_verified": len(exclude_pairs),
            "heater_kw": heater_kw,
            "available_kw": available_kw,
            "elderly_wheelchair_indoor": sum(
                1 for g in guests
                if (g.get("elderly") or g.get("wheelchair"))
                and zone_map.get(g["zone_id"], {}).get("kind") == "INDOOR_HEATED"
            ),
        },
    }


def _checks(event, disruption, offer, solved=None):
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
        dependencies.append("Temporary lighting/heaters need a generator")
    if not nx.is_directed_acyclic_graph(_graph(event)):
        dependencies.append("Break the circular arrangement dependency")

    violations = solved["violations"] if solved else []
    dependencies.extend(v for v in violations if "timeline" in v.lower() or "heater power" in v.lower())
    cap_ok = event["guests"] <= offer.capacity and not any("capacity" in v.lower() or "seated" in v.lower() for v in violations)
    access_ok = bool(event["accessible"]) and not any("wheelchair" in v.lower() or "elderly" in v.lower() or "8°c" in v.lower() for v in violations)
    dep_ok = (not dependencies) and not any("rival" in v.lower() or "shuttle" in v.lower() or "fog buffer" in v.lower() for v in violations)

    cap_detail = f"{event['guests']:,} guests for {offer.capacity:,} seats"
    if not cap_ok and offer.capacity < event["guests"]:
        cap_detail += f" (short by {event['guests'] - offer.capacity:,})"
    elif not cap_ok:
        cap_detail = next((v for v in violations if "capacity" in v.lower() or "seated" in v.lower()), cap_detail)

    access_detail = "Step-free route & elderly/wheelchair indoor heating verified" if access_ok else (
        next((v for v in violations if "wheelchair" in v.lower() or "elderly" in v.lower()), "Confirm a step-free route")
    )
    dep_detail = ". ".join(dependencies + [v for v in violations if "rival" in v.lower() or "shuttle" in v.lower() or "fog buffer" in v.lower()])
    if not dep_detail:
        dep_detail = f"DAG valid · {len(event.get('exclude_pairs', []))} rival pairs & 12-seat shuttles verified"

    return [
        check("Capacity", cap_ok, cap_detail),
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
        check("Accessibility", access_ok, access_detail),
        check("Dependencies", dep_ok, dep_detail),
    ]


def _changes(event, disruption, affected, offer, solved=None):
    guests = event["guests"]
    start = event["time"]
    begins = datetime.fromisoformat(f"{event['date']}T{start}")
    setup_time = begins - timedelta(minutes=offer.minutes)
    setup = setup_time.strftime("%H:%M" if setup_time.date() == begins.date() else "%d %b %H:%M")
    diffs = solved["diffs"] if solved else {}
    moved = diffs.get("guests_moved_count", 0)
    shuttles = diffs.get("shuttle_updates", [])
    shifts = diffs.get("timeline_shifts", [])

    if offer.id in VARIANTS:
        changes = {
            "seating": f"Assign {moved} new seats and keep {diffs['unchanged_guests']} seats unchanged.",
            "venue": f"Check heated seating for {guests} guests" + (" and open Annex-C." if offer.indoor_delta else "."),
            "catering": f"Prepare {guests} plates. Confirm service with the kitchen.",
            "transport": "Confirm 12-seat vans and pickup times " + ", ".join(
                f"{s['id']} at {s['after_time']}" for s in shuttles),
            "access": "Check accessible routes to reassigned tables.",
            "guests": "Confirm updated guest passes and table assignments.",
        }
        for shift in shifts:
            node = next(t["node_id"] for t in event["timeline_tasks"] if t["id"] == shift["id"])
            changes[node] = (changes.get(node, "") + f" {shift['title']} at {shift['after_time']} IST.").strip()
        if "Backup crew" in offer.equipment:
            vendor = disruption.get("incident", {}).get("vendor") or disruption.get("nodeId") or "catering"
            changes[vendor] = "Activate backup staff. " + changes.get(vendor, "")
        return {key: (changes.get(key) or offer.action)[:500] for key in affected}
    if offer.location:
        location = offer.location
        actions = {
            "venue": f"{location} · {guests} guests at {event.get('temperature', 14)}°C. Complete setup before {start}.",
            "seating": f"Moved {moved} guests to {location}; kept {diffs.get('unchanged_guests', 0)} unchanged. Zero rival-pair conflicts.",
            "guests": f"Updated {guests} live mobile QR passes with {location} seating and heated-zone badges.",
            "access": f"Placed all {diffs.get('elderly_wheelchair_indoor', 0)} elderly/wheelchair guests at near-exit indoor tables.",
            "catering": f"Serve {guests} warm winter plates at {location} starting {setup}.",
            "counters": f"Station four live buffet & heated beverage counters at {location}.",
            "power": f"Load-test {'generator & tent heaters' if 'Generator' in offer.equipment else '14 indoor hall heaters'} at {location}.",
            "decor": f"Shift mandap lamps & floral backdrop to {location} by {setup}.",
            "lighting": f"Verify warm ambient lighting & dry heater cables at {location}.",
            "photo": f"Scout indoor/terrace portrait spots at {location} by {setup}.",
            "transport": f"Route 12-seat shuttles to covered drop-off for {location}.",
            "parking": f"Open sheltered valet lanes adjacent to {location}.",
            "directions": f"Push updated entrance & table pin to all QR guest passes.",
        }
    elif disruption["type"] in ("fog_delay", "fog"):
        varmala = next((t["after_time"] for t in shifts if t["id"] == "varmala"), start)
        wave_summary = ", ".join(f"{s['id']}→{s['after_time']}" for s in shuttles[:2]) or "waves staggered"
        actions = {
            "transport": f"Hold 12-seat vans with +20m fog buffer ({wave_summary}).",
            "parking": "Keep covered valet & heated arrival bay open for delayed waves.",
            "directions": f"Broadcast fog buffer & revised pickup slot to QR guest passes.",
            "guests": f"Notify 48 Shatabdi 12013 guests; Varmala revised to {varmala} IST.",
            "seating": "Hold reserved indoor Hall-A/B tables for delayed train arrivals.",
            "catering": f"Keep soup/chai stations hot; shift dinner plating with Varmala ({varmala} IST).",
            "counters": "Stagger live chaat & dinner counters to match revised arrival wave.",
        }
    elif disruption["type"] in ("vip_surge", "guests"):
        actions = {
            "venue": f"{offer.location or 'Leela Palace'} · Capacity expanded for {guests} guests.",
            "seating": f"Seated +{moved} VIPs with zero rival-pair conflicts; {diffs.get('unchanged_guests', 0)} existing guests untouched.",
            "guests": f"Issued {moved} new VIP QR passes with heated table & shuttle assignments.",
            "catering": f"Increase winter feast prep to {guests} plates (+{moved} VIP portions).",
            "counters": f"Open overflow service line for {guests} guests.",
            "transport": f"Added {shuttles[0]['vans'] if shuttles else 3} 12-seat VIP shuttle vans.",
        }
    else:
        location = next(n["label"] for n in event["nodes"] if n["id"] == "venue")
        actions = {}
        if disruption["type"] == "vendor":
            for node in event["nodes"]:
                if node["id"] in affected:
                    actions[node["id"]] = f"{offer.action} Brief for {node['label']} at {location} by {start}."

    context = {
        "delay": f"New start {event['date']} at {start}",
        "vip_surge": f"Revised headcount {guests}",
        "guests": f"Revised headcount {guests}",
    }.get(disruption["type"], offer.title)
    result = {}
    for node in event["nodes"]:
        key = node["id"]
        if key in affected:
            result[key] = actions.get(key, f"{node['label']} · {context}. {offer.action}")[:500]
    return result


def _packages(offers):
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
    candidates = []
    for offer in offers:
        failed = conflicts.get(offer.id, [])
        if "Capacity" in failed and offer.id in {"hall", "hall-parallel", "indoor_only_vip"}:
            candidates.append(Offer(
                "annex", "Open Heated Annex (60 seats)",
                "Connect Hall-B to the 60-seat Heated Annex with step-free walkway and 4 extra heaters.",
                32000, 55, offer.affected, "Low", event["capacity"] + 60,
                ("Annex", "Extra seating"), "Hall-A/B & Heated Annex", offer.id, indoor_delta=60,
            ))
        if "Capacity" in failed and offer.id == "reseat":
            reserved = event.get("requiredResources", [])
            if "Annex" not in reserved and "Tents" not in reserved:
                candidates.append(Offer(
                    "combined", "Annex and marquee", "Open both overflow areas and staff a buffet in each.",
                    28000 + 120 * offer.affected, 85, offer.affected, "Medium",
                    min(100_000, event["capacity"] + 300),
                    ("Annex", "Extra seating", "Tents", "Generator"), revision_of=offer.id,
                    indoor_delta=60, add_heated_marquee=True,
                ))
        if "Time" in failed:
            faster = _packages([offer]).get(offer.id + "-parallel")
            if faster:
                candidates.append(replace(faster, revision_of=offer.id))
        if "Budget" in failed:
            candidates.append(replace(
                offer, id=offer.id + "-basic", title=offer.title + " at economy rate",
                action="Use the venue's shared setup service. " + offer.action,
                cost=offer.cost * 4 // 5, minutes=offer.minutes + 30, risk="High",
                revision_of=offer.id,
            ))
    return candidates


VARIANTS = {"min_churn": "Minimum-Churn", "zero_cold_risk": "Zero-Cold-Risk"}


def _variant_offer(event, disruption, variant):
    """Price the interventions required by this policy and incident."""
    kind = disruption["type"]
    parsed = disruption.get("incident", {})
    kinds = set(parsed.get("types", [kind]))
    heated = {z["id"] for z in event["zones"] if z["kind"] == "INDOOR_HEATED"}
    all_inside = variant == "zero_cold_risk" or "rain" in kinds
    cold = event["temperature"] < COLD_THRESHOLD_C or "cold_wave" in kinds
    outdoors = [g for g in event["guests_manifest"] if g["zone_id"] not in heated]
    move = sum(all_inside or (cold and (g["wheelchair"] or g["elderly"])) for g in outdoors)
    additional = max(0, event["guests"] - len(event["guests_manifest"]))
    need = event["guests"] if all_inside else len(event["guests_manifest"]) - len(outdoors) + move
    annex = 60 if ("Annex-C" not in heated and (
        need > event["indoorCapacity"] or event["guests"] > event["capacity"]
    )) else 0
    cost, minutes, equipment, actions = 0, 0, set(), []
    if move:
        cost += 6000 + 100 * move
        minutes += 15 + math.ceil(move / 4)
        actions.append(f"Move {move} outdoor guests into heated seating")
    if annex:
        cost += 32000
        minutes += 55
        equipment.update(["Annex", "Extra seating"])
        actions.append("Open the 60-seat heated Annex-C")
    if additional:
        cost += 150 * additional + 1200 * math.ceil(additional / 12)
        minutes += 20
        equipment.add("Shuttles")
        actions.append(f"Add {additional} seats, meals and shuttle places")
    if "vendor" in kinds:
        cost += 9500
        minutes += 35
        equipment.add("Backup crew")
        actions.append(f"Assign backup staff to {parsed.get('vendor') or disruption.get('nodeId') or 'catering'}")
    shift = parsed.get("delay_minutes", 0)
    if kinds & {"fog_delay", "fog"}:
        shift = shift or disruption.get("amount") or (115 if kind == "fog_delay" else 60)
        cost += 14500
        minutes += 35
        equipment.add("Shuttles")
        actions.append(f"Reschedule pickups by {shift} min with a 20 min fog buffer")
    elif "delay" in kinds:
        shift = shift or disruption.get("amount") or 120
        cost += 75 * shift
        minutes += 15
        actions.append(f"Delay {parsed.get('timeline_node') or 'arrival'} by {shift} min and update dependent cues")
    if "budget" in kinds:
        actions.append("Freeze optional purchases under the revised reserve")
    if "custom" in kinds:
        actions.append("Coordinate a manual handover for the affected team")
        cost += 2000
        minutes += 20
    cap = min(100_000, (event["indoorCapacity"] if all_inside else event["capacity"]) + annex)
    return Offer(variant, VARIANTS[variant], ". ".join(actions or ["Keep existing seats and timing"]) + ".",
                 cost, minutes, move + additional, "Low" if all_inside else "Medium",
                 cap, tuple(sorted(equipment)), indoor_delta=annex, move_all_indoor=all_inside,
                 move_vulnerable_indoor=cold, fog_delay_shift=shift)


def _variant_affected(event, affected, solved):
    nodes = set(affected)
    diffs = solved["diffs"]
    if diffs["guests_moved_count"]:
        nodes.update(["seating", "guests", "access", "venue"])
    if diffs["shuttle_updates"]:
        nodes.update(["transport", "directions"])
    changed_tasks = {s["id"] for s in diffs["timeline_shifts"]}
    nodes.update(t["node_id"] for t in solved["timeline_tasks"] if t["id"] in changed_tasks)
    return [n["id"] for n in event["nodes"] if n["id"] in nodes]


def solve_variant(analysis, variant, temperature):
    event, disruption = analysis["event"], analysis["disruption"]
    offer = _variant_offer(event, disruption, variant)
    solved = _solve_constraints(event, disruption, offer)
    affected = _variant_affected(event, analysis["affected"], solved)
    plan = _plan(event, disruption, affected, offer, solved=solved)
    diffs = solved["diffs"]
    diffs["new_guests"] = max(0, len(solved["guests_manifest"]) - len(event["guests_manifest"]))
    diffs["outdoor_after"] = sum(z["after"] for z in diffs["zone_counts"].values()
                                 if z["kind"] == "OUTDOOR_EXPOSED")
    plan.update(plan_variant=variant, moved_guests=diffs["guests_moved_count"],
                unchanged_guests=diffs["unchanged_guests"], cost_impact=offer.cost,
                comfort_score=ml_risk.comfort(solved, temperature),
                delay_minutes=max((s["shift_min"] for s in diffs["timeline_shifts"]), default=0))
    plan["violations"] = list(solved["violations"]) + [
        c["detail"] for c in plan["checks"] if not c["passed"] and c["detail"] not in solved["violations"]
    ]
    return plan, solved


def _plan(event, disruption, affected, offer, summary=None, solved=None):
    if solved is None:
        solved = _solve_constraints(event, disruption, offer)
    checks = _checks(event, disruption, offer, solved)
    eligible = all(c["passed"] for c in checks) and not solved["violations"]
    return {
        "id": offer.id,
        "title": offer.title,
        "summary": summary or offer.action,
        "cost": offer.cost,
        "minutes": offer.minutes,
        "affected": min(event["guests"], max(offer.affected, solved["diffs"]["guests_moved_count"])),
        "risk": offer.risk,
        "checks": checks,
        "eligible": eligible,
        "violations": solved["violations"],
        "execution_ms": solved["execution_ms"],
        "severity": solved["severity"],
        "diffs": solved["diffs"],
        "changes": _changes(event, disruption, affected, offer, solved),
        **({"revisionOf": offer.revision_of} if offer.revision_of else {}),
    }


@lru_cache(maxsize=1)
def _bedrock():
    region = os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION") or "ap-south-1"
    return boto3.client("bedrock-runtime", region_name=region, config=Config(
        connect_timeout=1, read_timeout=6, retries={"total_max_attempts": 1},
    ))


def _propose(event, disruption, offers, conflicts=None):
    expected = 1 if conflicts else len(offers)
    packages = {o.id: o for o in offers} if conflicts else _packages(offers)
    constraints = {key: event[key] for key in ("guests", "budget", "minutes", "accessible")}
    constraints["resources"] = sorted(set(RESOURCES).intersection(event["resources"]))
    constraints["affectedTeams"] = [
        n["id"] for n in event["nodes"]
        if n["status"] in {"critical", "warning"} and n["id"] in
        {"venue", "catering", "seating", "transport", "photo", "decor"}
    ]
    request = {
        "scenario": disruption["type"],
        "limits": constraints,
        "failedChecks": conflicts or {},
        "packages": [
            {k: v for k, v in vars(o).items() if not isinstance(v, bool) and k != "indoor_delta" and k != "fog_delay_shift"}
            for o in packages.values()
        ],
    }
    instruction = (
        "Plan recovery for a winter wedding in Udaipur, India. Choose one package per strategy. "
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
        LOG.warning("Using venue catalogue after Bedrock error (%s)", type(exc).__name__)
        return {}


def _draft(event, disruption, use_bedrock=None):
    draft, affected = _impact(event, disruption)
    mode = os.getenv("APP_MODE") or os.getenv("RIPPLE_MODE")
    use_bedrock = (mode == "aws") if use_bedrock is None else use_bedrock
    proposals = {}
    if not disruption.get("incident") and use_bedrock and os.getenv("RIPPLE_BEDROCK_MODEL"):
        proposals = _safe_propose(draft, disruption, _offers(draft, disruption))
    return {
        "event": draft,
        "disruption": disruption,
        "affected": affected,
        "proposals": proposals,
        "requested": use_bedrock,
    }


def _failed(plans):
    return {p["id"]: [c["name"] for c in p["checks"] if not c["passed"]]
            for p in plans if not p["eligible"]}


def _validate(event, disruption, affected, proposals, requested):
    if disruption.get("incident"):
        # Compound reports are handled by the two policy solves. The legacy
        # catalogue handles a single disruption and would omit other changes.
        return {"event": event, "disruption": disruption, "affected": affected,
                "plans": [], "source": "local", "execution_ms": 0}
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
    recommended = next((p for p in plans if p["eligible"]), plans[0])
    analysis = {
        "planId": recommended["id"],
        "event": event,
        "disruption": disruption,
        "affected": affected,
        "plans": plans,
        "source": "bedrock" if proposals else "local",
        "severity": recommended.get("severity", "Amber"),
        "execution_ms": round(sum(p.get("execution_ms", 0) for p in plans), 2),
    }
    if notices:
        analysis["message"] = " ".join(notices)
    return analysis


def analyze(event, disruption, use_bedrock=None):
    return _validate(**_draft(event, disruption, use_bedrock))


def handler(event, context):
    """Entry point for workflow Lambda tasks."""
    task = event.get("task")
    if task == "plan":
        payload = event["payload"]
        return _draft(payload["event"], payload["disruption"])
    if task == "validate":
        return _validate(**event["payload"])
    raise ValueError("Unknown workflow task.")


def _copy_attendance(current, target):
    """Keep arrival and help information separate from versioned assignments."""
    live = {g["id"]: g for g in current.get("guests_manifest", [])}
    for row in target.get("guests_manifest", []):
        guest = live.get(row["id"])
        if guest is None:
            continue
        for field in ("checked_in", "needs_assistance", "checkin_note"):
            if field in guest:
                row[field] = guest[field]
            else:
                row.pop(field, None)


def apply_plan(event, analysis, plan):
    """Recheck deterministic constraints & commit guest/zone/shuttle/timeline updates."""
    disruption = analysis["disruption"]
    draft, affected = _impact(event, disruption)
    # A check-in should not invalidate an otherwise identical seating plan.
    # Use the latest attendance on commit, while rechecking all planning inputs.
    expected = deepcopy(analysis["event"])
    if expected != draft:
        _copy_attendance(draft, expected)
    if draft != expected or affected != analysis["affected"]:
        raise ValueError("The event has changed. Run the analysis again.")
    if plan["id"] not in {p["id"] for p in analysis["plans"]}:
        raise ValueError("Unknown plan.")
    variant = plan["id"] in VARIANTS
    if variant:
        offer = _variant_offer(draft, disruption, plan["id"])
    else:
        packages = _packages(_offers(draft, disruption))
        offers = [packages[p["id"]] for p in analysis["plans"]
                  if not p.get("revisionOf") and p["id"] in packages]
        originals = [_plan(draft, disruption, affected, o) for o in offers]
        options = offers + _repairs(draft, offers, _failed(originals))
        offer = next((o for o in options if o.id == plan["id"]), None)
    if not offer:
        raise ValueError("Unknown plan.")
    solved = _solve_constraints(draft, disruption, offer)
    if variant:
        affected = _variant_affected(draft, affected, solved)
    trusted_checks = _checks(draft, disruption, offer, solved)
    trusted_eligible = all(c["passed"] for c in trusted_checks) and not solved["violations"]
    if (not trusted_eligible
            or plan.get("cost") != offer.cost
            or plan.get("minutes") != offer.minutes
            or plan.get("checks") != trusted_checks):
        raise ValueError("The plan no longer passes validation.")

    draft["budget"] -= offer.cost
    # Policy limits apply to this seating plan, not future physical capacity.
    draft["capacity"] = draft["capacity"] + offer.indoor_delta if variant else offer.capacity
    if offer.indoor_delta:
        draft["indoorCapacity"] = draft.get("indoorCapacity", 300) + offer.indoor_delta
    if offer.add_heated_marquee:
        draft["indoorCapacity"] = min(draft["capacity"], draft.get("indoorCapacity", 300) + 100)
    if "Generator" in offer.equipment and "Generator" in draft.get("resources", []) and "Generator" not in draft.get("requiredResources", []):
        draft["power_kw"] = draft.get("power_kw", 60) + 30
    draft["requiredResources"] = sorted(_resources(draft, offer))
    draft["unavailable"] = sorted(_missing_vendors(draft, disruption))
    draft["zones"] = solved["zones"]
    draft["guests_manifest"] = solved["guests_manifest"]
    draft["shuttles"] = solved["shuttles"]
    draft["timeline_tasks"] = solved["timeline_tasks"]

    changes = _changes(draft, disruption, affected, offer, solved)
    for node in draft["nodes"]:
        if node["id"] in affected:
            node.update(status="resolved", detail=changes[node["id"]])
            if node["id"] == "venue" and offer.location:
                node["label"] = offer.location
    return draft


def restore_event(current, old):
    """Reinstate a snapshot, keeping current physical constraints and commitments."""
    result = deepcopy(old)
    _copy_attendance(current, result)
    result["temperature"] = current.get("temperature", result.get("temperature", 14))
    for key in ("resources", "unavailable", "accessible", "minutes", "budget"):
        result[key] = deepcopy(current[key])
    return result


def validate_restore(current, old):
    event = restore_event(current, old)
    revert = Offer("restore", "Restore", "", 0, 0, 0, "Low", event["capacity"])
    disruption = {"type": "restore"}
    solved = _solve_constraints(event, disruption, revert)
    restored_ids = {g["id"] for g in event.get("guests_manifest", [])}
    missing = sum(1 for g in current.get("guests_manifest", [])
                  if g["id"] not in restored_ids and (g.get("checked_in") or g.get("needs_assistance")))
    if missing:
        solved["violations"].append(
            f"{missing} guests with check-ins or open assistance requests would not be seated in this version")
    event["guests"] = max(old["guests"], current["guests"])
    return _checks(event, disruption, revert, solved)
