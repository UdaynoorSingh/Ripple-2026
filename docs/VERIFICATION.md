# Verification

These checks ran on the prepared project in the development environment. Use the commands in the [README](../README.md) to repeat them.

| Status | Check | Evidence and limits |
| --- | --- | --- |
| Passed | Python tests | 51 passed using isolated SQLite databases and mocked service clients. Two deprecation warnings originated in the Starlette test client and Mangum. |
| Passed | Production web build | The local Next.js export and TypeScript check succeeded. The production npm dependency audit reported no known vulnerabilities at build time. |
| Passed | Organiser and vendor browser flow | Chromium tested simulation isolation, rain propagation, blocked approval, preference sorting, approval, persistent links, acknowledgement, vendor issue replanning, revocation, version restore, custom nodes, documents, invitations, mobile navigation and a fog report. |
| Passed | Live forecast | The weather endpoint fetched and summarised the event window for Udaipur, Rajasthan from Open-Meteo. Live data changes. |
| Passed | Local startup | A fresh extraction created its own Python 3.12 environment, installed packages, started the API and served the bundled web app. |
| Passed | Infrastructure packaging | AWS SAM lint and build succeeded for the API and planner. Synthetic events exercised the packaged Lambda handlers, state machine tasks and SDK requests against local AWS stubs. |
| Passed with mocks | Cloud web build | A separate export used test identifiers. Chromium exercised Cognito sign-in, temporary password change, session reload, sign-out and bearer-link access with simulated responses. |
| Pending | Live AWS deployment | No account was connected. No CloudFormation deployment, paid model call or message delivery took place. Use [AWS.md](AWS.md) for the live checks. |
| Pending | Public submission | The source archive, setup notes and demo script are prepared. A public repository and YouTube recording have not been published. |
