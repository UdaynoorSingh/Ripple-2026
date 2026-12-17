"""Wire formats, sample wedding, and event-version rules."""

from datetime import UTC, date as CalendarDate, datetime, timedelta, timezone
from typing import Annotated, Literal

import networkx as nx
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

import weather

IST = timezone(timedelta(hours=5, minutes=30))
BASIC_NODES = {
    "venue": ("Outdoor venue", "Palace lawn · 550 guests"),
    "seating": ("Seating", "Set 50 round tables on the lawn by 5 PM."),
    "catering": ("Catering", "Serve dinner on the west lawn from 7:30 PM."),
    "decor": ("Decor", "Finish the floral arch at the lawn entrance by 4 PM."),
    "transport": ("Transport", "Run guest shuttles to the main gate from 4:30 PM."),
    "guests": ("Guests", "500 guests · Table assignments confirmed"),
    "access": ("Accessibility", "Step-free route from the main gate"),
    "counters": ("Food counters", "Four buffet stations on the lawn"),
    "power": ("Power supply", "Mains with generator backup"),
    "lighting": ("Lighting", "Warm string lights above the lawn"),
    "photo": ("Photography", "Meet the couple on the garden terrace at 5 PM."),
    "parking": ("Parking", "Valet service at the main gate"),
    "directions": ("Directions", "Follow signs to the palace lawn"),
}
BASIC_EDGES = {
    "venue": ["seating", "catering", "decor", "transport"],
    "seating": ["guests", "access"],
    "catering": ["counters", "power"],
    "decor": ["lighting", "photo"],
    "transport": ["parking", "directions"],
}
VENDORS = [
    ("catering", "Rohan Sharma", "Catering", "accepted"),
    ("transport", "Neha Joshi", "Transport", "pending"),
    ("decor", "Anika Jain", "Decor", "accepted"),
    ("photo", "Kabir Mehta", "Photography", "accepted"),
    ("seating", "Priya Shah", "Seating", "pending"),
    ("venue", "Aman Verma", "Venue", "accepted"),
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
    resources: list[Label] = Field(max_length=32)
    requiredResources: list[Label] = Field(default_factory=list, max_length=32)
    unavailable: list[Identifier] = Field(max_length=64)
    nodes: list[Node] = Field(max_length=32)
    edges: list[tuple[Identifier, Identifier]] = Field(max_length=128)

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
    type: Literal["rain", "fog", "guests", "vendor", "delay", "budget", "custom"]
    nodeId: Identifier | None = None
    amount: int | None = Field(default=None, ge=1, le=100_000)
    note: Short = ""


class Analyze(Revision):
    disruption: Disruption
    simulate: bool


class Approve(Revision):
    planId: Label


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


def now():
    return datetime.now(UTC).isoformat()


def deadline(event):
    start = datetime.fromisoformat(f"{event['date']}T{event['time']}").replace(tzinfo=IST)
    return (start + timedelta(hours=8)).astimezone(UTC).isoformat()


def initial_state(resources, demo):
    today = datetime.now(IST).date()
    event = {
        "name": "Aarav & Meera’s Wedding", "venue": "The Leela Palace",
        "city": "Udaipur", "date": max(today + timedelta(days=1), CalendarDate(2026, 12, 19)).isoformat(),
        "time": "18:00", "guests": 500, "budget": 60_000, "minutes": 180,
        "capacity": 550, "indoorCapacity": 350, "accessible": True,
        "resources": list(resources), "requiredResources": [], "unavailable": [],
        "nodes": [
            {"id": key, "label": label, "detail": detail, "status": "ok"}
            for key, (label, detail) in BASIC_NODES.items()
        ],
        "edges": [[key, target] for key, targets in BASIC_EDGES.items() for target in targets],
    }
    created = now()
    stakeholders = []
    for node_id, name, role, status in VENDORS:
        history = []
        if status == "accepted":
            history.append({"status": status, "version": 1, "note": "", "createdAt": created})
        stakeholders.append({
            "id": node_id, "name": name, "role": role, "nodeId": node_id,
            "status": status, "history": history, "expiresAt": None,
        })
    return {
        "event": event, "version": 1, "analysis": None,
        "weather": weather.demo_weather() if demo else None,
        "versions": [{"version": 1, "title": "Original event plan", "createdAt": created, "event": event}],
        "stakeholders": stakeholders, "_links": {}, "documents": [],
    }


def assignment(event, stakeholder):
    return next((n["detail"] for n in event["nodes"] if n["id"] == stakeholder["nodeId"]), "")


def new_version(state, event, title, plan=None):
    previous = state["event"]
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
            # Removing an arrangement or restoring an older graph ends access.
            # Keep the response history but never re-enable a removed assignment.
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
            # A moved event can extend live links. Never revive expired tokens.
            if person["expiresAt"] <= now() or deadline(event) <= now():
                state["_links"].pop(person["id"], None)
                person["expiresAt"] = None
            else:
                person["expiresAt"] = deadline(event)
    state["stakeholders"] = active
