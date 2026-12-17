# Ripple

**One change. Every consequence handled.**

An event organiser has three hours before a 500-guest winter wedding in Udaipur. Heavy rain makes the lawn unusable, and the indoor hall seats 350. Ripple follows the event’s dependencies, compares alternatives, blocks infeasible plans and keeps each vendor’s original link up to date.

![Ripple wedding dashboard](docs/overview.webp)

## Run on your computer

1. Extract the entire Ripple folder and open a terminal inside it.
2. Use Python 3.12 with the standard venv and pip modules. The downloadable copy includes a built frontend. A fresh Git checkout also needs Node.js 22 or 24 and npm.
3. Run the appropriate command. The launcher creates a private .venv and installs dependencies on first use. You’ll need internet access for that installation.

| System | Command |
| --- | --- |
| Windows | `py -3.12 run.py` |
| macOS or Linux | `python3 run.py` |

Once the server starts, open **http://127.0.0.1:3000**. Stop with Ctrl+C. Use `--port 3100` if 3000 is busy, or `--rebuild` after editing the frontend. On a machine with Python 3.12 available as `python`, `python run.py` also works.

The local workspace uses one sample organiser, SQLite and a deterministic venue catalogue. No AWS login is required. Keep local mode private and use sample data. The optional forecast refresh sends a city and coordinates to Open-Meteo. AWS deployment uses separate storage and a Cognito sign-in. [Follow the AWS guide](docs/AWS.md) to deploy and verify the live integrations.

## Try the wedding demo

| Progress | What to do and what to expect |
| --- | --- |
| 1. Understand the event | Open **Ripple graph**. Select **Seating** to inspect the guest and accessibility dependencies. |
| 2. Rehearse | Choose **Simulate** and **Heavy rainfall**. Two critical and eleven adjustment nodes appear. The approved plan stays unchanged. |
| 3. Report the disruption | Choose **Use as a report** and **Analyse impact**. Open the comparison. |
| 4. Verify the constraint | Review **Indoor relocation**. Capacity fails because 500 guests need seats and only 350 are available. Approval is disabled. |
| 5. Recover | Sort by **Minimum cost**. Review **Split venues** and confirm approval. The first recovery uses ₹25,000 of the ₹60,000 reserve. |
| 6. Coordinate | In **Stakeholders**, select Catering, create a private link, open it and accept the change. Return and refresh to see the response. Try **Report issue** to trigger a fresh assessment. |
| 7. Check history | In **Timeline**, compare versions. A restore revalidates the old plan and creates a new version. It preserves prior spending. |

The sidebar’s **Demo guide** tracks the main steps as you work. See the [demo script and submission notes](docs/DEMO.md).

## What is included

| Area | Implementation |
| --- | --- |
| Frontend | Next.js, TypeScript, Tailwind CSS, React Flow and self-hosted fonts. View the [components](frontend/components/) or [application entry point](frontend/app/page.tsx). |
| Impact and recovery | Python, NetworkX, a constrained offer catalogue, deterministic validation and optional Amazon Bedrock Converse. See [engine rules and assumptions](docs/ENGINE.md). |
| API and memory | FastAPI on Uvicorn locally or Mangum on AWS Lambda. SQLite or DynamoDB with revision checks, history and scoped vendor links. See [API examples](docs/API.md). |
| Weather and documents | Sample storm for rehearsal, live event-window forecasts from Open-Meteo, PDF/PNG/JPEG attachments on local disk or private S3. |
| AWS | [SAM template](template.yaml), [Amplify build](amplify.yml), [deployment helper](scripts/deploy_web.py) and [deployment instructions](docs/AWS.md). |

Event times use IST. Each organiser works on one editable event with one active disruption. You can change the venue, date, headcount, budget, teams and resources, and add arrangements and dependencies. Vendor links are bearer credentials. Send them only to their intended recipients. Existing links keep working across approvals, expire eight hours after the event starts and can be revoked. Link creation does not automatically send an email or WhatsApp message.

The sample wedding, assignments, recovery prices and availability assumptions are illustrative. Real-world bookings and safety decisions require human confirmation. [Read the known limits](docs/ENGINE.md#assumptions-and-limits).

## Develop and verify

With a Python virtual environment active, install the backend packages and run the tests from the repository root.

```sh
python -m pip install -r backend/requirements-dev.txt
python -m pytest -q backend/tests
npm --prefix frontend ci
npm --prefix frontend run typecheck
npm --prefix frontend run build
```

For frontend hot reload, run the API and Next.js in separate terminals.

```sh
python -m uvicorn main:app --app-dir backend --port 9000 --reload --no-access-log
npm --prefix frontend run dev
```

The development server proxies /api to port 9000. Avoid setting any NEXT_PUBLIC_* variables in local mode. Local records and uploads are kept under .ripple/ by default. Point RIPPLE_DB at a new SQLite filename in a fresh directory to rehearse a clean event without overwriting earlier work.

For the optional browser smoke test, use a local frontend build and Chromium. The test starts a temporary database and independent server.

```sh
python -m pip install playwright
python -m playwright install chromium
python scripts/test_browser.py
```

Further checks and deployment limitations are recorded in [verification notes](docs/VERIFICATION.md). Read [credits and licences](docs/CREDITS.md) before publishing a repository.
