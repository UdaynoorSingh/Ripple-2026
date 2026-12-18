"""Scoped guest access. The database never stores a usable bearer token."""

from datetime import datetime
import hashlib
import hmac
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


def _signature(state, key, guest_id, expires):
    nonce = state.get("_pass_revocations", {}).get(guest_id, "")
    data = f"guest-pass/v1|{key}|{guest_id}|{expires}|{nonce}"
    return hmac.new(bytes.fromhex(state["_pass_secret"]), data.encode(), hashlib.sha256).hexdigest()


def guest_token(key, state, guest_id):
    """Only an authenticated organiser may mint a guest-scoped cloud pass."""
    expiry = deadline(state["event"])
    if expiry <= now():
        raise HTTPException(410, "The event has ended. Check its date before issuing a pass.")
    expires = int(datetime.fromisoformat(expiry).timestamp())
    signature = _signature(state, key, guest_id, expires)
    return f"{key}.{expires}.{signature}"


def read_guest(token, guest_id):
    """Use a signed workspace reference. Do not scan for a default event."""
    invalid = HTTPException(404, "This pass is invalid or expired. Ask the organiser for a new link.")
    match = re.fullmatch(r"([0-9a-f]{64})\.([0-9]{1,11})\.([0-9a-f]{64})", token)
    if not match:
        raise invalid
    key, expires, signature = match.groups()
    if int(expires) <= datetime.fromisoformat(now()).timestamp():
        raise invalid
    state, revision = storage.get(key)
    if (not state or not state.get("_pass_secret") or deadline(state["event"]) <= now()
            or not hmac.compare_digest(signature, _signature(state, key, guest_id, expires))):
        raise invalid
    return key, state, revision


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
    if reply.status == "issue" and not state.get("analysis"):
        # Always log the issue, but don't discard a pending organiser decision.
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
