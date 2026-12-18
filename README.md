# WinterRoute AI

Local-first winter logistics decision support for AWS Winter Hacks 2026. The React control center connects through Vite and AWS SAM to Python Lambda and DynamoDB Local. It includes route and historical maps, editable local logistics, planning, scenario simulation, and reviewed replanning. The Phase 2 API serves Delhi–Ambala route geometry, segments, forecast snapshots, NOAA coverage and simulated logistics. See [data integration](docs/data-integration.md) for preparation and verification.

## Setup

Run commands from the repository root in Ubuntu under WSL 2. Use Python 3.12 with venv, native Docker Engine with Compose, AWS SAM CLI, NVM and Linux Node 24. See [AGENTS.md](AGENTS.md) for the verified tool versions. Docker must be running and accessible to your Linux user. The first build needs internet access for package registries and public container images. No AWS account configuration is needed for this workflow.

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pip check
export NVM_DIR="$HOME/.nvm"
source "$NVM_DIR/nvm.sh" && nvm use 24
npm --prefix frontend ci
```

The development file includes the pinned Lambda dependencies and adds the test runner. OR-Tools CP-SAT uses Pandas and NumPy at runtime, so the same versions also support future offline preparation. Do not add data preparation jobs to the request path. Leaflet and Recharts are installed for later integration and are absent from the status page bundle.

For non-interactive npm commands, initialize NVM in the same shell. For example:

```bash
bash -c 'export NVM_DIR="$HOME/.nvm"; source "$NVM_DIR/nvm.sh" && nvm use 24 && npm --prefix frontend run build'
```

## Start the application

For the Phase 4 workbench, use port 3004 and the [Phase 4 runbook](docs/ui-integration.md). The earlier standalone smoke tests below use port 3000.

In terminal 1, start the database, initialize the table and build the local backend. Validation and builds use a local-only wrapper around SAM. Rebuild and restart SAM after backend or template edits. The initializer is idempotent. DynamoDB Local retains data on the project volume.

```bash
docker compose up -d dynamodb
PYTHONPATH=backend .venv/bin/python scripts/init_db.py
scripts/sam-local validate
scripts/sam-local validate --lint
scripts/sam-local build --use-container
scripts/sam-local local start-api
```

In terminal 2, initialize native Node and start Vite.

```bash
export NVM_DIR="$HOME/.nvm"
source "$NVM_DIR/nvm.sh" && nvm use 24
npm --prefix frontend run dev
```

Open [the local status page](http://127.0.0.1:5173). Vite proxies `/api/health` to [SAM /health](http://127.0.0.1:3000/health). The first call can take longer while Docker pulls the runtime. If the browser times out during startup, wait for SAM and click **Retry**. A successful check shows **Backend connected**, the runtime, database and time returned by the backend. The display reflects the last explicit check. Use **Check again** to refresh it.

The defaults require no environment file. See [.env.example](.env.example) for optional Vite settings in `frontend/.env.local`. The host database address is `127.0.0.1:8000`. Inside SAM the endpoint is `http://dynamodb:8000`, configured via the SAM parameter `LocalDatabaseEndpoint`. Both SAM commands use `winterroute-local` from [samconfig.toml](samconfig.toml). Avoid overriding these settings with cloud addresses.

## Verify locally

Run from a third terminal with native Node 24 active. Keep DynamoDB Local running. Direct diagnostics use the built function without exposing HTTP routes.

```bash
.venv/bin/python -m pytest -q
.venv/bin/python scripts/measure_package.py
scripts/sam-local local invoke FoundationFunction -e tests/events/runtime.json
scripts/sam-local local invoke FoundationFunction -e tests/events/database.json
curl -fsS http://127.0.0.1:3000/health
curl -fsS http://127.0.0.1:5173/api/health
npm --prefix frontend run build
```

- The runtime invocation should report Python 3.12, x86_64, library versions and CP-SAT status `OPTIMAL` with x = 4, y = 1 and objective 14.
- The database invocation should report a unique probe ID, `matched: true` and `removed: true`. It uses consistent reads and conditional writes and deletes.
- Both HTTP checks should return status `ok`, environment `local`, database `reachable` and a fresh UTC timestamp. Missing database access should produce HTTP 503. The production build writes to `frontend/dist/`.

Direct diagnostic invocations use a 180-second local timeout in `samconfig.toml` for cold imports. The API keeps its 25-second default. Check the returned JSON before recording a pass because SAM can exit successfully after a local invocation times out. If a timed-out write leaves a probe in the local database, verify its exact key and stored value before cleaning up that item.

For automated browser testing, use a Linux environment with Chromium runtime libraries. From the repository root, install the test browser once and run Playwright with SAM and DynamoDB Local running. Playwright starts Vite if it is absent.

```bash
(cd frontend && npx playwright install chromium --only-shell)
npm --prefix frontend run test:browser
```

The browser test holds and releases a real request, checks the response, takes the browser offline, retries online and checks mobile layout. For a manual failure check, stop SAM with Ctrl+C while Vite stays running, press **Check again** and verify the failure message. Restart SAM and press **Retry**. No successful status is hardcoded.

## Shutdown

Stop Vite and SAM with Ctrl+C in their respective terminals. Then run:

```bash
docker compose down
```

This removes the project containers and network and retains the named DynamoDB volume. Keep backups of any records you need.

## Populate Phase 2 data

See the [provider and data setup](docs/data-integration.md) for the approved NOAA snapshot, live refresh and offline modes. After publishing a snapshot and starting SAM, run:

```bash
.venv/bin/python scripts/verify_corridor.py --require-forecast
```

Omit `--require-forecast` when verifying the offline capture.

## Later deployment

See [deployment boundaries](docs/deployment.md) and the [roadmap](ROADMAP.md). Phase 7 requires verified AWS deployment after local testing. No cloud provisioning is included in this workflow. The target is ₹0 additional expenditure, and potentially chargeable resources require explicit approval.

## Phase 3 intelligence

The [intelligence runbook](docs/intelligence.md) explains how to prepare the historical bundle, call the planning and simulation endpoints, and verify local operator approvals and replanning.
