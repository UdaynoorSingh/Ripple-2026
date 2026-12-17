# Ripple API

The web app and API share an origin in local mode. Run the server from the project root with your virtual environment active.

```sh
python -m uvicorn main:app --app-dir backend --port 3000
```

Local mode has one demo organiser and no sign-in. Keep it on a trusted machine. [Deploy on AWS](AWS.md) before sharing links with external vendors. In the AWS deployment, send the Cognito access token in the `Authorization: Bearer <token>` header for every organiser request. API Gateway validates the JWT. The Lambda reads the subject from the gateway's trusted authoriser context. Each subject has its own workspace.

## Try a simulation

This example uses the local server and Python's standard library. It reads the latest revision, simulates heavy rain and prints the hard constraints blocking each plan. The first read creates the demo wedding. The simulation leaves it unchanged.

```python
import json
from urllib.request import Request, urlopen

base = "http://127.0.0.1:3000/api"
with urlopen(base + "/state") as response:
    event = json.load(response)

body = {"revision": event["revision"], "simulate": True, "disruption": {"type": "rain"}}
request = Request(base + "/analyze", data=json.dumps(body).encode(),
                  headers={"Content-Type": "application/json"})
with urlopen(request) as response:
    analysis = json.load(response)

for plan in analysis["plans"]:
    failures = [c["detail"] for c in plan["checks"] if not c["passed"]]
    print(plan["title"], failures or "Eligible")
```

For the sample wedding, 500 guests cannot fit in the 350-seat hall. The planner also evaluates waterproof tents and a split venue. A revision may add a fourth option based on failed checks.

## Organiser endpoints

All paths below begin with `/api`. Send JSON unless uploading a file. The shared field definitions live in [frontend/lib/types.ts](../frontend/lib/types.ts) and [backend/events.py](../backend/events.py).

| Method and path | Input | Result |
| --- | --- | --- |
| `GET /state` | None | Current approved event, analysis, revision, versions, stakeholders, document metadata and forecast |
| `POST /event` | `{event, revision}` | Saves the edited event, appends a version and clears the old analysis |
| `POST /analyze` | `{disruption, simulate, revision}` | Returns an impact graph, plans and checks. Setting `simulate` to false also saves the report and replaces any previous report |
| `DELETE /analysis?revision=…` | None | Dismisses the report and returns current state |
| `POST /approve` | `{planId, revision}` | Rechecks a server-held proposal and returns the new state if eligible |
| `POST /restore` | `{version, confirm, revision}` | Returns `checks`. When all pass and `confirm` is true, appends a new version and also returns `state` |
| `POST /stakeholders` | `{revision, name, nodeId}` | Adds a pending stakeholder to an approved arrangement and returns state. The first stakeholder is the new one |
| `POST /links/{stakeholderId}` | `{}` | Creates or rotates a link. Returns `token` and `expiresAt` once |
| `DELETE /links/{stakeholderId}` | None | Immediately revokes the token and preserves prior replies |
| `POST /weather` | `{}` | Refreshes the live forecast for the Indian city and scheduled event time |
| `POST /documents?name=…` | URL-encoded filename and raw file body with the correct MIME type | Uploads a PDF, JPEG or PNG and returns state |
| `GET /documents/{id}` | None | Downloads the organiser's file as an attachment |

Disruptions use a `type` of `rain`, `fog`, `guests`, `vendor`, `delay`, `budget` or `custom`. Include `nodeId` to identify a vendor or custom arrangement. Include an integer `amount` for extra guests (1–10,000), delay in minutes (1–1,440) or budget cut in percent (1–100). The optional `note` accepts up to 500 characters.

## Versions and concurrent changes

The response field `sourceAvailable` is true only on local builds with a downloadable `Ripple.zip`.

The `revision` counts every saved change, including replies, forecast refreshes and link rotations. The `version` counts only approved event snapshots, starting at 1. After any write that does not return a complete state, read `GET /state` again before making another change. A stale write returns HTTP 409. Reload and review the latest state before resubmitting.

Event times use India Standard Time. Timestamps on history entries use UTC. Edits to the city, date or time clear the forecast. A restore checks the requested snapshot against current constraints. It preserves committed spending and prior history. A failed restore returns the checks without creating a version.

## Stakeholder access

Add a stakeholder by name to any arrangement in the approved event. Multiple people can have the same role, each with a distinct ID, link and reply history. Issue their link separately. A new stakeholder cannot see earlier versions of the assignment. Removing an arrangement or restoring a version without it revokes its links and archives the corresponding stakeholders and their replies internally. Recreating a removed arrangement requires fresh invitations.

The only public AWS endpoints are `GET` and `POST` on `/api/portal/{token}`. They require a live bearer link. Give each vendor their own link from the organiser interface. Anyone who has the URL can read and reply to that assignment. Keep it out of screenshots, analytics and logs. The backend stores a SHA-256 digest of the random token and never returns other vendors' information in portal responses.

- Read the assignment with `GET`. The same link shows the latest approved instructions on every visit.
- Send `{"version":2,"status":"accepted","note":"Ready"}` with `POST`, using the version actually shown to the vendor. Other statuses are `assistance` and `issue`, both requiring a note. An issue becomes the active report and triggers deterministic replanning without a model call.
- Expiry is eight hours after the scheduled start. Moving the event updates active links. Revoked, expired and superseded links return HTTP 404 and cannot be revived. Issue a new link if needed.

## Prototype limits

One workspace holds at most 32 arrangements including the 13 built-in nodes, 128 directed dependencies and 32 documents of up to 3 MiB each. The graph must be acyclic. The compressed event record is capped at 390,000 bytes, with a separate response limit to fit the Lambda envelope. For larger events, move history to individual paginated records. API failures return a human-readable `detail` field. A failed weather refresh leaves the previous forecast intact.
