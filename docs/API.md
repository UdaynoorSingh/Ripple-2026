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

The seeded wedding has 300 guests. Pichola Hall B alone has 140 seats, so the legacy single-hall option is blocked. The two policy choices are returned alongside legacy options for a structured disruption.

## Preview a stage delay

Choose an ID from `event.timeline_tasks` and pass the current revision to `POST /api/disrupt`. This example uses the seeded dinner stage and a sample revision.

```json
{
  "revision": 1,
  "simulate": true,
  "disruption": { "type": "delay", "taskId": "dinner", "amount": 60 }
}
```

An explicit `taskId` targets a stage directly. The API accepts 1–1,440 minutes and returns HTTP 422 for an unknown stage, another disruption type or a delay outside that range. The Timeline slider covers 0–180 minutes and disables submission at zero. The preview starts from the approved event. Inspect `plans[].diffs.timeline_shifts` for before and after times. A guest pass includes `day_offset` on each ceremony stage, where 1 means the day after the event date.

## Council and incident reports

Send `{"text":"caterer van stuck 40 min, 15 early guests","simulate":true}` to `POST /api/incident`. Omit `simulate` to save a pending report. Use the current `revision` for concurrency protection. A compound report returns two policy plans because a single-item catalogue option could miss a second issue. The demo treats an explicit count of early guests as extra RSVPs. Local extraction supports one primary vendor, zone, arrival leg and timeline cue per report. In AWS mode the incident text goes to the configured Bedrock model. Use fictional data.

Both routes return `ml_risk`, `council_trace` and `plans`. Filter by `plan_variant` to find `min_churn` and `zero_cold_risk`. Each includes seven checks, operational diffs, estimated cost in INR, comfort, delay, violations, and bilingual stakeholder and guest drafts. `ml_risk` on the event response describes the current event. The copy in an analysis records conditions at planning time. The optional local query `?stream=true` on incident and disrupt delivers newline-delimited JSON with one `step` per record followed by `analysis` or `error`. The cloud gateway uses the standard JSON response.

After a saved report, fetch `GET /api/event` again. Pass this revision to `POST /api/approve` with either `planId` or `plan_variant`, or use `POST /api/approve/zero_cold_risk`. Approval rebuilds the selected strategy. A new workflow uses a unique approval key so either choice can resume it. Old plan IDs remain available on structured reports.

## Organiser endpoints

All paths below begin with `/api`. Send JSON unless uploading a file. The shared field definitions live in [frontend/lib/types.ts](../frontend/lib/types.ts) and [backend/events.py](../backend/events.py).

| Method and path | Input | Result |
| --- | --- | --- |
| `GET /event` or `GET /state` | Optional `?since=<revision>` | Full workspace on change. A matching revision returns only `revision`, `unchanged: true` and `ml_risk` with updated age |
| `POST /event` | `{event, revision}` | Saves the edited event, appends a version and clears the old analysis |
| `POST /incident` | `{text, revision?, simulate?}` | Parses a report, maps dependencies and compares two policies |
| `POST /disrupt` | Flat disruption or the same body as analyze | Returns the council result and all original catalogue plans |
| `POST /approve/{plan_id}` | `{revision}` | Rechecks and applies the chosen plan |
| `POST /analyze` | `{disruption, simulate, revision}` | Returns an impact graph, plans and checks. Setting `simulate` to false also saves the report and replaces any previous report |
| `DELETE /analysis?revision=…` | None | Dismisses the report and returns current state |
| `POST /approve` | `{planId, revision}` or `{plan_variant, revision}` | Rechecks a server-held proposal and returns the new state if eligible |
| `POST /guest-links/{guest_id}` | `{}` | Organiser receives `pass` and `token`. The local sample uses an empty token |
| `DELETE /guest-links/{guest_id}` | None | In cloud mode, revokes the guest’s previous tokens and returns a replacement pass and token |
| `POST /restore` | `{version, confirm, revision}` | Returns `checks`. When all pass and `confirm` is true, appends a new version and also returns `state` |
| `POST /stakeholders` | `{revision, name, nodeId}` | Adds a pending stakeholder to an approved arrangement and returns state. The first stakeholder is the new one |
| `POST /links/{stakeholderId}` | `{}` | Creates or rotates a link. Returns `token` and `expiresAt` once |
| `DELETE /links/{stakeholderId}` | None | Immediately revokes the token and preserves prior replies |
| `POST /weather` | `{}` | Refreshes the live forecast for the Indian city and scheduled event time |
| `POST /documents?name=…` | URL-encoded filename and raw file body with the correct MIME type | Uploads a PDF, JPEG or PNG and returns state |
| `GET /documents/{id}` | None | Downloads the organiser's file as an attachment |

