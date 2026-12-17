"""Scoped guest access. The database never stores a usable bearer token."""

import hashlib
import re
import secrets

from fastapi import HTTPException

import engine
import services
import storage
from events import assignment, deadline, now

TOKEN = re.compile(r"([0-9a-f]{64})\.([A-Za-z0-9_-]{43})")


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def issue(key, state, revision, identifier, revoke=False):
    person = next((p for p in state["stakeholders"] if p["id"] == identifier), None)
    if not person:
        raise HTTPException(404, "Stakeholder not found.")
    if revoke:
        state["_links"].pop(identifier, None)
        person["expiresAt"] = None
        response = {"revoked": True}
    else:
        expiry = deadline(state["event"])
        if expiry <= now():
            raise HTTPException(410, "The event has ended. Check the date in the event builder.")
        token = f"{key}.{secrets.token_urlsafe(32)}"
        state["_links"][identifier] = digest(token)
        person["expiresAt"] = expiry
        response = {"token": token, "expiresAt": expiry}
    storage.save(key, state, revision)
    return response


def lookup(token):
    # An opaque organiser hash locates a single record. The 256-bit random part
    # authorises access only to the matching assignment in that record.
    error = HTTPException(404, "This event link is invalid, expired or revoked.")
    parsed = TOKEN.fullmatch(token)
    if not parsed:
        raise error
    key = parsed[1]
    state, revision = storage.get(key)
    if state:
        token_hash = digest(token)
        for person in state["stakeholders"]:
            stored = state["_links"].get(person["id"])
            if stored and secrets.compare_digest(token_hash, stored) and person["expiresAt"] > now():
                return key, state, revision, person
    raise error


def view(state, person):
    event = state["event"]
    versions = state["versions"]
    joined = state.get("_joined", {}).get(person["id"], 1)
    previous = assignment(versions[-2]["event"], person) if state["version"] > joined else ""
    return {
        "name": person["name"], "role": person["role"], "eventName": event["name"],
        "venue": event["venue"], "date": event["date"], "time": event["time"],
        "version": state["version"], "previous": previous, "current": assignment(event, person),
        "status": person["status"], "history": person["history"], "expiresAt": person["expiresAt"],
    }


def respond(token, reply):
    key, state, revision, person = lookup(token)
    if reply.version != state["version"]:
        raise HTTPException(409, "Your assignment changed. Refresh to review the latest version.")
    if reply.status != "accepted" and not reply.note:
        raise HTTPException(422, "Describe the issue or the help you need.")
    history = person["history"]
    response = reply.model_dump()
    if history and all(history[-1][k] == v for k, v in response.items()):
        return view(state, person)
    if sum(item["version"] == reply.version for item in history) >= 20:
        raise HTTPException(429, "Response limit reached for this version. Contact your organiser.")
    if reply.status == "issue":
        # A public link can trigger bounded deterministic replanning, never a
        # model call. The organiser can request further options from Bedrock.
        disruption = {"type": "vendor", "nodeId": person["nodeId"], "note": reply.note}
        state["analysis"] = engine.analyze(state["event"], disruption, use_bedrock=False)
    person["status"] = reply.status
    history.append({**response, "createdAt": now()})
    storage.save(key, state, revision)
    if reply.status != "accepted":
        services.notify("Ripple stakeholder update", "A vendor needs attention. Review the event in Ripple.")
    return view(state, person)
