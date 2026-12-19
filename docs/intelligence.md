# Phase 3 intelligence

The Phase 3 API evaluates an immutable prepared corridor snapshot. No intelligence request contacts a public provider. The application remains a dispatcher decision aid and all ETA, shipment outcomes and improvements are modeled.

## Start and verify

Use the Phase 2 DynamoDB Local volume and publish a complete corridor snapshot using the [data runbook](data-integration.md). The publisher includes the hourly historical bundle from the existing normalized reports in the same snapshot. Use the standalone preparation command below to regenerate or inspect the historical artifact locally.

```bash
PYTHONPATH=backend .venv/bin/python scripts/prepare_intelligence.py
.venv/bin/python -m pytest -q
scripts/sam-local validate --lint
scripts/sam-local build --use-container
scripts/sam-local local start-api --port 3002 --skip-pull-image
```

In a separate terminal, run the SAM checks, then create and review an initial plan. The workflow writes isolated verification sessions under randomly generated IDs.

```bash
.venv/bin/python scripts/verify_intelligence.py checks
.venv/bin/python scripts/verify_intelligence.py initialize
```

For the replanning check, use the live refresh command below. The shorter weather TTL makes the verifier fetch a newer forecast. It leaves the routing cache policy unchanged. The operator workflow requires a newer forecast retrieval time, so repeat after a refresh if that prerequisite is unmet. Use the same verification state file for both steps.

```bash
PYTHONPATH=backend .venv/bin/python scripts/publish_corridor.py --live --weather-ttl 1 \
  --capture-routes data/raw/routing/delhi-ambala.json \
  --capture-weather data/raw/weather/ambala.json
.venv/bin/python scripts/verify_intelligence.py replan
```

If a newer usable forecast is already published, reuse it and run only the replanning verifier. The optional `--exercise-closure` flag supplies a test restriction in the isolated verification session to exercise alternative routing while preserving its locked trip.

The command's one-second TTL is part of the published freshness policy, so forecast review may be required. Use the normal default for regular operation. Warm local timings exclude cloud cold starts. The cloud test, access controls, retention and secrets remain later work.

## API

Phase 2 endpoints remain available. Intelligence POST inputs use JSON. Read-only computations use POST to carry typed planning settings.

| Method and path | Input and response |
| --- | --- |
| GET `/intelligence/history` | Station windows, UTC-hour statistics, monthly and seasonal trends, original replay station-hour records and present-weather codes |
| GET `/intelligence/hotspots?hour_utc=3&winter=2022–23` | Station coordinates and segment GeoJSON, frequency, proximity and support. Omit winter to pool all five winters |
| POST `/intelligence/routes/{route_id}/eta` | Planning request. Evaluates the route at the requested departure and returns risk, raw inputs, provenance, historical context and interval traversal times |
| POST `/intelligence/options` | Planning request. Ranked route and departure candidates by vehicle, explanatory recommendation, waiting and exposure |
| POST `/intelligence/simulate` | Planning request. Conventional and CP-SAT plans, modeled performance metrics, differences and explanations |
| POST `/intelligence/proposals` | Live planning request plus `planning_session` and optional `review_lead_minutes` (1–30, default 5). Persists a pending proposal. A later proposal in that session evaluates the approved plan under newer forecasts |
| GET `/intelligence/proposals/{proposal_id}` | Pending, approved or rejected proposal, provenance, timestamps and model output |
| POST `/intelligence/proposals/{proposal_id}/decision` | `{"decision":"approve","acknowledge_review":true}` or `{"decision":"reject"}`. Atomic approval and separate rejection |
| GET `/intelligence/plans/{session}` | Current approved proposal, revision and locked shipment IDs |
| POST `/intelligence/plans/{session}/locks` | `{"expected_revision":1,"shipment_ids":["SHP-001"]}`. Locks assigned shipments and increments the plan revision |

The first five routes are stateless. The stateful endpoints return 403 outside SAM Local. The demo uses the session ID for roster and plan scope and an opaque ID for each proposal. Keep these endpoints on the loopback development stack until authentication, authorization and protected publishing are implemented and verified. Write requests require `Content-Type: application/json`. Invalid requests return 400, absent prepared records return 404, revision or forecast conflicts return 409, unsupported write content types return 415, a lack of an acceptable proposal returns 422 and a backend storage failure returns 503.

Minimum request example:

```json
{
  "planning_start": "2022-12-24T03:00:00Z",
  "mode": "historical",
  "allow_review": true
}
```

For live use choose a current or future start, with an explicit UTC offset. For hypothetical use specify a `scenario` of `favorable`, `deterioration`, `primary_route_disruption`, `missing_forecasts`, `insufficient_capacity`, `unavailable_vehicle` or `missed_targets`. Review overrides enable conditional options in the comparison. Proposal adoption has a separate required acknowledgement when applicable. An ETA without enough weather remains incomplete and ineligible. Other controls include `window_minutes` (0–360), `interval_minutes` (30–360), `blocked_route_ids`, `unavailable_vehicle_ids` and optional `rules`. Forecast source and freshness remain explicit. Operator approvals never alter the input data.

Each shipment keeps its soft `delivery_target_min` and may specify a separate `delivery_deadline_min`, both relative to planning start. The conventional baseline and CP-SAT share the same mandatory deadline check. A new assignment must have a modeled arrival at or before that deadline, even for a review-required option. A soft miss contributes to lateness. A mandatory deadline with no eligible arrival can leave a shipment unassigned. Replanning and approval re-evaluate deadline conflicts. Existing dispatched commitments remain intact and a projected mandatory deadline miss is flagged for review.

## Historical methodology

