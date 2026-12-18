# Ripple

**One change. Every consequence handled.**

Built by **Team_Forge (TNHD25)** for **AWS × WeMakeDevs Winter Hacks (Dec 17–20, 2026)**.

Ripple is a zero-onboarding **Winter Event Disruption & Recovery Orchestrator** for a **300-guest North Indian winter wedding in Udaipur**. Dense winter fog delays *Shatabdi 12013*, sudden cold waves drop outdoor lawn temperatures below 8°C (e.g. 5°C), or +25 late VIP RSVPs arrive—triggering cascading failures across heated indoor seating, elderly/wheelchair exit access, 12-seat shuttle waves, and catering prep.

![Ripple wedding dashboard](docs/overview.webp)

## Recovery council

Enter **caterer van stuck 40 min, 15 early guests** on Overview. Review the extracted timing, compare **Minimum-Churn** with **Zero-Cold-Risk**, and inspect affected guests’ English and Hindi messages. Confirming a plan updates passes and team assignments. The offline model uses illustrative coefficients and explicitly labels its fallback data.

For a quick demonstration, select **Cold wave 5°C**. A fresh 300-guest wedding has 120 people outside. One plan moves the 23 priority guests for ₹8,300. The other moves all 120 for ₹18,000. The **Council activity** section shows four local AWS Strands SDK tool runs. Closing this preview keeps any existing incident in place.

Select **Use this report** to save a pending decision. Only the organiser’s final approval applies the plan. Open **Guest Arrivals** to view the updated pass for G003, request assistance and check in separately.

## Follow a delay through the event

Open **Timeline**, select dinner and try **60m**. The wedding has a 30-minute gap before departure, so guests leave 30 minutes later and the event finishes at 22:15 IST. Switch between the approved schedule and the test to compare. **Preview recovery** runs the planner without saving.

In **Ripple graph**, select **Trace impact** to follow the shortest chain of dependencies. Press **Ctrl+K** or **⌘K** and search for **mee iy** to open the pass for G003. On a phone, tap the search icon.

[Algorithms and examples](docs/ALGORITHMS.md) · [Progress and test results](docs/VERIFICATION.md) · [API](docs/API.md) · [Solver and model](docs/ENGINE.md) · [Demo](docs/DEMO.md)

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
| <200ms Hard-Constraint Verification |              | Strands council   |  | Approval    |    | RippleStateTable        |
| - Elderly/Wheelchair Indoor <8°C    |              | - Forecaster      |  | Notices      |    | ConditionExpression CAS |
| - Rival exclude_pairs               |              | - Optimizer       |  +-------------+    +-------------------------+
| - 12-seat shuttles + 20m fog buffer |              | - Comms           |                                    |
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

1. Ensure Python 3.11+ (3.12 recommended) and Node.js 22.13+ are installed. The test suite was run with Node.js 24.
2. From the repository root:

```powershell
# Windows
py run.py --rebuild
```

```sh
# macOS / Linux
python3 run.py
```

Open **http://127.0.0.1:3000** once the server starts. Local mode uses SQLite CAS persistence (`.ripple/ripple.sqlite3`), deterministic council tools, and simulated/Open-Meteo weather with zero AWS credentials required.

## Deploy to AWS (`ap-south-1`, `APP_MODE=aws`)

```sh
sam validate --lint
sam build
sam deploy --guided --region ap-south-1 --capabilities CAPABILITY_IAM
```

See [docs/AWS.md](docs/AWS.md) for the full deployment walkthrough, Amplify Hosting setup, and 2:45 live AWS Console demo script.

See the [timed demo guide](docs/DEMO.md). Local guest IDs work on this computer with synthetic data. The cloud app issues a signed, expiring link per guest. Keep QR codes and private links out of public recordings.

## Verify locally

```sh
# Backend pytest suite
.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
.venv\Scripts\python.exe -m pytest -q backend/tests

# Frontend typecheck & static export build
npm --prefix frontend ci
npm --prefix frontend test
npm --prefix frontend run lint
npm --prefix frontend run typecheck
npm --prefix frontend run build
```

See [docs/CREDITS.md](docs/CREDITS.md) for AI tooling disclosure and open-source notices.
