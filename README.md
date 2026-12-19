# Ripple

**One change. Every consequence handled.**

Built by **Team_Forge (TNHD25)** for **AWS × WeMakeDevs Winter Hacks (Dec 17–20, 2026)**.

Ripple is a zero-onboarding **Winter Event Disruption & Recovery Orchestrator** built around a **300-guest North Indian winter wedding in Udaipur** (*Aarav & Meera’s Winter Wedding* at *The Leela Palace, Lake Pichola*). When winter fog delays *Shatabdi 12013*, a cold wave drops outdoor temperatures below 8°C, or late VIP RSVPs arrive, Ripple traces dependencies across seating, heaters, accessibility, 12-seat shuttles, power load, and ceremony schedules—combining a **deterministic `<200ms` Python constraint solver** with **AWS Strands Agents SDK** triage and **AWS Step Functions (`.waitForTaskToken`)** human-in-the-loop approval.

![Ripple wedding dashboard](docs/overview.webp)

---

## Table of Contents

1. [System Architecture](#1-system-architecture)
2. [UI & UX Design](#2-ui--ux-design)
3. [How Users Interact & Perform Every Task](#3-how-users-interact--perform-every-task)
4. [How the Backend Handles Everything](#4-how-the-backend-handles-everything)
5. [Data Storage: What Is Stored & Where](#5-data-storage-what-is-stored--where)
6. [Authentication & Authorization](#6-authentication--authorization)
7. [API Reference Summary](#7-api-reference-summary)
8. [Run Locally, Deploy to AWS & Verify](#8-run-locally-deploy-to-aws--verify)

---

## 1. System Architecture

```text
+----------------------------------+      HTTPS / JWT / Tokens      +-----------------------------------+
|  Next.js 16 Static Frontend      | -----------------------------> |  Amazon API Gateway (HTTP API v2) |
|  (Amplify Hosting / Local Static)|                                |  - Cognito JWT Authorizer         |
|  - Top Health Strip & Incident   |                                |  - Public Portal & Guest Pass     |
|  - Winter Outlook (ML Risk)      |                                +-----------------------------------+
|  - React Flow Ripple Graph       |                                                  |
|  - Strands Council Drawer        |                                                  v
|  - Schedule Float & QR Scanner   |                                +-----------------------------------+
+----------------------------------+                                |  AWS Lambda (main.handler)        |
                                                                    |  FastAPI + Mangum + Strands SDK   |
                                                                    +-----------------------------------+
                                                                      |         |           |         |
         +------------------------------------------------------------+         |           |         +----------------------+
         |                                                                      |           |                                |
         v                                                                      v           v                                v
+---------------------------------------+                        +-------------------+  +------------------+   +---------------------------+
| Deterministic Solver (engine.py)      |                        | Strands Council   |  | Amazon SNS       |   | Amazon DynamoDB           |
| - <200ms 300-guest placement          |                        | (agent.py)        |  | Notifications    |   | RippleStateTable          |
| - Elderly/wheelchair <8°C indoors     |                        | - Forecaster      |  | - affectedRoles  |   | - Single-table CAS locks  |
| - Rival exclude_pairs & 12-seat vans  |                        | - Optimizer       |  |   MsgAttributes  |   | - TASK#<gate> wait tokens |
| - Heater kW load & DAG validation     |                        | - Comms (EN + HI) |  +------------------+   +---------------------------+
+---------------------------------------+                        +-------------------+                                       |
                                                                   |          ^                                              v
                                                                   |          |                                +---------------------------+
                                                                   |          +---- Amazon Bedrock Converse    | AWS Step Functions        |
                                                                   |                                           | RippleApprovalFlow        |
                                                                   +-----------------------------------------> | (.waitForTaskToken Gate)  |
                                                                                                               +---------------------------+
                                                                                                                             |
                                                                                                                             v
                                                                                                               +---------------------------+
                                                                                                               | Amazon S3 (Documents)     |
                                                                                                               | - Private docs (3 MiB)    |
                                                                                                               | - Exported JSON manifests |
                                                                                                               +---------------------------+
```

Ripple runs identically in two modes via `APP_MODE` (also compatible with `RIPPLE_MODE`):
- **`APP_MODE=local`:** Zero AWS credentials required. FastAPI serves the static Next.js build (`frontend/out/`), persists compressed state in local SQLite (`.ripple/ripple.sqlite3`), runs Strands `@tool` functions deterministically, and supports live Open-Meteo weather with offline fallback.
- **`APP_MODE=aws` (`ap-south-1`):** Static Next.js export on **AWS Amplify**, **Amazon Cognito** authentication, **API Gateway HTTP API**, **AWS Lambda**, **DynamoDB** conditional writes, **Step Functions** `.waitForTaskToken` approval pauses + Express workflow, **Amazon Bedrock** via Strands Agents SDK, **Amazon SNS**, **Amazon S3**, **EventBridge**, and **CloudWatch Logs**.

---

## 2. UI & UX Design

### Visual Identity & Theme ([globals.css](file:///c:/Users/suday/OneDrive/Desktop/Ripple/Ripple/frontend/app/globals.css), [layout.tsx](file:///c:/Users/suday/OneDrive/Desktop/Ripple/Ripple/frontend/app/layout.tsx))
- **Color System:** Calm, high-contrast operational palette built on deep teal (`--brand: #08796f`, `--dark: #07655f`), soft mint highlights (`--accent: #e2f4ee`), slate ink (`--ink: #192f33`), muted slate (`--muted: #657479`), and warm off-white surface (`--back: #f6f8f8`) with crisp white rounded cards (`--radius: 17px`).
- **Semantic Status Tokens:**
  - **Green / Resolved / Accepted:** `#159566` on `#e3f6eb`
  - **Amber / Warning / Pending:** `#e39a2f` on `#fff2d9`
  - **Red / Critical / Issue:** `#e3635e` on `#feece9`
- **Typography:** Self-hosted **Newsreader Variable** serif for editorial wedding titles (`Aarav & Meera’s Winter Wedding`) paired with **DM Sans Variable** for operational controls, tables, and timelines.
- **Hero Art:** Custom Udaipur palace panorama (`frontend/public/udaipur.webp`) masked smoothly into a warm ivory gradient.

### Navigation & Responsive Ergonomics ([page.tsx](file:///c:/Users/suday/OneDrive/Desktop/Ripple/Ripple/frontend/app/page.tsx), [workspace.css](file:///c:/Users/suday/OneDrive/Desktop/Ripple/Ripple/frontend/app/workspace.css))
- **Desktop:** Collapsible left sidebar grouped into **Workspace** (`Overview`, `Ripple graph`, `Timeline`, `Stakeholders`, `Event builder`) and **Planning** (`Disruptions`, `Recovery plans`, `Simulation lab`), plus a **Demo guide** checklist and **Workspace details** modal.
- **Mobile & Tablet (`<= 960px`):** Slide-over navigation drawer with focus scrim, single-column responsive grids, and a sticky **Bottom Navigation Bar** (`Home`, `Graph`, `Timeline`, `Plans`, `Passes`).
- **Keyboard & Accessibility:** `Ctrl+K` / `⌘K` opens **Search workspace**; `Escape` closes drawers/modals; `aria-live="polite"` regions announce council steps and schedule metrics; `prefers-reduced-motion` disables transitions cleanly.

---

## 3. How Users Interact & Perform Every Task

Ripple serves **three user personas** with tailored interfaces:

### Persona 1: The Event Organiser (`/`)

#### Task 1 — Monitor Live Event Health & Weather (`Overview`)
- **Top Health Strip:** Three live status pills—**Seating & Heaters**, **Guest Arrivals**, and **Catering & Shuttles**—turn `Ready` (Green), `Watch` (Amber), or `Critical` (Red) automatically based on node states, `<8°C` outdoor exposure, vendor alerts, and guest assistance requests.
- **Winter Outlook (`ml_risk` panel):** Displays per-zone **Thermal risk (`0–100`)** and per-arrival-leg **Fog delay probability (`%`)** with `90%` uncertainty bands and explicit data-age badges (`Live · Open-Meteo`, `Stale · Fallback`, or `Offline fallback`).
- **Udaipur Weather Watch:** Click the refresh icon (`POST /api/weather`) to pull live hourly Open-Meteo forecasts (`temperature_2m`, `dew_point_2m`, `relative_humidity_2m`, `precipitation_probability`, WMO `weather_code`), or click **Simulate Cold Wave (5°C)**.

#### Task 2 — Report or Simulate a Disruption (`Overview`, `Disruptions`, `Simulation lab`)
The organiser can trigger triage in four ways:
1. **Natural-Language Incident Bar ("What changed?"):** Type an incident like `"Caterer van stuck 40 min, 15 early guests"` or click the **microphone button** to dictate in `en-IN` (`SpeechRecognition`), then click **Analyse**.
2. **One-Click Quick Winter Tests:** Click **Fog delay +115m**, **Cold wave 5°C**, or **+25 VIP RSVPs** right under the incident bar.
3. **Structured Modal (`Simulate` or `Report disruption` in the top bar):** Pick from all 10 scenario types (`fog_delay`, `cold_wave`, `vip_surge`, `rain`, `fog`, `guests`, `vendor`, `delay`, `budget`, `custom`), enter amounts/targets/notes, and run either a dry-run simulation or a live report.
4. **From the Graph or Timeline:** Click **Report change** on any arrangement node, or **Preview recovery** after testing a stage delay.

> **Simulation Safety:** Simulations and previews (`simulate: true`) never overwrite the approved event, budget, guest passes, or pending report. If a live report is already pending, previews let the organiser inspect results first and confirm **Replace report** via **Use this report**.

#### Task 3 — Inspect the Recovery Council & Approve a Plan ([Recovery.tsx](file:///c:/Users/suday/OneDrive/Desktop/Ripple/Ripple/frontend/components/Recovery.tsx))
1. **Live Council Stream:** Opens the **Recovery council** drawer streaming each completed step in real time (`NDJSON` locally):
   - `[Forecaster] predict_risk()`
   - `[Optimizer] solve_constraints()` (runs both `min_churn` and `zero_cold_risk`)
   - `[Optimizer] compare_plans()`
   - `[Comms] draft_stakeholder_packets()`
2. **Compare Strategies:** Radio-select **Minimum-Churn** vs. **Zero-Cold-Risk** (or expand **Other recovery options** to inspect venue catalogue options and blocked plans). Each card displays:
   - Seats assigned vs. unchanged guests, maximum schedule delay, comfort score (`/100`), cost impact, reserve remaining, and violations (`0` when eligible).
3. **Inspect Verification & Diffs:**
   - **Review checks:** Shows all 7 deterministic checks (`Capacity`, `Budget`, `Time`, `Resources`, `Vendor availability`, `Accessibility`, `Dependencies`).
   - **Before and after:** Table of zone occupancy (`Hall-A`, `Hall-B`, `Lawn-A`, `Lawn-B`, `Annex-C`), sample guest relocations, shuttle wave shifts (`12-seat` vans + `20m` fog buffer), ceremony timeline shifts, rival pair count, and heater power draw (`heater_kw / available_kw`).
   - **Alert preview:** Select any affected stakeholder or guest (e.g., `G001 Dadi Maa`) to preview their exact **English and Hindi** notification.
4. **Approve & Broadcast:** Click **Approve plan** (local) or **Approve & Broadcast via SNS** (AWS) → confirm in the summary modal → Ripple re-verifies every constraint, creates a new version, updates all guest passes and vendor links, exports manifests, resumes Step Functions, and notifies SNS.

#### Task 4 — Trace Dependencies in the Ripple Graph ([Graph.tsx](file:///c:/Users/suday/OneDrive/Desktop/Ripple/Ripple/frontend/components/Graph.tsx))
- Switch between interactive **React Flow** canvas (pan/zoom/fit) and **List view**.
- Click any node (e.g., `Seating & heaters`) to view its instructions, direct prerequisites, downstream dependents, or trigger **Trace from here** / **Report change**.
- Click **Trace impact** (`Affects` or `Depends on`) to compute and highlight the **BFS shortest dependency path** between any two arrangements.

#### Task 5 — Test Ceremony Delays, Download Manifests & Restore Versions ([Schedule.tsx](file:///c:/Users/suday/OneDrive/Desktop/Ripple/Ripple/frontend/components/Schedule.tsx), [Timeline.tsx](file:///c:/Users/suday/OneDrive/Desktop/Ripple/Ripple/frontend/components/Timeline.tsx))
- **Schedule Impact:** Switch between **Approved**, **Pending plan**, and **Test a delay**. Pick a stage (`Guest Arrival`, `Hospitality`, `Baraat`, `Varmala`, `Dinner`, `Departure`), drag the `0–180` min slider or click `15m`/`30m`/`60m`, view each stage’s **approved buffer (total float)** and expected finish time (including `+1d` past midnight), and click **Preview recovery**.
- **Exported Manifests:** Download approved seating & shuttle manifests in **CSV** (`guest_id, name, zone_id, table_id, shuttle_wave, elderly, wheelchair, vip`) or **JSON** format (`GET /api/manifests/{id}`).
- **Event History & Rollback:** Select any historical version, compare arrangement/schedule diffs against any other version, and click **Validate restore → Confirm restore**. Restores preserve real-world check-ins, assistance requests, current temperature, remaining budget, and resource constraints.

#### Task 6 — Coordinate Team Links & Scan Guest QR Passes ([Stakeholders.tsx](file:///c:/Users/suday/OneDrive/Desktop/Ripple/Ripple/frontend/components/Stakeholders.tsx), [GuestPass.tsx](file:///c:/Users/suday/OneDrive/Desktop/Ripple/Ripple/frontend/components/GuestPass.tsx))
- **Event team tab:** Add team members (`Add member`), create/copy/replace/revoke private portal URLs (`/#portal/<token>`), and refresh to see `Accepted`, `Issue reported`, or `Help requested` responses.
- **Live Guest QR Pass tab:**
  - Search any guest by name or ID (`datalist` autocomplete), click quick chips (`G001`–`G003`), or click **Scan Guest QR** to upload/capture a QR image decoded client-side with `jsQR`.
  - View open **Assistance requested** alerts and click **Open guest pass** / **Copy link** / **Revoke and replace link** (in AWS mode).

#### Task 7 — Customize the Wedding & Documents ([Builder.tsx](file:///c:/Users/suday/OneDrive/Desktop/Ripple/Ripple/frontend/components/Builder.tsx))
- Edit event details (date, time, headcount, recovery reserve, indoor capacity, step-free access, available equipment, available teams), add/remove custom graph nodes and edges (cycle-checked), and upload/download private PDF, PNG, or JPEG attachments (`<= 3 MiB`, up to 32 files).

---

### Persona 2: Vendors / Event Leads (`/#portal/<token>`)
1. Open the private URL issued by the organiser—no sign-in required.
2. View **only** their own arrangement’s **Previously** vs. **Current assignment · vN** instructions and response history.
3. Click **Accept**, **Request assistance** (requires a note), or **Report issue** (requires a note; automatically runs deterministic replanning for that arrangement if no organiser decision is pending).

---

### Persona 3: Wedding Guests (`/pass?guestId=<id>#pass=<token>`)
1. Scan their QR code or open their pass link on a phone.
2. See their **Zone**, **Table**, **Warmth badge** (`Indoor heated` vs. `Outdoor seating`), **Near exit** / **Wheelchair** status, **Shuttle wave & pickup time** (plus any `+20 min fog buffer`), bilingual update banner, and live **Schedule · IST**.
3. Tap **Check in** upon landing or **Need Assistance** (with toggle to **Resolve assistance**)—updating the organiser dashboard immediately.

---

## 4. How the Backend Handles Everything

| Module | Responsibility |
| --- | --- |
| [main.py](file:///c:/Users/suday/OneDrive/Desktop/Ripple/Ripple/backend/main.py) | FastAPI HTTP router + `Mangum` Lambda adapter + `handler()` entry point for EventBridge (`weather`) and Step Functions (`approval_gate`, `commit_broadcast`). Enforces security headers, log redaction, optimistic concurrency (`revision`), and server-side re-validation on commit. |
| [events.py](file:///c:/Users/suday/OneDrive/Desktop/Ripple/Ripple/backend/events.py) | Strict Pydantic v2 input schemas (`extra="forbid"`), DAG cycle validator (`nx.is_directed_acyclic_graph`), 300-guest Udaipur seed generator (`Hall-A` 160, `Hall-B` 140, `Lawn-A` 100, `Lawn-B` 80; 6 rival `exclude_pairs`; 5 shuttle waves; 6 timeline tasks), `compute_health()`, and `new_version()`. |
| [incident.py](file:///c:/Users/suday/OneDrive/Desktop/Ripple/Ripple/backend/incident.py) | Converts free-text incident reports into bounded `Entities` (`delay_minutes`, `guest_delta`, `temperature_c`, `vendor`, `zone`, `timeline_node`, `arrival_leg`, `weather`, `vip`, `budget_cut`) using deterministic regex extraction with optional Bedrock entity extraction (explicit local numeric bounds always take precedence). |
| [ml_risk.py](file:///c:/Users/suday/OneDrive/Desktop/Ripple/Ripple/backend/ml_risk.py) | Inspectable logistic regression risk models for `fog_delay_probability` (temperature, dew point spread, humidity, arrival hour, leg intercept) and `thermal_risk_score` (zone exposure, heater density, temperature, elderly/wheelchair ratios), returning 90% Gaussian logit uncertainty intervals and flagging `Amber` (`>=40`) / `Red` (`>=70`). |
| [engine.py](file:///c:/Users/suday/OneDrive/Desktop/Ripple/Ripple/backend/engine.py) | Deterministic `<200ms` solver (`_solve_constraints`, `solve_variant` for `min_churn` & `zero_cold_risk`, `analyze`, `apply_plan`, `validate_restore`). Enforces 7 hard checks: Capacity, Budget, Time, Resources, Vendor availability, Accessibility (`<8°C` elderly/wheelchair indoors near exits), and Dependencies (graph & timeline DAG, rival `exclude_pairs`, 12-seat shuttles + 20m fog buffer, and `2 kW/heater` power supply). |
| [agent.py](file:///c:/Users/suday/OneDrive/Desktop/Ripple/Ripple/backend/agent.py) | Request-scoped **AWS Strands Agents SDK** (`strands-agents`) council (`Forecaster`, `Optimizer`, `Comms`) executing `@tool` calls (`predict_risk`, `solve_constraints`, `draft_stakeholder_packets`) via Strands async tool runner locally or `BedrockModel` (`Converse`, `streaming=False`) in AWS mode, generating bilingual EN/HI messages from verified diffs. |
| [services.py](file:///c:/Users/suday/OneDrive/Desktop/Ripple/Ripple/backend/services.py) | AWS integrations & local parity: Step Functions Express `start_sync_execution` (`RecoveryWorkflow`), Standard `start_execution` / `send_task_success` / `send_task_failure` (`RippleApprovalFlow` `.waitForTaskToken`), SNS `publish` with `affectedRoles` `MessageAttributes`, S3/local document & manifest storage, and EventBridge weather monitor. |
| [weather.py](file:///c:/Users/suday/OneDrive/Desktop/Ripple/Ripple/backend/weather.py) | Open-Meteo geocoding (`countryCode=IN`) & hourly forecast fetcher (`Asia/Kolkata`), `is_stale` freshness check (`45` min window), and explicit `WeatherError` / offline fallback handling. |
| [portal.py](file:///c:/Users/suday/OneDrive/Desktop/Ripple/Ripple/backend/portal.py) | Scoped vendor token issuance/lookup/revocation (SHA-256 digest + `secrets.compare_digest`), and HMAC-SHA256 guest pass token generation & verification (`guest_token`, `read_guest`). |

### End-to-End Request Flow (`Disrupt → Gate → Approve`)
1. **Disrupt (`POST /api/disrupt` or `POST /api/incident`):**
   - Reads current `state` & `revision`. Injects live `<8°C` Open-Meteo temperature if fresh.
   - Runs `services.plan()` (`engine.analyze()` locally or Express Step Function in AWS) + `agent.triage_disruption()` (`min_churn` & `zero_cold_risk` + EN/HI packets).
   - If `simulate=false`: closes any superseded Step Functions gate (`send_task_failure`), starts a new `RippleApprovalFlow` execution (`start_execution`), saves `analysis` + `approvalGate` into `state`, and persists via CAS.
   - Inside `RippleApprovalFlow`, Step Functions invokes `ApiFunction` (`task: approval_gate`) with `lambda:invoke.waitForTaskToken`, which stores `TASK#<gate>` in DynamoDB and pauses execution until organiser approval.
2. **Approve (`POST /api/approve/{plan_id}` or `POST /api/approve`):**
   - Re-validates the chosen plan from scratch via `engine.apply_plan()` (so forged client payloads or stale weather/seat limits are rejected).
   - Attaches bilingual `alert_reason` strings onto affected guests’ records, increments `version`, clears `analysis`, and exports JSON manifest to S3 / `.ripple/manifests/`.
   - Commits atomically via CAS (`ConditionExpression: #revision = :rev` in DynamoDB or `WHERE revision=?` in SQLite).
   - Pops `TASK#<gate>` and calls `stepfunctions.send_task_success()`, resuming `RippleApprovalFlow` → `BroadcastConfirmation`.
   - Publishes an SNS notification with `affectedRoles` attributes (containing zero guest PII or secret links).

---

## 5. Data Storage: What Is Stored & Where

Every organiser workspace is stored as a single compressed JSON aggregate (`zlib.compress`) with optimistic Compare-And-Swap (`revision` integer) so concurrent writes never clobber each other (`HTTP 409` on conflict).

| Data Type | Local Mode (`APP_MODE=local`) | AWS Mode (`APP_MODE=aws`, `ap-south-1`) | Key / Structure & Limits |
| --- | --- | --- | --- |
| **Event State, 300 Guests, Versions, Stakeholders, Weather, Pending Analysis** | SQLite table `events` in `.ripple/ripple.sqlite3` (overridable via `RIPPLE_DB`) | Amazon DynamoDB single-table **`RippleStateTable`** (`PAY_PER_REQUEST`, `RetainExceptOnCreate`) | Primary key `id = sha256(sub)` (or `sha256("local-demo")`); `revision` attribute (`N`); `payload` (`B`, zlib-compressed JSON capped at `390,000` bytes under DynamoDB’s 400 KB item limit). |
| **Step Functions `.waitForTaskToken` Gate Tokens** | Row `id = "TASK#<gate>"` in `.ripple/ripple.sqlite3` | Single-table item `id = "TASK#<gate>"` in **`RippleStateTable`** | Stores `{organiserKey, taskToken}` compressed; deleted atomically upon `SendTaskSuccess` or `SendTaskFailure`. |
| **Uploaded Documents (PDF/PNG/JPEG)** | `.ripple/documents/<uuid>` | Amazon S3 bucket **`Documents`** at `<organiserKey>/documents/<uuid>` | AES-256 encrypted, all public access blocked, TLS enforced (`aws:SecureTransport`), max `3 MiB` per file, max `32` files. |
| **Exported Seating & Shuttle Manifests** | `.ripple/manifests/manifest-v<V>-<plan>.json` | Amazon S3 bucket **`Documents`** at `<organiserKey>/manifests/manifest-v<V>-<plan>.json` | Downloadable as JSON or on-the-fly CSV via `GET /api/manifests/{id}?format=csv`. |
| **Browser Auth Session** | None (no login required locally) | Browser `sessionStorage` key `ripple.<pool>.<clientId>` | Stores Cognito `access`, `refresh`, and `expires` in `sessionStorage` only (cleared when tab closes or on sign-out). |
| **Private Fields Never Exposed by API** | Stripped in `present()` | Stripped in `present()` | `_links` (SHA-256 digests of vendor tokens), `_pass_secret` (HMAC key), `_pass_revocations` (per-guest nonces), `_archive`, and `_joined` never leave the backend. |

---

## 6. Authentication & Authorization

Ripple enforces strict separation between **Organisers**, **Vendors**, and **Guests**:

### 1. Organiser Authentication & Authorization
- **AWS Mode:**
  - Frontend ([auth.ts](file:///c:/Users/suday/OneDrive/Desktop/Ripple/Ripple/frontend/lib/auth.ts), [Login.tsx](file:///c:/Users/suday/OneDrive/Desktop/Ripple/Ripple/frontend/components/Login.tsx)) authenticates directly against **Amazon Cognito** (`USER_PASSWORD_AUTH` & `REFRESH_TOKEN_AUTH`, admin-created users only, 12+ char mixed-case/number/symbol password policy, `NEW_PASSWORD_REQUIRED` challenge flow, token revocation on sign-out).
  - Every organiser API request sends `Authorization: Bearer <access_token>`.
  - **API Gateway HTTP API** validates the Cognito JWT signature, issuer, and audience before invoking Lambda.
  - `backend/main.py` (`organiser()`) reads the trusted JWT `claims["sub"]` and `claims["token_use"] == "access"` **only** from `request.scope["aws.event"]["requestContext"]["authorizer"]`—**never** trusting client headers like `x-user-id`. Each Cognito `sub` maps to an isolated workspace (`sha256(sub)`).
- **Local Mode:**
  - Bypasses Cognito and scopes all requests to `sha256("local-demo")` on `127.0.0.1` (`isCloud === false` when no `NEXT_PUBLIC_*` variables are set).

### 2. Vendor Portal Authorization (`/api/portal/{token}`)
- Marked `Authorizer: NONE` in API Gateway so vendors don’t need a Cognito account.
- **Token Format:** `<64-hex organiserKey>.<43-char URL-safe random secret>` (256 bits of entropy).
- **Zero-Plaintext Storage:** Only `sha256(token)` is saved under `state["_links"][stakeholder_id]`. Verification uses constant-time `secrets.compare_digest`.
- **Automatic Expiry & Limits:** Links expire **8 hours after the scheduled event start**, update when the event moves (without ever reviving expired links), are revoked on demand (`DELETE /api/links/{id}`) or when a custom node is removed, and cap replies at `20` per version.
- **Log Redaction:** Uvicorn and Mangum access loggers filter out `/api/portal/` paths so bearer tokens are never written to logs.

### 3. Guest Mobile Pass Authorization (`/api/pass/{guest_id}`)
- **Local Mode:** Works directly with `/pass?guestId=G001` for fast offline testing.
- **AWS Mode:** Guest pass endpoints (`GET /api/pass/{guest_id}`, `POST /api/pass/{guest_id}/checkin`) accept `Authorizer: NONE` on API Gateway and require `Authorization: RipplePass <token>` (or an organiser JWT).
  - Tokens are **HMAC-SHA256 signed** (`<key>.<expiry_epoch>.<hmac_signature>`) using the workspace’s private `_pass_secret` and verified in constant time via `hmac.compare_digest` in `portal.read_guest`—requiring **zero DynamoDB scans**.
  - Rotating a pass (`DELETE /api/guest-links/{guest_id}`) or retiring a guest ID rotates a per-guest nonce in `_pass_revocations`, immediately invalidating old QR codes.

### 4. HTTP Security Headers
- Backend middleware sets `Referrer-Policy: no-referrer`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and `Cache-Control: private, no-store` on all `/api/*` responses. Amplify Hosting mirrors the same frame/referrer/content-type headers.

---

## 7. API Reference Summary

| Method & Route | Auth | Purpose |
| --- | --- | --- |
| `GET /api/state` · `GET /api/event` | Organiser | Returns current state, health pills, `ml_risk`, manifests, and weather (supports `?since=<rev>` lightweight polling). |
| `POST /api/event` | Organiser | Saves Event Builder changes, enforces DAG acyclicity, and creates a new version. |
| `POST /api/disrupt` · `POST /api/analyze` | Organiser | Runs impact graph, ML risk, deterministic solver, and Strands council (supports `?stream=true` NDJSON locally). |
| `POST /api/incident` | Organiser | Parses natural-language incident text into bounded entities and runs the recovery council. |
| `DELETE /api/analysis?revision=N` | Organiser | Dismisses pending report and cancels any waiting Step Functions `.waitForTaskToken` gate. |
| `POST /api/approve/{plan_id}` · `POST /api/approve` | Organiser | Re-validates constraints, commits new version via CAS, exports manifest, resumes Step Functions, and notifies SNS. |
| `POST /api/restore` | Organiser | Validates/executes version rollback while keeping check-ins, assistance alerts, temperature, and remaining budget. |
| `POST /api/stakeholders` | Organiser | Adds a team member to an arrangement. |
| `POST /api/links/{id}` · `DELETE /api/links/{id}` | Organiser | Issues/rotates or revokes a scoped vendor portal token. |
| `GET /api/portal/{token}` · `POST /api/portal/{token}` | Vendor Token | Reads scoped vendor assignment or submits `accepted` / `assistance` / `issue`. |
| `POST /api/guest-links/{id}` · `DELETE /api/guest-links/{id}` | Organiser | Mints or rotates an HMAC-signed guest pass link/QR. |
| `GET /api/pass/{id}` · `POST /api/pass/{id}/checkin` | Organiser or `RipplePass` | Reads live mobile pass or records arrival / assistance request (`POST` is idempotent for duplicate taps). |
| `POST /api/weather` | Organiser | Refreshes live Udaipur forecast from Open-Meteo and sends SNS weather alert if hazardous. |
| `POST /api/documents` · `GET /api/documents/{id}` | Organiser | Uploads or downloads private PDF/PNG/JPEG attachments (`<= 3 MiB`). |
| `GET /api/manifests/{id}?format=json\|csv` | Organiser | Downloads an exported seating & shuttle manifest in JSON or CSV format. |

---

## 8. Run Locally, Deploy to AWS & Verify

### Run Locally (`APP_MODE=local`)
Requires Python 3.11+ (3.12 recommended) and Node.js 22+:

```powershell
# Windows (remove old SQLite file first if resetting to a fresh 300-guest seed)
Remove-Item -ErrorAction SilentlyContinue .ripple\ripple.sqlite3
python run.py
```

```sh
# macOS / Linux
python3 run.py
```

Open **http://127.0.0.1:3000** (or **http://127.0.0.1:3000/pass?guestId=G001** for the standalone guest pass). Use `--port 3100` if port 3000 is busy, or `--rebuild` after editing `frontend/`.

### Deploy to AWS (`ap-south-1`, `APP_MODE=aws`)
```sh
sam validate --lint --region ap-south-1
sam build
sam deploy --guided --region ap-south-1 --capabilities CAPABILITY_IAM
python scripts/deploy_web.py --stack <your-stack-name> --region ap-south-1 --deploy
```
See [docs/AWS.md](file:///c:/Users/suday/OneDrive/Desktop/Ripple/Ripple/docs/AWS.md) for Cognito user creation, Amplify Git hosting (`amplify.yml`), and the 2:45 AWS Console demo walkthrough.

### Run Automated Verification
```powershell
# Backend tests (97 pytest cases)
.venv\Scripts\python.exe -m pytest -v backend/tests

# Frontend tests, lint, typecheck, and static export build
npm --prefix frontend test
npm --prefix frontend run lint
npm --prefix frontend run typecheck
npm --prefix frontend run build
```

### Additional Documentation
- [docs/ALGORITHMS.md](file:///c:/Users/suday/OneDrive/Desktop/Ripple/Ripple/docs/ALGORITHMS.md) — Critical-path float scheduling, BFS shortest-path impact trace, and Unicode prefix Trie search.
- [docs/ENGINE.md](file:///c:/Users/suday/OneDrive/Desktop/Ripple/Ripple/docs/ENGINE.md) — Solver rules, repair round, and assumptions.
- [docs/API.md](file:///c:/Users/suday/OneDrive/Desktop/Ripple/Ripple/docs/API.md) — Detailed API payload examples.
- [docs/AWS.md](file:///c:/Users/suday/OneDrive/Desktop/Ripple/Ripple/docs/AWS.md) — AWS SAM deployment and live Console verification.
- [docs/DEMO.md](file:///c:/Users/suday/OneDrive/Desktop/Ripple/Ripple/docs/DEMO.md) — Timed 2:45 hackathon demo script.
- [docs/CREDITS.md](file:///c:/Users/suday/OneDrive/Desktop/Ripple/Ripple/docs/CREDITS.md) — AI tooling disclosure and third-party licences.
