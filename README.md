# WinterRoute AI

Winter logistics decision support for dispatchers at small fleets and regional transport operators. Built for AWS Winter Hacks 2026.

## Problem

Winter fog and poor visibility can delay festive deliveries just as shipment demand peaks. Small dispatch teams need to decide which roads, departure times and vehicle assignments still make sense when visibility changes, deadlines are tight and weather coverage is incomplete.

## Solution

WinterRoute AI shows where a Delhi–Ambala delivery plan is exposed to poor visibility, estimates segment delays and compares feasible alternatives. The demo uses one hub, three simulated vehicles and eight simulated shipments. A dispatcher reviews the proposed changes before they become the active plan.

## Features

- **Route intelligence.** Compare two captured OSRM car routes, inspect road segments and forecast risk, and compare departure windows with waiting shown separately from driving.
- **Weather history.** Explore NOAA observations across five December–February winters, with station coverage, local-hour patterns and a separate map layer for historical low visibility and reported fog.
- **Dispatch planning.** Edit fleet capacity, availability, shipment weights and deadlines in a session. OR-Tools CP-SAT evaluates eligible route and departure choices and explains unassigned shipments.
- **Simulation and comparison.** Replay available historical observations or simulate a named disruption. Compare conventional and optimized plans on the same inputs, with estimated delivery counts, lateness, utilization, time, distance and exposure.
- **Reviewed replanning.** Inspect affected shipments and vehicles, lock dispatched trips and approve or reject a revision. Stale proposals require regeneration.

## Technology and architecture

| Layer | Stack |
| --- | --- |
| Workbench | React, Vite, Tailwind CSS, Leaflet, Recharts |
| API | AWS SAM CLI, Python 3.12 Lambda runtime, Pydantic, HTTPX, Boto3 |
| Planning and data preparation | Google OR-Tools CP-SAT, Pandas, NumPy |
| Persistence | DynamoDB Local |
| Data | FOSSGIS OSRM and OpenStreetMap, Open-Meteo, NOAA NCEI GHCNh |
| Testing | Pytest, Playwright Chromium, Docker and SAM Local |

```mermaid
flowchart LR
    Browser[React workbench] --> Vite[Vite loopback proxy]
    Vite --> SAM[SAM local API Gateway emulation]
    SAM --> Lambda[Python Lambda and OR-Tools CP-SAT]
    Lambda --> DB[(DynamoDB Local)]
    NOAA[NOAA station observations] --> Prep[Historical preparation]
    Prep --> Publisher[Snapshot publisher]
    OSRM[FOSSGIS OSRM] --> Publisher
    Weather[Open-Meteo forecasts] --> Publisher
    Publisher --> DB
    Browser -. optional map tiles .-> OSM[OpenStreetMap]
```

## AWS integration and deployment status

The local demo invokes Python Lambda in an AWS SAM runtime container and reads and writes DynamoDB Local over a shared Docker network. The browser reaches that API through Vite.

The demonstrated application runs locally using AWS SAM CLI, Python Lambda and DynamoDB Local. See the [submission packet](docs/submission.md) for the demonstration and final verification checklist.

## Run locally

Use Python 3.12, native Docker Engine and Compose, AWS SAM CLI and native Linux Node.js 24. Use three terminals from the repository root. The first dependency and container builds need network access. Local operation needs no AWS credentials.

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
export NVM_DIR="$HOME/.nvm"
source "$NVM_DIR/nvm.sh" && nvm use 24
npm --prefix frontend ci
```

In terminal 1, initialize the persistent local table and build the Lambda. Rebuild and restart SAM after backend edits.

```bash
docker compose up -d dynamodb
PYTHONPATH=backend .venv/bin/python scripts/init_db.py
scripts/sam-local validate --lint
scripts/sam-local build --use-container
scripts/sam-local local start-api --port 3004 --warm-containers EAGER
```

In terminal 2, run the frontend and open the [control center](http://127.0.0.1:5173/?session=demo). The [status page](http://127.0.0.1:5173/?session=demo#status) reports Lambda and database health. Set `VITE_MAP_TILES_URL=off` before launching Vite to use geometry-only maps.

```bash
export NVM_DIR="$HOME/.nvm"
source "$NVM_DIR/nvm.sh" && nvm use 24
SAM_API_ORIGIN=http://127.0.0.1:3004 npm --prefix frontend run dev
```

A new table starts empty. In terminal 3, use the [data runbook](docs/data-integration.md) to obtain the NOAA station-year PSV files and station list. The sample roster is tracked. Raw observations, prepared snapshots and provider captures are generated locally.

```bash
.venv/bin/python scripts/prepare_history.py
PYTHONPATH=backend .venv/bin/python scripts/publish_corridor.py --live
.venv/bin/python scripts/verify_corridor.py --base-url http://127.0.0.1:3004 --require-forecast
```

If the existing volume already has a prepared snapshot, the workbench can read it directly. For a clean table with a genuine saved OSRM response and prepared NOAA history, the data runbook describes capture-only publication. Expired weather leaves live ETAs incomplete and can block live proposals. Route geometry, historical views and explicitly hypothetical simulations remain available.

Try **Route intelligence**, then **Historical weather** and **Scenarios → Hypothetical → Primary route disruption**. Inspect the assignments and reasons, then open **Analytics**. With a usable forecast, use **Replanning** to create, review and decide on a live proposal. Open a new `?session=` value for an isolated local exercise.

Run `.venv/bin/python -m pytest -q` for the backend, `npm --prefix frontend run build` for the frontend, and `SAM_API_ORIGIN=http://127.0.0.1:3004 npm --prefix frontend run test:browser` for Chromium. Install Chromium once with `(cd frontend && npx playwright install chromium --only-shell)`. The [verification guide](docs/mvp-verification.md) covers the separate expired-snapshot browser case and direct Lambda diagnostics.

Stop Vite and SAM with Ctrl+C, then run `docker compose down`. The named DynamoDB volume persists. See [.env.example](.env.example) for optional local settings.

## Limitations and credits

- The demo covers one corridor and one destination. OSRM uses a general car profile. Dispatchers must check truck restrictions, road closures and operational feasibility independently.
- Weather comes from model grid cells and NOAA station observations. Low visibility can have several causes. Station coverage varies by location and hour, with gaps in the corridor. Estimates are for dispatch decision support, require human review and have no field validation.
- The demo roster and hypothetical disruptions are simulated. Modeled on-time counts and travel-time estimates depend on input coverage, the speed model and solver candidates. The app can report unavailable forecasts, Unknown risk or unassigned loads.
- The local API is bound to loopback. Local session identifiers separate demo records. The demonstration is local-only and is not a production-hosted service.
- Road geometry uses OpenStreetMap contributors' data under ODbL. Weather data uses Open-Meteo under CC BY 4.0 and NOAA NCEI GHCNh observations under CC0. The [data and licensing runbook](docs/data-integration.md) records attribution, hosted-service terms and tile policy. See the [model methodology](docs/intelligence.md) and [roadmap](ROADMAP.md) for assumptions and phase status.

## License

WinterRoute AI's original software and documentation
are released under the [MIT License](LICENSE).

Copyright (c) 2026 Krish Jena.

Third-party software, datasets and external services
remain subject to their respective licenses and usage
terms.

See [Third-Party Notices and Acknowledgements](THIRD_PARTY_NOTICES.md)
for software credits, data attribution and licensing
information.
