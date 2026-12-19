# Phase 4 dispatch workbench

The frontend is a local operator workspace backed by Python Lambda. Leaflet renders actual road geometry and can display the routes, markers and risk overlays without external tiles. Recharts renders the backend's historical and performance data. The browser requests prepared snapshots through SAM. It does not call the routing or forecast providers.

## Start

From the repository root in WSL, use the existing DynamoDB Local volume and prepared data. Initialize the table if it is missing. When this backend changes, validate and build the Lambda before starting it on the designated local port.

```bash
docker compose up -d dynamodb
PYTHONPATH=backend .venv/bin/python scripts/init_db.py
scripts/sam-local validate --lint
scripts/sam-local build --use-container
scripts/sam-local local start-api --port 3004 --warm-containers EAGER --skip-pull-image
```

Run Vite in another terminal and open [the control center](http://127.0.0.1:5173).

```bash
export NVM_DIR="$HOME/.nvm"
source "$NVM_DIR/nvm.sh" && nvm use 24
SAM_API_ORIGIN=http://127.0.0.1:3004 npm --prefix frontend run dev
```

Use `/#status` for the original health diagnostic. The local dispatch session is generated in the browser. Use `?session=my-verification` for an isolated exercise. These IDs are scopes for local data and do not provide authentication. If tiles are unavailable, the map keeps the routes and shows the geometry-only view. To start without requesting tiles, set `VITE_MAP_TILES_URL=off`.

If data is missing, follow the [data integration runbook](data-integration.md). The publisher activates forecast and historical data together. The dashboard shows stale, expired and missing forecast states. It labels unassessed routes and uses a neutral map overlay for stale risk. If the route assessment request fails, geometry remains available while the operator retries the assessment. Review-required options need explicit eligibility selection when planning and acknowledgement at approval.

## Session logistics and plan integrity

- `GET /data/logistics` returns the immutable prepared roster. Its optional `planning_start` continues to accept an offset-aware timestamp.
- `GET /data/logistics?planning_session={id}` returns the editable roster, its revision and validated demand and capacity totals. This local-only route defaults to revision zero and the prepared records until the first edit.
- `PUT /data/logistics?planning_session={id}` replaces the session's bounded fleet and shipment lists. Supply `expected_revision` and the complete `vehicles` and `shipments` arrays. The hub, destination and geographic scope remain fixed. Required integer capacities and weights must be positive and within the supported planning bounds. IDs must be distinct and shipment priorities must be supported. Times are minutes relative to planning start. Use `delivery_target_min` for the soft target and optionally `delivery_deadline_min` for a mandatory deadline. Clear the mandatory deadline by omitting it or sending `null` in the replacement row.
- The ETA, options and simulation inputs can carry the same optional `planning_session`. Their fleet-dependent calculations consume the effective roster. ETA travel time itself uses road and forecast data. Simulations remain read-only and clearly labelled.
- A proposal freezes the logistics inputs used to compute it. A logistics edit preserves prior approved records. Replanning can be triggered by a revised roster or changed restrictions as well as a newer forecast. A transaction checks the current snapshot, plan and logistics revisions when approving. A stale proposal returns HTTP 409 and must be regenerated.
- Lock one assigned shipment to preserve the whole dispatched trip. A roster write checks the plan revision in the same transaction and rejects vehicle or shipment changes on a locked trip. Locking an already edited roster requires replanning and approval first. Replanning flags elapsed departures and changed commitments in the previous schedule.
- All session reads and state-changing operations are local-only. State-changing requests require `Content-Type: application/json`.

## Phase 4 acceptance checklist

| Task | Status | Implementation and verification |
| --- | --- | --- |
| 4.1 Application layout | Verified | Responsive shell, navigation and sidebar collapse in Chromium |
| 4.2 Overview | Verified | API-backed counts, road map, forecast state and actionable review links |
| 4.3 Route intelligence | Verified | OSRM geometry, road alternatives, segment details, ETA and departure comparison |
| 4.4 Historical intelligence | Verified | NOAA hourly and winter charts, monthly table, hotspots and replay link |
| 4.5 Shipment management | Verified | Session create, edit, remove, validation and persistence |
| 4.6 Fleet management | Verified | Session vehicle editing, capacity and availability validation |
| 4.7 Optimization | Verified | Live CP-SAT results, assignments, targets, explanations and input revision |
| 4.8 Simulations | Verified | Historical replay and all seven hypothetical scenarios with read-only behavior |
| 4.9 Replanning | Verified | Active plan, rejection, approval, acknowledgement, affected entities and trip locks |
| 4.10 Analytics | Verified | Conventional and optimized comparisons, with elapsed time, resource use and unassigned counts |
| 4.11 Recommendations | Verified | Python rule-driven explanations rendered without external AI calls |
| 4.12 Help | Verified | Workflow, source links, data age, assumptions and troubleshooting |
| 4.13 Integration | Verified | Python regression plus Chromium through real Vite and SAM processes |
| 4.14 UI refinement | Verified | Responsive screenshots, map fallback, loading and recovery, and keyboard navigation |

## Verify

```bash
.venv/bin/python -m pytest -q
.venv/bin/python scripts/measure_package.py
.venv/bin/python scripts/verify_workbench.py
SAM_API_ORIGIN=http://127.0.0.1:3004 npm --prefix frontend run build
SAM_API_ORIGIN=http://127.0.0.1:3004 npm --prefix frontend run test:browser
```

Run browser tests with an unexpired forecast snapshot. When it ages into the stale interval, the verifier selects review explicitly and the operator must acknowledge risk before approval. Production assets do not include the local Vite proxy. AWS deployment and authorization belong to Phase 7.

In the verified WSL workspace, Chromium and its local support libraries are already present under ignored directories. If Playwright cannot find them, point the test process to those existing paths instead of reinstalling them.

```bash
export PLAYWRIGHT_BROWSERS_PATH="$PWD/frontend/node_modules/.cache/ms-playwright"
export LD_LIBRARY_PATH="$PWD/.cache/chromium/libs/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
SAM_API_ORIGIN=http://127.0.0.1:3004 npm --prefix frontend run test:browser
```
