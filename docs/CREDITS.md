# Credits

Ripple uses the project concept and winter wedding example supplied by the project owner. All personal names, responses, prices and arrangements in the demo are sample data. The venue name illustrates the scenario and implies no endorsement.

- OpenAI Codex assisted with design, implementation, tests and documentation. The Udaipur panorama is an original AI-generated illustration created with OpenAI image generation for this prototype. It is an artistic interpretation of Udaipur, not a depiction of a verified venue layout.
- The UI uses Next.js, React, TypeScript, Tailwind CSS, Lucide React icons, React Flow and AWS SDK for JavaScript. The DM Sans and Newsreader webfonts are supplied by Fontsource under the SIL Open Font License. The frontend dependency versions are in [package-lock.json](../frontend/package-lock.json). [Licence notices](THIRD-PARTY-NOTICES.txt) accompany the prebuilt frontend.
- Python components include FastAPI, Pydantic, Uvicorn, Mangum, NetworkX, Boto3 and HTTPX. Tests use pytest and optionally Playwright. See [requirements](../backend/requirements.txt) for runtime version pins. Each installed package retains its upstream licence.
- Live forecast data comes from [Open-Meteo](https://open-meteo.com/) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Ripple rounds the temperature and shows the highest hourly precipitation probability and most disruptive weather code in the event window. Geocoding uses Open-Meteo’s [GeoNames-based service](https://open-meteo.com/en/docs/geocoding-api). Check usage terms before commercial use. The labelled sample forecast is fictional.
- AWS is the target deployment platform. The sample project is independent of AWS and the hackathon organisers.