Disruptions use a `type` of `cold_wave`, `fog_delay`, `vip_surge`, `rain`, `fog`, `guests`, `vendor`, `delay`, `budget` or `custom`. Include `nodeId` to identify a vendor or custom arrangement. Include an integer `amount` for extra guests (1–10,000), delay in minutes (1–1,440) or budget cut in percent (1–100). The optional `note` accepts up to 500 characters.

## Versions and concurrent changes

The response field `sourceAvailable` is true only on local builds with a downloadable `Ripple.zip`.

The `revision` counts every saved change, including replies, forecast refreshes and link rotations. The `version` counts only approved event snapshots, starting at 1. After any write that does not return a complete state, read `GET /state` again before making another change. A stale write returns HTTP 409. Reload and review the latest state before resubmitting.

Event times use India Standard Time. Timestamps on history entries use UTC. Edits to the city, date or time clear the forecast. A restore checks the requested snapshot against current constraints. It preserves committed spending and prior history. A failed restore returns the checks without creating a version.

## Stakeholder access

Add a stakeholder by name to any arrangement in the approved event. Multiple people can have the same role, each with a distinct ID, link and reply history. Issue their link separately. A new stakeholder cannot see earlier versions of the assignment. Removing an arrangement or restoring a version without it revokes its links and archives the corresponding stakeholders and their replies internally. Recreating a removed arrangement requires fresh invitations.

Vendor endpoints are `GET` and `POST` on `/api/portal/{token}`. They require a live bearer link. Give each vendor their own link from the organiser interface. Anyone who has the URL can read and reply to that assignment. Keep it out of screenshots, analytics and logs. The backend stores a SHA-256 digest of the random token and never returns other vendors' information in portal responses.

- Read the assignment with `GET`. The same link shows the latest approved instructions on every visit.
- Send `{"version":2,"status":"accepted","note":"Ready"}` with `POST`, using the version shown to the vendor. Other statuses are `assistance` and `issue`, both requiring a note. An issue is logged in history. It triggers deterministic replanning only when there is no pending decision.
- Expiry is eight hours after the scheduled start. Moving the event updates active links. Revoked, expired and superseded links return HTTP 404 and cannot be revived. Issue a new link if needed.

## Guest passes

Open **Guest Arrivals**, choose a guest, then use **Open guest pass**. Local sample URLs such as `/pass?guestId=G003` work on the demo computer. On AWS the organiser creates a private URL with a signed token in its fragment. The guest page reads the fragment and sends `Authorization: RipplePass <token>` to the two guest endpoints below. The API verifies the workspace, guest ID, signature, expiry and revocation state. Invalid or expired passes return 404. Tokens expire no later than eight hours after the scheduled event start used at issuance. Anyone with the QR or link can use the pass until it expires or is revoked.

- `GET /api/pass/{guest_id}` returns that guest’s seating, shuttle, instructions, attendance and schedule.
- `POST /api/pass/{guest_id}/checkin` accepts `{"checked_in":true}`, `{"needs_assistance":true}` or `{"needs_assistance":false}`. Either flag can change independently. The legacy empty body checks in. Repeating a request without changes leaves the revision unchanged and does not send a second alert.

Cloud guest routes are reachable without a Cognito session so guests can open a pass. Organiser endpoints still require the gateway-validated access token. The local server accepts guest IDs alone and should use synthetic records only.

## Prototype limits

One workspace holds at most 32 arrangements including the 13 built-in nodes, 128 directed dependencies and 32 documents of up to 3 MiB each. The graph must be acyclic. The compressed event record is capped at 390,000 bytes, with a separate response limit to fit the Lambda envelope. For larger events, move history to individual paginated records. API failures return a human-readable `detail` field. A failed weather refresh leaves the previous forecast intact.
