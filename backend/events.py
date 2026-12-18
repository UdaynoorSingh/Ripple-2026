"""Wire formats, 300-guest Udaipur winter wedding seed, health checks, and versioning."""

from datetime import UTC, date as CalendarDate, datetime, timedelta, timezone
import secrets
from typing import Annotated, Literal

import networkx as nx
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

import weather

IST = timezone(timedelta(hours=5, minutes=30))

BASIC_NODES = {
    "venue": ("Udaipur venue", "Hall-A & Hall-B (300 indoor heated) + Lakeview Lawns"),
    "seating": ("Seating & heaters", "300 guests across 30 tables · 14 indoor heaters ready"),
    "catering": ("Catering", "Winter feast & hot beverage stations from 7:00 PM IST"),
    "decor": ("Decor", "Finish mandap & courtyard brass lamps by 4:30 PM IST"),
    "transport": ("Shuttle fleet", "12-seat palace shuttles for Shatabdi 12013 & airport arrivals"),
    "guests": ("Guests & passes", "300 guests · QR passes & rival-pair table rules enforced"),
    "access": ("Accessibility", "Prioritise step-free routes and available exit tables for guests who need them"),
    "counters": ("Food counters", "Four live winter counters + heated chai & soup stations"),
    "power": ("Power & heaters", "Mains + 2 backup generators powering 18 zone heaters"),
    "lighting": ("Lighting", "Warm string lights & fog beacons along palace driveway"),
    "photo": ("Photography", "Couple & family portraits at sunset terrace at 5:15 PM IST"),
    "parking": ("Parking & bay", "Covered valet & sheltered VIP drop-off bay at main gate"),
    "directions": ("Directions", "Live QR pass routing & heated lobby signage"),
}

BASIC_EDGES = {
    "venue": ["seating", "catering", "decor", "transport"],
    "seating": ["guests", "access"],
    "catering": ["counters", "power"],
    "decor": ["lighting", "photo"],
    "transport": ["parking", "directions"],
}

VENDORS = [
    ("catering", "Rohan Sharma", "Catering Lead", "accepted"),
    ("transport", "Neha Joshi", "Transport Lead", "pending"),
    ("venue", "Aman Verma", "Venue & Heater Manager", "accepted"),
    ("seating", "Priya Shah", "Ceremony Coordinator", "pending"),
    ("decor", "Anika Jain", "Decor & Lighting Lead", "accepted"),
    ("photo", "Kabir Mehta", "Photography Lead", "accepted"),
]

FIRST_NAMES = [
    "Aarav", "Vivaan", "Aditya", "Vihaan", "Arjun", "Reyansh", "Siddharth", "Krishna",
    "Ishaan", "Shaurya", "Rohan", "Karan", "Vikram", "Nikhil", "Pranav", "Kabir",
    "Ananya", "Diya", "Meera", "Sanya", "Kavya", "Ira", "Nisha", "Priya",
    "Riya", "Sneha", "Tanvi", "Pooja", "Nandini", "Shruti", "Aditi", "Gauri",
]

LAST_NAMES = [
    "Sharma", "Rathore", "Mehta", "Singhania", "Joshi", "Verma", "Kapoor", "Malhotra",
    "Agarwal", "Patel", "Iyer", "Bhatia", "Chauhan", "Saxena", "Khanna", "Desai",
]

EXCLUDE_PAIRS: list[tuple[str, str]] = [
    ("G014", "G042"),
    ("G027", "G088"),
    ("G033", "G105"),
    ("G051", "G119"),
    ("G064", "G140"),
    ("G077", "G198"),
]

