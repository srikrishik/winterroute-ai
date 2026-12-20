# Local MVP verification and demo

The local demonstrator uses two real Delhi–Ambala routes, 48 modeled road segments, 34 forecast sampling points, four NOAA stations, three simulated vehicles and eight simulated shipments. The AWS SAM runtime is Python 3.12 on x86_64. Cloud execution, deployment security and submission evidence belong to Phases 7 and 8.

```mermaid
flowchart LR
    Browser[React workbench] --> Vite[Vite loopback proxy]
    Vite --> SAM[SAM REST API emulator]
    SAM --> Lambda[Python Lambda and CP-SAT]
    Lambda --> Data[(DynamoDB Local)]
    NOAA[NOAA NCEI reports] --> Prep[Offline history preparation]
    Prep --> Publisher[Operator snapshot publisher]
    OSRM[FOSSGIS OSRM] --> Publisher
    Weather[Open-Meteo] --> Publisher
    Publisher --> Data
    Browser -. optional interactive tiles .-> OSM[OpenStreetMap]
```

## Demonstration rehearsal

1. Use the [workbench setup](ui-integration.md), choose an isolated session and open `/#status`. Confirm the service reports SAM Local and DynamoDB reachable. The local configuration starts the container eagerly and allows up to 45 seconds for an invocation. Run a hypothetical simulation before recording to warm the solver imports.
2. Open Overview and Route Intelligence. Show both OSRM routes. Explain the car profile, forecast timestamp, segment risk, waiting and ETA estimates. Open Historical Weather and show the 08:30 IST hour, observed counts and geographic gaps. Credits and licence links are in Help and the [data runbook](data-integration.md).
3. Inspect the simulated fleet and shipment targets. Run a live plan with an unexpired forecast, or choose a labelled hypothetical scenario when weather is unavailable. Open Analytics and compare both plans on the same inputs, including unassigned loads and unchanged metrics. In a verification session, add a shipment with a mandatory one-minute deadline to demonstrate explicit rejection of its otherwise capacity-feasible assignment.
4. With usable weather, generate a proposal in Replanning. Show the active plan remaining in place before a decision. Acknowledge required review and approve. Lock one assigned trip, change a route restriction, and inspect changed routes, shipments and vehicles. Verify the locked trip survives and rejection leaves the active revision in place.
5. For the cached rehearsal, keep the prepared DynamoDB volume, leave provider refresh off, and use `VITE_MAP_TILES_URL=off` or block external tile requests. Run Historical Weather, historical replay and a hypothetical scenario. With expired weather, expect Unknown risk and an incomplete live ETA. Live proposal generation remains blocked even if the operator selects review-required options. The offline workflow uses prepared routes and observed historical data with their original provenance.

## Repeat the local checks

Run SAM and Vite using loopback access and dummy credentials as described in the workbench setup. Run the `--require-forecast` and workbench verifiers while the active snapshot has usable weather.

```bash
.venv/bin/python -m pytest -q
.venv/bin/python -m pip check
scripts/sam-local validate
scripts/sam-local validate --lint
scripts/sam-local build --use-container --skip-pull-image
.venv/bin/python scripts/measure_package.py
.venv/bin/python scripts/verify_corridor.py --base-url http://127.0.0.1:3004 --require-forecast
.venv/bin/python scripts/verify_intelligence.py checks --base-url http://127.0.0.1:3004
.venv/bin/python scripts/verify_workbench.py --base-url http://127.0.0.1:3004
npm --prefix frontend run build
SAM_API_ORIGIN=http://127.0.0.1:3004 npm --prefix frontend run test:browser
```

Set `PLAYWRIGHT_PORT=5174` to start an isolated Vite test server when the usual development port is in use. For the additional browser fallback case, supply `OFFLINE_SAM_API_ORIGIN` pointing to an isolated SAM stack with a genuinely expired prepared forecast and the historical bundle. The browser test blocks external requests and forwards its API calls to that isolated Lambda. The ordinary operator test still uses the usable snapshot at `SAM_API_ORIGIN`.