For each reported UTC hour take the lowest accepted prevailing visibility, with deterministic ties. Report low visibility below 1,000 m and very low visibility below 200 m as frequencies among hours with accepted observations. Report coverage separately using 10,824 expected hours per station and 451 per recurring UTC hour across the five winters. Confirmed fog uses only hours with interpretable, quality-accepted present-weather reports. Calculated fog, unavailable reports, distant fog and preceding-hour fog stay distinguishable. Visibility and fog support are computed independently. Local time is UTC+05:30 at Delhi–Ambala, so 03:00–04:00 UTC corresponds to 08:30–09:30 IST. Support is High at 80% or more, Moderate from 40%, and both require at least 30 hours. Observations below those criteria are Low, with no observations plotted as Unknown.

The segment hotspot layer picks the nearest eligible station within 35 km for the requested UTC hour and winter. Eligibility requires High or Moderate support in that bin. The station and approximate distance are exposed. This transfer is an estimate of nearby historical exposure. It does not extend coverage to roads between stations without support or estimate a future probability.

The Dec 24, 2022 replay picks the most recent eligible station-hour within 45 km and up to two hours old, then the nearest among equally recent stations. It retains raw station visibility and codes, including Karnal's missing later reports. The historical series uses retrospective hourly summaries and includes report timestamps. It does not interpolate using future hours. A visibility-only historical estimate with missing auxiliary inputs remains conditional and requires review.

## Weather and ETA assumptions

| Visibility (m) | Risk | Modeled speed reduction |
| --- | --- | ---: |
| ≥1,000 with complete inputs and no other hazard | Low | 0% |
| 500–<1,000 | Moderate | 10% |
| 200–<500 | High | 20% |
| 50–<200 | Severe | 35% |
| <50 | Severe | 50% |

Visibility cutoffs are informed by IMD's fog bands. The speed reductions are scenario assumptions. Relevance of fog and other weather to vehicle speeds is discussed in the sources, which do not validate this exact table. [IMD fog information](https://mausam.imd.gov.in/imd_latest/contents/pdf/pubbrochures/Fog%20Information%20and%20Warning%20Services.pdf) · [Pandit and Budhkar](https://doi.org/10.26552/com.C.2025.019) · [FHWA Road Weather Management](https://ops.fhwa.dot.gov/weather/roadimpact.htm)

By default fog codes 45 and 48 raise risk to at least Moderate. Freezing precipitation and thunderstorm with hail raise it to Severe. Certain heavy precipitation and thunderstorm codes raise it to High. Precipitation of 5 and 15 mm/h, wind of 45 and 65 km/h and gusts of 60 and 85 km/h are project thresholds for Moderate and High. The default reductions for Moderate, High and Severe supplemental hazards are 10%, 20% and 35%. Use the strongest applicable reduction. Missing visibility yields Unknown unless another known hazard determines a class, in which case the estimate is conditional. Severe, materially Unknown, and stale estimates require operator review. Historical frequencies are displayed for context and never fill a live data gap.

ETA consumes baseline road time at rate `1 - reduction` within each hourly interval and carries the adjusted exit time into the next segment. At horizon exhaustion, it returns incomplete and reports remaining untraversed baseline seconds. A known but incomplete hazard can yield a separately labelled conditional estimate. Hourly weather uses the same snapshot key for overlapping sample locations.

## Solver, comparisons and decisions

Enumerate up to 13 regular departures in the six-hour window plus exact vehicle availability and any replanning cutoff. Exclude blocked routes, incomplete ETAs, unavailable vehicles and review-required trips unless the operator has explicitly requested review options. Closed routes stay in the comparison for diagnosis. At most one trip per vehicle can serve the one modeled destination. All shipments on that trip share its route and times. Respect capacity and uniqueness. Soft target violations contribute to lateness with weights 5, 3 and 1 for high, medium and low priority. The solver removes dominated options while the comparison retains them. It applies successive exact integer objectives for weighted unassigned demand, weighted lateness, count of review trips, weighted exposure, elapsed time including waiting, distance, and a stable rank. Weighted exposure counts Moderate once, High twice, Severe four times, plus traversed time with Unknown conditions. Time-related and distance objectives are rounded to seconds and metres. Use one solver worker with a fixed seed and a two-second solve budget across stages. FEASIBLE means a usable incumbent without proof of every objective. Optimization is bounded to the enumerated choices.

The conventional baseline uses the fastest baseline route, earliest available departure and priority-ordered first fit to stable vehicle IDs. It applies the same weather, constraints and review eligibility. If its route is ineligible it can leave capacity unused. Report both assigned and on-time counts against total demand, as well as unassigned shipments and unknown arrivals. Deltas are optimized minus conventional. Relative changes are blank when the baseline is zero. An improvement in journey time with fewer shipments assigned does not imply an overall improvement.

Replanning evaluates the existing plan under the new forecast using the same planning start, demand and risk rules. It evaluates the existing schedule at its original departures and flags elapsed departures for undispatched trips. Proposed departures reserve review time. Dispatched or locked trips retain their other shipment commitments. Repricing a locked trip for comparison leaves the approved commitment intact. The response reports segment changes, affected routes, vehicles and shipments, and conflicts. Newly used vehicles contribute their route and segment scope.

The approved plan changes only after explicit approval. Approval re-reads the active prepared forecast and reassesses the exact proposed trips at the decision time. Newly stale or review-required weather requires explicit acknowledgement. Expired forecasts and newly ineligible departures block approval. The decision records the vehicles that still require review. DynamoDB checks the active snapshot, plan revision and proposal state in one transaction. Rejections change only proposal state. Retrying the same shipment lock after a lost response can confirm an existing write without incrementing the revision again. Insufficient eligible trips can produce no proposal. Operator actions are review records and do not dispatch vehicles.
