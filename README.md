# Ripple

**One change. Every consequence handled.**

Built by **Team_Forge (TNHD25)** for **AWS × WeMakeDevs Winter Hacks (Dec 17–20, 2026)**.

Ripple is a zero-onboarding **Winter Event Disruption & Recovery Orchestrator** for a **300-guest North Indian winter wedding in Udaipur**. Dense winter fog delays *Shatabdi 12013*, sudden cold waves drop outdoor lawn temperatures below 8°C (e.g. 5°C), or +25 late VIP RSVPs arrive—triggering cascading failures across heated indoor seating, elderly/wheelchair exit access, 12-seat shuttle waves, and catering prep.

![Ripple wedding dashboard](docs/overview.webp)

## Architecture

```
+---------------------------+        HTTPS / JWT        +-----------------------------------+
|  Next.js Static Frontend  | ------------------------> |  Amazon API Gateway (HTTP API v2) |
|  (Amplify / Local Static) |                           +-----------------------------------+
|  - Top Health Strip       |                                             |
|  - 1-Click Winter Triggers|                                             v
|  - Ripple DAG & Timeline  |                           +-----------------------------------+
|  - Strands Trace & Diffs  |                           |    AWS Lambda (main.handler)      |
|  - Live Guest Mobile Pass |                           |    FastAPI + Mangum + Strands SDK |
+---------------------------+                           +-----------------------------------+
                                                            |          |           |       |
                   +----------------------------------------+          |           |       +------------------+
                   |                                                   |           |                          |
                   v                                                   v           v                          v
+-------------------------------------+              +-------------------+  +-------------+    +-------------------------+
| Deterministic Solver (engine.py)    |              | Amazon Bedrock +  |  | Amazon SNS  |    | Amazon DynamoDB         |
| <200ms Hard-Constraint Verification |              | Strands Agent     |  | Targeted    |    | RippleStateTable        |
| - Elderly/Wheelchair Indoor <8°C    |              | - fetch_event...  |  | Alerts      |    | ConditionExpression CAS |
| - Rival exclude_pairs               |              | - solve_const...  |  +-------------+    +-------------------------+
| - 12-seat shuttles + 20m fog buffer |              | - draft_packets   |                                    |
+-------------------------------------+              +-------------------+                                    v
                                                                       |                         +-------------------------+
                                                                       +-----------------------> | AWS Step Functions        |
                                                                       |   StartExecution &      | RippleApprovalFlow        |
                                                                       |   SendTaskSuccess       | (.waitForTaskToken Gate)  |
                                                                       +-----------------------> +-------------------------+
                                                                                                              |
                                                                                                              v
                                                                                                 +-------------------------+
                                                                                                 | Amazon S3               |
                                                                                                 | Manifests & Documents   |
                                                                                                 +-------------------------+
```

## Run locally (`APP_MODE=local`)

1. Ensure Python 3.11+ (3.12 recommended) and Node.js 22+ are installed.
2. From the repository root:

```powershell
# Windows
python run.py
```

```sh
# macOS / Linux
python3 run.py
```

Open **http://127.0.0.1:3000** once the server starts. Local mode uses SQLite CAS persistence (`.ripple/ripple.sqlite3`), deterministic Strands local triage, and simulated/Open-Meteo weather with zero AWS credentials required.

## Deploy to AWS (`ap-south-1`, `APP_MODE=aws`)

```sh
sam validate --lint
sam build
sam deploy --guided --region ap-south-1 --capabilities CAPABILITY_IAM
```

See [docs/AWS.md](docs/AWS.md) for the full deployment walkthrough, Amplify Hosting setup, and 2:45 live AWS Console demo script.

## 2:45 Hackathon Demo Script

| Time | Action in Ripple | What to Highlight / Live AWS Proof |
| --- | --- | --- |
| `0:00–0:25` | Open **Overview** | Top Health Strip (**Seating & Heaters**, **Guest Arrivals**, **Catering & Shuttles**), 300-guest Udaipur seed, Hall-A/B (300 indoor heated) + Lawns, and `Dadi Maa (G001)` on `Lawn-A`. |
| `0:25–0:55` | Click **`Simulate Cold Wave (Temp → 5°C)`** | Ripple graph turns Red/Amber. Strands Agent runs 3 tools (`fetch_event_state` → `solve_constraints` → `draft_stakeholder_packets`). Solver finishes in <20ms with 0 violations, keeping 180 indoor guests untouched (minimal churn). |
| `0:55–1:25` | Review **Before vs. After Diffs** & click **`Approve & Broadcast via SNS`** | DynamoDB conditional write (`ConditionExpression`), Step Functions `SendTaskSuccess` resuming `.waitForTaskToken`, S3 manifest export, and SNS targeted alerts. Graph turns **Green** (`Resolved`). |
| `1:25–1:55` | Open **Stakeholders → Live Guest QR Pass (`G001`)** | Dadi Maa's pass now shows **`Indoor Heated`**, near-exit table in `Hall-A`, and updated alert reason. Tap **"I've Landed"** or **"Need Assistance"** and watch the organizer **Guest Arrivals** health pill update live. |
| `1:55–2:20` | Click **`Simulate +25 VIP RSVPs`** or **`Simulate Fog Delay (Train +115m)`** | Show `Squeeze into Hall-A & Hall-B Only` **Blocked** by deterministic Capacity check (325 > 300), and 12-seat shuttle limits + 20-min fog buffer shifting *Baraat → Varmala → Dinner*. |
| `2:20–2:45` | Open **AWS Console (`ap-south-1`)** | Show live **Step Functions** `RippleApprovalFlow` execution history (`.waitForTaskToken` → `SendTaskSuccess`), **DynamoDB** `RippleStateTable` revision & `TASK#` state, **S3** exported manifest JSON, and **CloudWatch Logs**. |

## Verify locally

```sh
# Backend pytest suite
.venv\Scripts\python.exe -m pytest -q backend/tests

# Frontend typecheck & static export build
npm --prefix frontend run typecheck
npm --prefix frontend run build
```

See [docs/CREDITS.md](docs/CREDITS.md) for AI tooling disclosure and open-source notices.