## Local measurements on 18 December 2026

- Python regression passed 81 tests in 24.45 seconds on the final source. An independent run passed the same 81 tests in 10.63 seconds. `pip check` reported no broken requirements. SAM validation and linting passed. The container build took 5 minutes 27 seconds and Vite reported a successful production build in 1 minute 43 seconds.
- All four Chromium tests passed in 3.2 minutes. The tests covered health and retry, the operator workflow, cached fallback with external requests blocked, and mobile layout. The log is `.cache/phase5-final-chromium.log`.
- The initial 25-second local invocation returned HTTP 502 on a freshly created container. With eager container startup and the 45-second local timeout, the final first solver invocation returned HTTP 200 in 37.46 seconds end to end, with 34.45 seconds reported by the runtime. The repeat took 1.08 seconds end to end, with 0.88 seconds reported by the runtime. These measurements are from SAM and WSL.
- On prepared snapshot `a0c752fd34bdaf4e39758761`, the local API returned two routes and 18,454 historical station-hours. It enforced acknowledgement for the stale forecast and returned 409 for stale approvals and edits to a locked trip. The favorable scenario assigned all eight shipments at 86.25% utilization in both plans, with all eight modeled on time. Under the defined disruption, the optimizer assigned all eight using the remaining route. With missing forecast data it assigned zero.
- On archived snapshot `56d688265a19b8b2fd35eecf`, both route forecast responses reported `snapshot_expired`. Route geometry and historical data were available from the isolated local database. The offline solver returned HTTP 200 in 14.54 seconds end to end. Deterministic timeout, HTTP 503, malformed response and null-measurement tests checked that failed refreshes preserve the active publication. The integration log is `.cache/phase5-final-integration.log`.
- On the disposable DynamoDB instance, a refresh with zero usable forecasts preserved the active archived snapshot. The capture-only fallback then activated snapshot `31e087e7ce33be18552983ac` with 44 records, two routes and 18,454 observed station-hours. The previous version remained readable. The log is `.cache/phase5-final-publication.log`.
- The Python 3.12 x86_64 Lambda build measured 219,542,518 bytes uncompressed (209.37 MiB) and 81,642,458 bytes zipped (77.86 MiB). That leaves 40.63 MiB under the total uncompressed limit. The ZIP exceeds the direct Lambda upload limit; this does not affect local SAM execution. The log is `.cache/phase5-final-package.log`. [Lambda package quotas](https://docs.aws.amazon.com/lambda/latest/dg/gettingstarted-limits.html)

## Workbench handoff on 19 December 2026

- SAM on `127.0.0.1:3004` and Vite on `127.0.0.1:5173` returned HTTP 200 for health, including `GET /api/health` through Vite. The existing build ran on `winterroute-local` with eager startup and the 45-second local timeout. A restart that selected the build template explicitly missed the project SAM settings and returned HTTP 502 under the 25-second default. Restoring the workbench settings resolved it without a rebuild.
- The Vite proxy returned both routes from persistent snapshot `a0c752fd34bdaf4e39758761`. SAM returned 18,454 historical station-hours and reported `snapshot_expired` for the checked forecast. A new usable forecast is required for live planning and approval. Historical analysis and labelled hypothetical scenarios remain available with the prepared data. Route and weather-derived estimates remain subject to car-profile, station-coverage and model limitations.
- The final local API returned HTTP 415 for non-JSON logistics edits and proposal creation. Earlier integration verified revision conflicts, required operator review and protection of dispatched trips. Local stateful endpoints are restricted to SAM Local, and the workbench and database bind to loopback. The credential-pattern scan produced no matches. Git excludes credential files, local configuration, archives, caches, environments and build output. Cloud authentication, authorization, HTTPS and origin restrictions require Phase 7 checks.
- Help and the [data runbook](data-integration.md) credit NOAA NCEI for CC0 observations, Open-Meteo for CC BY weather data, and OpenStreetMap contributors for ODbL road data. They identify the derived statistics and predictions, link to Fix the map, and explain light FOSSGIS use, Open-Meteo's non-commercial hosted tier, the OSM tile policy and the geometry-only fallback.
- Stopped the verification SAM instances on ports `3007` and `3008` and removed the disposable DynamoDB container and `winterroute-phase5-offline` network. The persistent `winterroute_operations` volume remained mounted. The same active snapshot was readable after cleanup. The smoke and cleanup logs are `.cache/phase5-final-workbench.log` and `.cache/phase5-final-cleanup.log`.

## Mandatory requirements

| # | Requirement | Local evidence and remaining scope |
| --- | --- | --- |
| 1 | Logistics control center | Chromium workbench for desktop, mobile, retries, edit flows and accessible controls |
| 2 | Real routing | OSRM geometry and distance/duration reconciliation for both roads, including the geometry-only map |
| 3 | Live weather | Open-Meteo ingestion, model-derived current values, hourly traversal matching, stale review and hard expiry |
| 4 | Historical intelligence | Five winters and 18,454 accepted station-hours in the corridor. Coverage, visibility and measured fog have separate denominators |
| 5 | Fog hotspots and forecast risk map | Separate historical and forecast views with support labels, explicit Unknown segments and provenance |
| 6 | Segment risk | Five categories tested with visibility, ancillary inputs, uncertainty and historical context |
| 7 | ETA and delay | Time-aligned segment calculation, formula and reconciliation tests, explicit incomplete ETA |
| 8 | Route optimization | Both genuine routes evaluated, missing alternative and disruption behavior verified |
| 9 | Departure optimization | API and browser verify candidate comparison, separate waiting and elapsed time, and deadline handling |
| 10 | Fleet and shipment optimization | Actual CP-SAT execution, capacity and availability constraints, optional mandatory deadlines, soft lateness, uniqueness, unresolved status and explicit unassigned loads |
| 11 | Dynamic replanning | Pending and rejected proposals leave the approved plan intact. Revision and review checks protect approvals and dispatched trips |
| 12 | Scenario simulation | Historical replay and seven hypothetical cases. Geographic gaps can leave replay incomplete |
| 13 | Fair comparison | Same inputs for conventional and optimized estimates with exposure, lateness, vehicle usage and unassigned counts |
| 14 | Explainable recommendations | Deterministic explanations tied to solver results, affected entities and trade-offs |
| 15 | AWS integration and deployment | Actual local Lambda and DynamoDB reads and writes verified through SAM and Vite. AWS hosting, API Gateway, Lambda, DynamoDB and cloud end-to-end verification remain mandatory in Phase 7 |
| 16 | Reliability, validation and security | Provider failure and expiry checks, atomic snapshot activation, local scopes and validation, local-only state changes and credential exclusions |
| 17 | Testing, documentation and submission | Local regressions, runbooks, diagram, attribution and local rehearsal. Deployed evidence remains open in Phase 7. Final regression, writeup, AI disclosure, video and verified submission remain open in Phase 8 |

## Final local regression verification — December 20, 2026

- Python dependency check: passed.
- Backend regression tests: 81 passed.
- Frontend production build: passed.
- AWS SAM template validation and container build: passed.
- Local Lambda API and DynamoDB Local connectivity: verified.
- Live routing: two Delhi–Ambala routes available.
- Live forecast: 25/25 locations available, 72 hourly samples per location.
- Missing hourly visibility values: zero.
- Historical weather: 18,454 station-hours.
- Playwright: four passed, one skipped.
- The isolated expired-weather fallback test was not rerun in the final browser suite.
- Complete operator workflow, mobile retry, health recovery and stale weather visualization passed.
- Final deployment scope: local AWS SAM demonstration.