Identifier = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][a-zA-Z0-9_-]{0,63}$")]
Label = Annotated[str, StringConstraints(min_length=1, max_length=120, strip_whitespace=True)]
Short = Annotated[str, StringConstraints(max_length=500, strip_whitespace=True)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Node(Input):
    id: Identifier
    label: Label
    detail: Short
    status: Literal["ok", "warning", "critical", "resolved"]


class TableSpec(Input):
    id: str
    capacity: int = Field(default=10, ge=1, le=50)
    near_exit: bool = False


class Zone(Input):
    id: str
    name: str
    kind: Literal["INDOOR_HEATED", "OUTDOOR_EXPOSED"]
    max_capacity: int = Field(ge=1, le=50_000)
    heaters: int = Field(default=0, ge=0, le=500)
    near_exit: bool = False
    wheelchair_accessible: bool = True
    tables: list[TableSpec] = Field(default_factory=list)


class GuestRecord(Input):
    id: str
    name: str
    family_group: str = "General"
    elderly: bool = False
    wheelchair: bool = False
    vip: bool = False
    zone_id: str
    table_id: str
    arrival_leg: str = "Local Udaipur"
    shuttle_wave: str = "Self-Drive"
    checked_in: bool = False
    needs_assistance: bool = False
    alert_reason: str = ""
    checkin_note: Short = ""


class ShuttleWave(Input):
    id: str
    train_leg: str
    scheduled_time: str
    max_seats: int = Field(default=12, ge=1, le=100)
    vans: int = Field(default=1, ge=1, le=50)
    fog_buffer_min: int = Field(default=0, ge=0, le=240)
    guest_ids: list[str] = Field(default_factory=list)


class TimelineTask(Input):
    id: str
    title: str
    node_id: str
    start_time: str
    day_offset: int = Field(default=0, ge=0)
    duration_min: int = Field(ge=5, le=720)
    depends_on: list[str] = Field(default_factory=list)
    status: Literal["ok", "warning", "critical", "resolved"] = "ok"


class Event(Input):
    name: Label
    venue: Label
    city: Label
    date: CalendarDate
    time: Annotated[str, StringConstraints(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")]
    guests: int = Field(ge=1, le=100_000)
    budget: int = Field(ge=0, le=1_000_000_000)
    minutes: int = Field(ge=0, le=10_000)
    capacity: int = Field(ge=1, le=100_000)
    indoorCapacity: int = Field(ge=0, le=100_000)
    accessible: bool
    temperature: int = Field(default=14, ge=-30, le=60)
    power_kw: int = Field(default=60, ge=0, le=5000)
    resources: list[Label] = Field(max_length=32)
    requiredResources: list[Label] = Field(default_factory=list, max_length=32)
    unavailable: list[Identifier] = Field(max_length=64)
    nodes: list[Node] = Field(max_length=32)
    edges: list[tuple[Identifier, Identifier]] = Field(max_length=128)
    zones: list[Zone] = Field(default_factory=list)
    guests_manifest: list[GuestRecord] = Field(default_factory=list)
    exclude_pairs: list[tuple[str, str]] = Field(default_factory=list)
    shuttles: list[ShuttleWave] = Field(default_factory=list)
    timeline_tasks: list[TimelineTask] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_graph(self):
        ids = {n.id for n in self.nodes}
        if not ids.issuperset(BASIC_NODES) or len(ids) != len(self.nodes):
            raise ValueError("Keep all built-in arrangements and use unique IDs.")
        if not ids.issuperset(self.unavailable):
            raise ValueError("Unavailable vendors must belong to this event.")
        if not all(start in ids and end in ids for start, end in self.edges):
            raise ValueError("Connect existing arrangements only.")
        if len(set(self.edges)) != len(self.edges):
            raise ValueError("Remove duplicate dependencies.")
        graph = nx.DiGraph()
        graph.add_edges_from(self.edges)
        if not nx.is_directed_acyclic_graph(graph):
            raise ValueError("Dependencies cannot form a cycle.")
        if not 2000 <= self.date.year <= 2100:
            raise ValueError("Please enter a date between 2000 and 2100.")
        return self


class Revision(Input):
    revision: int = Field(ge=1)


class Edit(Revision):
    event: Event


class Disruption(Input):
    type: Literal[
        "fog_delay", "cold_wave", "vip_surge",
        "rain", "fog", "guests", "vendor", "delay", "budget", "custom",
    ]
    nodeId: Identifier | None = None
    taskId: Identifier | None = None
    amount: int | None = Field(default=None, ge=-30, le=100_000)
    note: Short = ""


class Analyze(Revision):
    disruption: Disruption
    simulate: bool = False


class Approve(Revision):
    planId: Label | None = None
    plan_variant: Literal["min_churn", "zero_cold_risk"] | None = None

    @model_validator(mode="after")
    def require_choice(self):
        if bool(self.planId) == bool(self.plan_variant):
            raise ValueError("Select one plan ID or plan variant.")
        return self


class Incident(Input):
    text: Annotated[str, StringConstraints(min_length=1, max_length=500, strip_whitespace=True)]
    revision: int | None = Field(default=None, ge=1)
    simulate: bool = False


class Restore(Revision):
    version: int = Field(ge=1)
    confirm: bool


class Invite(Revision):
    name: Label
    nodeId: Identifier


class Reply(Input):
    status: Literal["accepted", "issue", "assistance"]
    note: Short = ""
    version: int = Field(ge=1)


class CheckinRequest(Input):
    checked_in: bool = True
    needs_assistance: bool = False
    note: Short = ""


def now():
    return datetime.now(UTC).isoformat()


def deadline(event):
    start = datetime.fromisoformat(f"{event['date']}T{event['time']}").replace(tzinfo=IST)
    return (start + timedelta(hours=8)).astimezone(UTC).isoformat()


def _seed_zones():
    return [
        {
            "id": "Hall-A",
            "name": "Mewar Hall A",
            "kind": "INDOOR_HEATED",
            "max_capacity": 160,
            "heaters": 8,
            "near_exit": True,
            "wheelchair_accessible": True,
            "tables": [{"id": f"A{i}", "capacity": 10, "near_exit": i <= 5} for i in range(1, 17)],
        },
        {
            "id": "Hall-B",
            "name": "Pichola Hall B",
            "kind": "INDOOR_HEATED",
            "max_capacity": 140,
            "heaters": 6,
            "near_exit": True,
            "wheelchair_accessible": True,
            "tables": [{"id": f"B{i}", "capacity": 10, "near_exit": i <= 4} for i in range(1, 15)],
        },
        {
            "id": "Lawn-A",
            "name": "Lakeview Lawn A",
            "kind": "OUTDOOR_EXPOSED",
            "max_capacity": 100,
            "heaters": 2,
            "near_exit": False,
            "wheelchair_accessible": True,
            "tables": [{"id": f"LA{i}", "capacity": 10, "near_exit": False} for i in range(1, 11)],
        },
        {
            "id": "Lawn-B",
            "name": "Courtyard Lawn B",
            "kind": "OUTDOOR_EXPOSED",
            "max_capacity": 80,
            "heaters": 2,
            "near_exit": False,
            "wheelchair_accessible": False,
            "tables": [{"id": f"LB{i}", "capacity": 10, "near_exit": False} for i in range(1, 9)],
        },
    ]


def _seed_guests_and_shuttles():
    # Seat 300 guests deterministically:
    # Hall-A: 110 (A1..A11), Hall-B: 70 (B1..B7), Lawn-A: 70 (LA1..LA7), Lawn-B: 50 (LB1..LB5).
    # Leaves 50 indoor seats in Hall-A + 70 indoor seats in Hall-B = 120 indoor heated seats free.
    slots = []
    for t in range(1, 12):
        for _ in range(10):
            slots.append(("Hall-A", f"A{t}"))
    for t in range(1, 8):
        for _ in range(10):
            slots.append(("Hall-B", f"B{t}"))
    for t in range(1, 8):
        for _ in range(10):
            slots.append(("Lawn-A", f"LA{t}"))
    for t in range(1, 6):
        for _ in range(10):
            slots.append(("Lawn-B", f"LB{t}"))

    wave_defs = [
        ("Wave-1", "Shatabdi 12013", "15:20", 2),
        ("Wave-2", "Shatabdi 12013", "15:50", 2),
        ("Wave-3", "Vande Bharat 20979", "16:15", 3),
        ("Wave-4", "IndiGo 6E-214", "16:45", 3),
        ("Wave-5", "City Hotels Loop", "17:15", 5),
    ]
    shuttles = {
        w_id: {
            "id": w_id,
            "train_leg": leg,
            "scheduled_time": sched,
            "max_seats": 12,
            "vans": vans,
            "fog_buffer_min": 0,
            "guest_ids": [],
        }
        for w_id, leg, sched, vans in wave_defs
    }

    family_groups = [
        "Bride-Sharma", "Groom-Rathore", "VIP-Delhi", "Jaipur-Elders", "Udaipur-Hosts", "College-Friends",
    ]
    guests = []
    for idx in range(300):
        gid = f"G{idx + 1:03d}"
        zone_id, table_id = slots[idx]
        first = FIRST_NAMES[idx % len(FIRST_NAMES)]
        last = LAST_NAMES[(idx // len(FIRST_NAMES) + idx) % len(LAST_NAMES)]
        name = f"{first} {last}"
        elderly = False
        wheelchair = False
        vip = False
        if idx == 0:
            name = "Kamla Devi (Dadi Maa)"
            zone_id, table_id = "Lawn-A", "LA1"
            elderly = True
            wheelchair = True
            vip = True
        elif idx == 1:
            name = "Raghavendra Singhania"
            vip = True
        elif idx == 2:
            name = "Dr. Meenakshi Iyer"
            zone_id, table_id = "Lawn-A", "LA2"
            elderly = True
            wheelchair = True
        else:
            if zone_id == "Lawn-A" and 181 <= idx <= 194:
                elderly = True
                wheelchair = idx in (183, 188)
            elif zone_id == "Lawn-B" and 251 <= idx <= 258:
                elderly = True
            elif zone_id == "Hall-A" and idx < 15:
                elderly = True
                wheelchair = idx in (4, 9)
            elif zone_id == "Hall-B" and 112 <= idx <= 116:
                elderly = True
            vip = idx < 30

        # Assign arriving shuttle legs for the first 180 guests (respecting 12 seats/van).
        if idx < 24:
            w_id = "Wave-1"
        elif idx < 48:
            w_id = "Wave-2"
        elif idx < 84:
            w_id = "Wave-3"
        elif idx < 120:
            w_id = "Wave-4"
        elif idx < 180:
            w_id = "Wave-5"
        else:
            w_id = "Palace-Stay"

        if w_id in shuttles:
            shuttles[w_id]["guest_ids"].append(gid)
            arrival_leg = shuttles[w_id]["train_leg"]
        else:
            arrival_leg = "Palace Resident"

        guests.append({
            "id": gid,
            "name": name,
            "family_group": family_groups[idx % len(family_groups)],
            "elderly": elderly,
            "wheelchair": wheelchair,
            "vip": vip,
            "zone_id": zone_id,
            "table_id": table_id,
            "arrival_leg": arrival_leg,
            "shuttle_wave": w_id,
            "checked_in": w_id == "Palace-Stay",
            "needs_assistance": False,
            "alert_reason": "",
        })

    # Ensure G001 is on Wave-1 Shatabdi 12013 & Lawn-A LA1 (swap position 180 if needed).
    guests[0]["zone_id"], guests[0]["table_id"] = "Lawn-A", "LA1"
    guests[180]["zone_id"], guests[180]["table_id"] = "Hall-A", "A1"
    guests[2]["zone_id"], guests[2]["table_id"] = "Lawn-A", "LA2"
    guests[190]["zone_id"], guests[190]["table_id"] = "Hall-A", "A1"

    return guests, list(shuttles.values())


def _seed_timeline():
    return [
        {
            "id": "arrival",
            "title": "Guest Arrival & Shatabdi 12013",
            "node_id": "transport",
            "start_time": "15:10",
            "duration_min": 50,
            "depends_on": [],
            "status": "ok",
        },
        {
            "id": "checkin",
            "title": "Hospitality & Heater Prep",
            "node_id": "seating",
            "start_time": "16:00",
            "duration_min": 45,
            "depends_on": ["arrival"],
            "status": "ok",
        },
        {
            "id": "baraat",
            "title": "Royal Baraat Procession",
            "node_id": "decor",
            "start_time": "17:00",
            "duration_min": 45,
            "depends_on": ["arrival", "checkin"],
            "status": "ok",
        },
        {
            "id": "varmala",
            "title": "Varmala Ceremony",
            "node_id": "venue",
            "start_time": "18:00",
            "duration_min": 40,
            "depends_on": ["baraat"],
            "status": "ok",
        },
        {
            "id": "dinner",
            "title": "Winter Feast & Plating",
            "node_id": "catering",
            "start_time": "19:00",
            "duration_min": 90,
            "depends_on": ["varmala", "checkin"],
            "status": "ok",
        },
        {
            "id": "bidaai",
            "title": "Departure Shuttles",
            "node_id": "parking",
            "start_time": "21:00",
            "duration_min": 45,
            "depends_on": ["dinner"],
            "status": "ok",
        },
    ]


def initial_state(resources, demo):
    today = datetime.now(IST).date()
    guests_manifest, shuttles = _seed_guests_and_shuttles()
    event = {
        "name": "Aarav & Meera’s Winter Wedding",
        "venue": "The Leela Palace, Lake Pichola",
        "city": "Udaipur",
        "date": max(today + timedelta(days=1), CalendarDate(2026, 12, 19)).isoformat(),
        "time": "18:00",
        "guests": len(guests_manifest),
        "budget": 120_000,
        "minutes": 180,
        "capacity": 480,
        "indoorCapacity": 300,
        "accessible": True,
        "temperature": 14,
        "power_kw": 60,
        "resources": list(resources),
        "requiredResources": [],
        "unavailable": [],
        "nodes": [
            {"id": key, "label": label, "detail": detail, "status": "ok"}
            for key, (label, detail) in BASIC_NODES.items()
        ],
        "edges": [[key, target] for key, targets in BASIC_EDGES.items() for target in targets],
        "zones": _seed_zones(),
        "guests_manifest": guests_manifest,
        "exclude_pairs": [list(pair) for pair in EXCLUDE_PAIRS],
        "shuttles": shuttles,
        "timeline_tasks": _seed_timeline(),
    }
    created = now()
    stakeholders = []
    for node_id, name, role, status in VENDORS:
        history = []
        if status == "accepted":
            history.append({"status": status, "version": 1, "note": "", "createdAt": created})
        stakeholders.append({
            "id": node_id,
            "name": name,
            "role": role,
            "nodeId": node_id,
            "status": status,
            "history": history,
            "expiresAt": None,
        })
    return {
        "event": event,
        "version": 1,
        "analysis": None,
        "weather": weather.demo_weather() if demo else None,
        "versions": [{"version": 1, "title": "Original winter wedding plan", "createdAt": created, "event": event}],
        "stakeholders": stakeholders,
        "_links": {},
        "documents": [],
        "manifests": [],
    }


def compute_health(state):
    """Compute the three top-bar live health pills (Green / Amber / Red)."""
    event = state["event"]
    analysis = state.get("analysis")
    active_event = analysis["event"] if analysis else event
    nodes = {n["id"]: n["status"] for n in active_event.get("nodes", [])}
    guests = event.get("guests_manifest", [])
    temp = active_event.get("temperature", 14)

    def _worst(ids):
        vals = [nodes.get(i, "ok") for i in ids]
        if "critical" in vals:
            return "Red"
        if "warning" in vals:
            return "Amber"
        return "Green"

    # 1. Seating & Heaters
    seating_status = _worst(["venue", "seating", "access", "power"])
    outdoor_vuln = sum(
        1 for g in guests
        if (g.get("elderly") or g.get("wheelchair"))
        and any(z["id"] == g.get("zone_id") and z["kind"] == "OUTDOOR_EXPOSED" for z in event.get("zones", []))
    )
    if temp < 8 and outdoor_vuln > 0 and not analysis:
        seating_status = "Red"
    indoor_cap = event.get("indoorCapacity", 300)
    if active_event.get("guests", 300) > active_event.get("capacity", 480):
        seating_status = "Red"
    heaters_total = sum(z.get("heaters", 0) for z in event.get("zones", []))
    seating_detail = (
        f"{outdoor_vuln} elderly/wheelchair outdoors at {temp}°C"
        if temp < 8 and outdoor_vuln
        else f"{indoor_cap} indoor heated seats · {heaters_total} heaters"
    )

    # 2. Guest Arrivals
    arrivals_status = _worst(["guests", "transport", "directions"])
    assist_count = sum(1 for g in guests if g.get("needs_assistance"))
    checked_count = sum(1 for g in guests if g.get("checked_in"))
    if assist_count > 0 and arrivals_status == "Green":
        arrivals_status = "Amber"
    arrivals_detail = (
        f"{assist_count} assistance alert · {checked_count}/{len(guests) or event['guests']} arrived"
        if assist_count
        else f"{checked_count}/{len(guests) or event['guests']} checked in · Shatabdi 12013 tracked"
    )

    # 3. Catering & Shuttles
    catering_status = _worst(["catering", "counters", "transport", "parking"])
    vendor_issues = [s for s in state.get("stakeholders", []) if s["status"] in ("issue", "assistance")]
    if vendor_issues and catering_status == "Green":
        catering_status = "Amber"
    catering_detail = (
        f"{len(vendor_issues)} vendor alert(s) active"
        if vendor_issues
        else f"{active_event['guests']} plates · 12-seat shuttle fleet ready"
    )

    return {
        "seating_heaters": {"label": "Seating & Heaters", "status": seating_status, "detail": seating_detail},
        "guest_arrivals": {"label": "Guest Arrivals", "status": arrivals_status, "detail": arrivals_detail},
        "catering_shuttles": {"label": "Catering & Shuttles", "status": catering_status, "detail": catering_detail},
    }


def assignment(event, stakeholder):
    return next((n["detail"] for n in event["nodes"] if n["id"] == stakeholder["nodeId"]), "")


def new_version(state, event, title, plan=None):
    previous = state["event"]
    if state.get("_pass_secret"):
        # A later RSVP may reuse a retired ID. Its former link must stay invalid.
        ids = {g["id"] for g in event.get("guests_manifest", [])}
        for guest in previous.get("guests_manifest", []):
            if guest["id"] not in ids:
                state.setdefault("_pass_revocations", {})[guest["id"]] = secrets.token_hex(16)
    state["event"] = event
    state["version"] += 1
    state["analysis"] = None
    snapshot = {"version": state["version"], "title": title, "createdAt": now(), "event": event}
    if plan:
        snapshot["plan"] = plan
    state["versions"].append(snapshot)
    changed = {field for field in event if previous.get(field) != event[field]}
    if changed.intersection({"city", "date", "time"}):
        state["weather"] = None
    node_ids = {node["id"] for node in event["nodes"]}
    active = []
    for person in state["stakeholders"]:
        if person["nodeId"] not in node_ids:
            state["_links"].pop(person["id"], None)
            person["expiresAt"] = None
            state.setdefault("_archive", []).append(person)
            continue
        active.append(person)
        if (assignment(previous, person) != assignment(event, person)
                or changed.intersection({"venue", "date", "time", "city", "guests"})
                or plan and person["nodeId"] in plan["changes"]):
            person["status"] = "pending"
        if person["expiresAt"]:
            if person["expiresAt"] <= now() or deadline(event) <= now():
                state["_links"].pop(person["id"], None)
                person["expiresAt"] = None
            else:
                person["expiresAt"] = deadline(event)
    state["stakeholders"] = active
