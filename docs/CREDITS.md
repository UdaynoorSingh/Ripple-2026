# Credits & AI Tooling Disclosure

Ripple was built and upgraded for **AWS × WeMakeDevs Winter Hacks (Dec 17–20, 2026)** by **Team_Forge (TNHD25)**. All guest names, train legs, pricing, and event schedules in the 300-guest Udaipur winter wedding dataset are synthetic sample data.

## AI Tools Disclosure
- **Google Antigravity (Gemini 4 Hydrogen)** assisted with upgrading the 300-guest winter wedding dataset, deterministic constraint solver (`backend/engine.py`), AWS Strands Agents SDK integration (`backend/agent.py`), Step Functions `.waitForTaskToken` SAM infrastructure (`template.yaml`), Next.js UI upgrades, and automated test verification.
- **OpenAI Codex & OpenAI image generation** assisted with the original Ripple scaffold and the artistic Udaipur panorama (`frontend/public/udaipur.webp`).
- **OpenAI Codex** also assisted with the risk estimates, incident parser, Strands council, recovery comparison, guest passes, approval and restore checks, performance improvements, testing and documentation.
- **QR tools** include `qrcode.react` for SVG encoding and `jsqr` for independent decoding tests. See [third-party notices](THIRD-PARTY-NOTICES.txt).

## Frameworks, SDKs & Data Sources
- **Backend:** FastAPI, Pydantic, Uvicorn, Mangum, NetworkX, Boto3, HTTPX, AWS Strands Agents SDK (`strands-agents`), pytest.
- **Frontend:** Next.js, React, TypeScript, Tailwind CSS, Lucide React, `@xyflow/react`, AWS SDK for JavaScript (`@aws-sdk/client-cognito-identity-provider`), Fontsource DM Sans & Newsreader.
- **Weather Data:** Live weather forecasts from [Open-Meteo](https://open-meteo.com/) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
