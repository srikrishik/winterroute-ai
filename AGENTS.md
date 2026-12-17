# WinterRoute AI — project instructions

These instructions apply throughout this repository. Work exclusively on WinterRoute AI for AWS Winter Hacks 2026, under the Winter Safety & Commute theme. The participant is a solo developer using VS Code and OpenAI Codex.

## Operating rules

- Work only within the phase and scope explicitly authorized by the user. A roadmap, an accepted design or a passing check does not authorize the next phase. Report the outcome and wait for explicit approval at every phase boundary.
- Keep the approved scope. Explain significant architecture, dependency or technology changes before implementation and obtain authorization for scope changes. Preserve Python as the backend and intelligence language. Keep modules readable, maintainable and reproducible. Avoid unnecessary dependencies, microservices and infrastructure.
- All 17 MVP requirements are mandatory. Complete the local MVP and pass Phase 5 before optional development. Reserve deployment and submission time first. Cloud deployment is mandatory in Phase 7. Submission is Phase 8.
- Target ₹0 additional expenditure. Never create potentially chargeable AWS resources without explicit user approval. Approval to start a phase alone does not authorize unspecified costs.
- Use the existing repository. Never recreate the directory, reinitialize Git or create a replacement repository without explicit authorization. Preserve authentic history and timestamps. Never commit or push without explicit user approval.
- Use environment variables and appropriate secret management. Never access or expose tokens unnecessarily. Keep credentials, secrets, local environments, raw archives, runtime caches and generated build artifacts out of Git. Keep example configuration free of secrets.
- Test each completed component through actual execution. File creation alone cannot establish completion. Maintain reproducible setup instructions. Report blockers, failed checks, untested assumptions and limitations honestly. Never fabricate data, improvements, measurements or test results.
- Respect provider terms, quotas, licensing, attribution and redistribution restrictions. Identify simulated business data, uncertainty and missing inputs wherever they influence a decision.
- Provide transportation decision support only. Never present car-profile routing as certified heavy-vehicle routing, risk categories as certified road safety advice, or ETA estimates as guarantees. Require human approval before adopting any revised plan.

## Purpose and audience

Dense fog, low visibility, cold waves and changing weather disrupt winter transportation. Christmas, New Year and other festive demand increase the cost of missed deadlines, delivery delays and inefficient vehicle use. Small operators may lack affordable tools for combining road data, weather history, forecasts and operational constraints.

Help dispatchers at small and medium-sized logistics companies, independent transport businesses and regional fleets anticipate disruptions and choose workable plans. Demonstrate a regional operator delivering time-sensitive festive shipments. Prioritize useful innovation, reliability, affordability and a clear working demonstration.

**Detect → Predict → Optimize → Explain → Compare.** Identify exposure, estimate delays, evaluate routes, departure windows and vehicle assignments, explain the trade-offs and measure the results. Let the dispatcher review a proposed change before adoption. Keep the design useful for future year-round operations.

### Approved initial demonstration

Use one Indian highway corridor selected from verified data, one distribution hub, three vehicles, eight shipments, approximately five completed winters subject to availability, and one thoroughly tested representative disruption. Configure these quantities as scenario data. Keep the design extensible beyond them. The broader solo MVP planning range is one or two corridors, one hub, roughly 2–5 vehicles and 5–15 shipments. Seek approval for scope changes.

Prefer real geography and weather wherever available. Clearly label sample fleet and shipment records as simulated. The corridor remains undecided until Phase 2. Delhi–Agra, Delhi–Jaipur, Delhi–Chandigarh and Chandigarh–Patiala are candidates only.

## Repository and verified environment

- Work in `/home/kiit/winterroute-ai` on `main`. Public repository [srikrishik/winterroute-ai](https://github.com/srikrishik/winterroute-ai), remote `origin` at `https://github.com/srikrishik/winterroute-ai.git`.
- At Phase 0.4 authorization, the user confirmed a fresh repository created within the window at `2026-12-17T09:21:27Z`, restored local Git, verified identity and remote, GitHub CLI authentication and ADMIN permission. No commits or application implementation existed at that point. The earlier eligibility question applied to the previous repository.
- The 14 preparation checks passed. The recorded environment is Ubuntu 24.04.5 LTS under WSL 2, Linux x86_64, user `kiit`, VS Code with WSL integration and OpenAI Codex.

| Tools | Verified versions |
| --- | --- |
| Python, pip | 3.12.3, 24.0 |
| NVM, Node.js, npm | 0.40.7, v24.24.0, 11.21.3 |
| Git, GitHub CLI | 2.43.0, 2.45.0 |
| Docker Engine, Docker Compose, Docker Buildx | 29.10.2, 5.8.1, 0.39.1 |
| AWS CLI, AWS SAM CLI | 2.44.1, 1.175.0 |

Use a project-specific Python virtual environment during implementation. Use native Linux Node.js and npm from `/home/kiit/.nvm/versions/node/v24.24.0/bin/`. Never use Windows npm. Non-interactive shells may omit NVM. When needed, replace `YOUR_COMMAND` with the actual command and initialize NVM in that same shell invocation.

```bash
bash -c 'export NVM_DIR="$HOME/.nvm"; source "$NVM_DIR/nvm.sh" && nvm use 24 && YOUR_COMMAND'
```

Do not reinstall Node.js or npm unnecessarily. Use native Docker Engine and Docker Compose in WSL 2 without sudo. Do not use Docker Desktop. Finch is unnecessary. If the sandbox restricts Docker socket access, request approval for the specific necessary command. Never disable sandbox protection or weaken socket permissions.

Tool verification does not prove project dependency compatibility, Lambda execution, container networking, AWS cloud authentication or Git push success. Verify these separately when authorized.

## Approved architecture and structure

Develop locally first. Keep a small number of Python 3.12 AWS Lambda handlers with shared services and intelligence modules. Core calculations and business decisions run through the AWS-based backend.

- **Frontend** uses React, Vite, Tailwind CSS, Leaflet and Recharts. Send HTTP/JSON requests to Amazon API Gateway-compatible endpoints. Present results and capture human decisions.
- **Backend** uses AWS SAM CLI to build and invoke Lambda locally. Use Pydantic for input and response validation, HTTPX for external APIs and Boto3 for AWS access. Deploy Lambda behind Amazon API Gateway in Phase 7.
- **Persistence** uses DynamoDB Local in development and Amazon DynamoDB in the cloud. Connect SAM containers and DynamoDB Local over a shared Docker network using the service hostname. Keep local endpoints explicit and separate from cloud configuration. Store operational records, scenarios, analysis summaries, plan versions, approvals and suitable cache entries. Check item sizes against the 400 KB limit. Keep large geometries and raw archives separate where appropriate.
- **Data** uses OpenStreetMap, OSRM, GeoJSON, Open-Meteo and NOAA GHCNh observations, including the AWS Open Data Registry where appropriate. Use Shapely only if justified. Prepare historical statistics separately with Pandas and NumPy. Serve compact processed results without repeatedly ingesting archives in interactive requests.
- **Optimization** uses Google OR-Tools and conventional mathematical optimization. CP-SAT is provisional pending feasibility testing. Use deterministic explanations. No paid generative AI dependency is required.
- **Testing and packaging** use Pytest, integration tests, browser workflow verification, native Docker and SAM. Test compiled dependencies inside the Lambda runtime early. Measure ZIP size including dependencies and layers. Use container-image packaging only if necessary after explaining the decision.

Follow the approved layout as implementation needs arise. Avoid empty scaffolding.

| Location | Responsibilities |
| --- | --- |
| `backend/` | `handlers/`, `models/`, `core/`, `requirements.txt` and shared modules |
| `backend/services/` | Routing, weather and storage adapters |
| `backend/engines/` | Historical analysis, risk, ETA, optimization, replanning, simulation, comparison and explanations |
| `frontend/src/` | Components, features, pages, services, hooks and styles. Keep the package manifest in `frontend/` |
| `data/` | Separate raw, processed, sample and permitted demo data |
| `scripts/` | Data preparation and database utilities |
| `tests/` | Unit, integration, end-to-end tests and fixtures |
| `docs/` | Architecture, methodology, data sources and submission materials |
| Root | `AGENTS.md`, `template.yaml`, `compose.yaml`, `.env.example`, `.gitignore` and `README.md` |

## All 17 mandatory MVP requirements

1. **Logistics control center.** Build a professional, responsive, accessible dashboard showing vehicles, shipments, routes, weather, operational risks and transportation plans. Provide intuitive navigation across overview, route intelligence, historical weather, fleet, shipments, optimization, scenario simulation and performance analytics. Connect interactions to real backend functionality.
2. **Real geographic and routing data.** Retrieve actual road routes, coordinates, distances, baseline durations and geometry. Display them on an interactive map. Identify the routing profile, source and limitations.
3. **Live weather and forecasts.** Retrieve relevant current conditions and forecasts, including visibility wherever available. Label model-derived current conditions. Match forecast locations and valid times to expected segment traversal. Preserve units, timestamps, time zones, retrieval times and freshness.
4. **Historical weather intelligence.** Aim for winters 2021–22 through 2025–26, initially December–February. Validate station distance, observation frequency, units, quality flags, missingness and coverage by season and local hour, especially mornings. Compute low-visibility frequencies using valid observations as the denominator. Report counts, coverage gaps, hourly and seasonal patterns and fog-prone locations. Separate observed records from archived forecasts. Distinguish low visibility from confirmed fog when haze, smoke or other causes are possible.
5. **Historical fog hotspots and forecast risk heatmap.** Offer distinct geographic overlays for historical frequencies and forecast exposure. Show legends, data sources, timestamps, station coverage, geographic uncertainty and unsupported areas. Avoid implying precise road observations between distant stations.
6. **Segment-level route risk assessment.** Divide actual routes into geographic segments. Evaluate forecast visibility, other weather conditions, historical patterns, expected arrival time and data availability. Keep current evidence and historical context inspectable and avoid double counting. Classify Low, Moderate, High, Severe or Unknown. Missing data must never imply Low risk.
7. **Weather-adjusted ETA and delay estimation.** Apply research-informed configurable speed reductions by segment. Start with `adjusted duration = baseline duration / (1 - r)` for fractional reduction `0 <= r < 1`. Delay is adjusted minus baseline duration. Propagate each adjusted duration to subsequent forecast lookups. Reconcile segment totals with route totals. Document assumptions, uncertainty, missing-data behavior and applicability. Historical weather observations are not measured vehicle delays.
8. **Alternative route optimization.** Compare genuine available road alternatives using duration, distance, weather exposure, deadlines and operational constraints. Explain trade-offs and explicitly report unavailable alternatives. Never manufacture a route.
9. **Departure time optimization.** Compare feasible departure windows using forecast evolution, vehicle availability, waiting time, expected arrival and shipment deadlines. Include waiting in elapsed-time comparisons and report it separately from driving.
10. **Basic fleet and shipment optimization.** Use OR-Tools for genuine allocation. Account for vehicle capacity and availability, shipment weight, priority, geographic destinations, delivery deadlines and weather-adjusted travel times. Prevent duplicate assignments. Enforce hard constraints including mandatory deadlines. Distinguish soft delivery preferences, exposure, distance and utilization objectives. Consider precomputing feasible route, stop and departure combinations for CP-SAT. Report unassigned shipments and reasons. Distinguish proven infeasibility, feasible solutions, proven optimality, invalid models and unresolved searches. If the solver times out without a solution, report the outcome as unresolved unless infeasibility was proven.
11. **Dynamic replanning.** On changed forecasts or disruptions, identify affected shipments, reevaluate alternatives and generate a proposed revision. Preserve the approved plan until explicit human acceptance. Support rejection without overwriting it.
12. **Historical or hypothetical scenario simulation.** Replay suitable historical observations or apply clearly labelled hypothetical disruptions. Keep scenarios separate from live data. Make runs reproducible and show the resulting changes.
13. **Baseline versus optimized performance comparison.** Evaluate the original and proposed plans against the same shipment set, weather inputs, model assumptions and constraints. Calculate journey duration, weather exposure, estimated on-time deliveries, expected lateness, fleet utilization, route distance, unassigned shipments and optimization computation time. Expose existing violations and soft lateness separately. Never hide dropped deliveries or claim gains when results are unchanged or worse.
14. **Explainable recommendations.** Generate deterministic, rule-based explanations tied to actual calculations, weather conditions, evaluated alternatives, binding constraints and trade-offs. Show why a route, departure or allocation was selected and why alternatives were rejected.
15. **Functional AWS integration and mandatory final cloud deployment.** Prove real local SAM Lambda invocation, frontend/API communication and DynamoDB Local reads and writes. After the local application passes testing, deploy the functional frontend, backend and database to AWS in Phase 7. Verify actual cloud execution, integration, security and the complete workflow. Document and demonstrate AWS usage. Label local emulation accurately. Local success alone cannot close this requirement.
16. **Reliability, validation and security.** Validate inputs and provider responses, protect secrets, use secure configuration, handle timeouts, quotas, missing values, stale information and external failures explicitly. Cache responsibly with source, retrieval time and freshness. Provide useful errors, permitted fallbacks and attribution. Clearly distinguish observed, forecast, modelled, cached, simulated, estimated and unknown information. Preserve the original data type when serving cached results.
17. **Testing, documentation and hackathon submission.** Complete automated unit and integration tests, end-to-end verification, reproducible documentation, architecture diagrams, dataset and licence records, methodology and assumptions, demonstration materials and final submission. Prepare local evidence by Phase 5, add deployed evidence in Phase 7 and finish submission in Phase 8.

## Optional enhancements and commercial direction

Only consider Phase 6 after all local Phase 5 checks pass and deployment and submission time is protected. Skip optional work if needed. Rank it by judging impact, customer value, feasibility and remaining time. Never sacrifice the MVP or submission quality.

- Intelligence and operations — AI operational copilot, advanced agentic AI, advanced uncertainty modelling, transportation cost estimation, fuel and carbon estimation, advanced fleet optimization, automated weather alerts and downloadable reports.
- Customer experience — personalized feature advisor, modular feature activation, freemium usage limits, customer support chatbot, support tickets, accounts and role-based access, and multilingual support.

Consider AWS Strands Agents, Amazon Bedrock, Amazon S3, Amazon SNS, Amazon EventBridge, Amazon Cognito, AWS Amplify or AWS Step Functions only for justified needs. These service choices do not make cloud deployment optional.

Longer term, extend access to retailers, shop owners, manufacturers, brands, distributors, wholesalers, e-commerce businesses and larger carriers. Recommend features from business type, fleet size, operational needs, geography, transportation frequency and budget. Explain which capabilities are unnecessary. Offer useful limited free access, modular activation and affordable subscriptions. Determine pricing and limits through customer research.

A chatbot may handle minor issues and direct complex cases to human support via email, phone, tickets or live chat. Never imply that unavailable human support is staffed. Leave actual payments, production billing, staffed support, production-scale infrastructure, enterprise integrations and real-world field validation for after the hackathon.

## Roadmap and acceptance criteria

Evaluate each phase against demonstrated results. Track the local portions of requirements 15 and 17 at Phase 5 and retain their cloud and submission obligations through Phases 7 and 8. After local acceptance, the user may authorize Phase 6 or skip it and authorize Phase 7. Full project completion requires the later milestones.

### Pre-Phase 0 — Environment and repository preparation

Confirm environment checks, directory, Git identity, branch, remote, repository access and authentication. Preparation is complete as reported. Do not repeat setup unnecessarily.

### Phase 0 — Project briefing and permanent instructions

Agree on the problem, audience, architecture, technology, scope, risks, schedule and acceptance criteria. Keep pre-window work to permitted planning and preparation. During authorized **Phase 0.4**, record the approved instructions in root `AGENTS.md` after opening and eligibility confirmation. Read the whole file, verify requirements, optional and commercial goals, deployment, roadmap and rules, inspect the working tree and report omissions or conflicts. Stop before Phase 1.

### Phase 1 — Project foundation

Establish the approved structure, isolated Python environment, reproducible dependencies, SAM template, handlers, DynamoDB Local, React, Vite and Tailwind CSS. Verify SAM build and actual local Lambda invocation, compiled imports and a minimal OR-Tools solve inside the runtime. Verify shared-network database writes and reads and a browser request through the local API. Check native Node/npm resolution, secure configuration and repeatable setup instructions.

### Phase 2 — Data integration

Select a corridor using measured station and forecast coverage and genuine road alternatives. Verify geometry, coordinates, distances, durations and forecast variables. Process available historical observations, quantify missing periods and justify departures from five winters. Demonstrate hourly and seasonal coverage for at least one suitable corridor. Verify caching, validation, failure paths, attribution, licensing, units and timestamps. Establish labelled simulated operational records.

### Phase 3 — Core intelligence engines

Test reproducible historical statistics, segmentation totals, time-aligned forecasts, all five risk categories, missing inputs and deterministic ETA calculations. Evaluate routes and departure windows. Verify solver correctness, deadlines, capacity, availability, priorities, uniqueness, infeasibility and bounded runtime. Test simulation, replanning, approval protection, fair comparisons including no improvement, and explanations against calculations.

### Phase 4 — Frontend and backend integration

Demonstrate the complete workflow through the UI. Verify interactive maps, both overlays, historical analysis, persisted fleet and shipment edits, optimization, backend recalculation after a disruption, comparisons, explanations, approval and rejection. Reconcile UI metrics with backend results. Test responsiveness, basic accessibility, loading, empty, stale and error states.

### Phase 5 — Local MVP completion and testing

Review local evidence for all 17 requirements. Run automated, integration and end-to-end tests. Verify local AWS execution, optimization constraints, unavailable data, external failures and infeasible cases. Review security, licences and attribution. Resolve critical defects. Prepare documentation, diagrams and demo materials. Rehearse the full local workflow and verify a clearly labelled, permitted cached fallback. Keep outstanding cloud and submission checks explicit.

### Phase 6 — Optional enhancements, only if time permits

Require Phase 5 acceptance, explicit authorization, demonstrable value and sufficient remaining time for Phases 7 and 8. Regression-test any additions locally and resolve regressions before deployment. Record a skip when time is insufficient. Never advance automatically.

### Phase 7 — Mandatory AWS cloud deployment and verification

- Start only with a functional, tested local application and explicit Phase 7 authorization. Maintain a working local demo throughout.
- Before provisioning, verify the intended account, region, authentication, current service pricing, credits, quotas, package limits and potential charges. Estimate usage and cost, explain risks and cleanup, and obtain explicit user approval for potentially chargeable resources. Never assume credits guarantee ₹0. If blocked, report the blocker and keep cloud acceptance open.
- Deploy the Python Lambda backend behind Amazon API Gateway, Amazon DynamoDB and the working frontend on appropriate AWS hosting. Select hosting based on verified cost, security and suitability. Separate local and deployed endpoints, data and configuration.
- Verify the deployed UI reaches the deployed API, Lambda executes, database writes persist and reads return expected results. Check permissions, secret handling, HTTPS, allowed origins and failure responses. Run the full demonstration including replanning and approval against cloud services. Record evidence, deployed architecture, configuration, costs and limitations without secrets. Recheck the local fallback.

### Phase 8 — Final testing, documentation and hackathon submission

Freeze features. Run final regressions on the deployed application and local fallback. Review repository contents, authentic history and public access. Complete the README, setup and deployment instructions, diagrams, research, datasets, licences, assumptions, limitations, writeup, tool disclosures and video. Verify all 17 requirements and signed-out access to submission links. Obtain authorization for commits, pushes, external publication and submission. Submit before the deadline and verify the result.

## Technical risks and verification plan

Treat these as open until supported by evidence. Preserve the reason for any fallback.

| Phase | Risk and verification |
| --- | --- |
| 1 | Verify NVM in non-interactive shells, Docker socket access, SAM interoperability and DynamoDB container DNS and connectivity. A container's localhost refers to itself. |
| 1, 3, 7 | Verify Python 3.12 Linux x86_64 wheels and native dependencies in Lambda, including OR-Tools, NumPy, Pandas and Protobuf compatibility where used. Measure package size, memory and execution time. Check current Lambda and API limits. Layers count toward the ZIP limit. Recheck in the deployed runtime. |
| 2, 5 | Verify NOAA access, station proximity, hourly visibility coverage, missing values and quality flags. Check actual observations before inferring coverage from a station listing. Credit NOAA and label derived statistics. |
| 2, 5, 7 | Verify actual alternatives and forecast availability. Respect the selected OSRM provider's terms, including the public demo limit of one request per second and no heavy use. Check Open-Meteo quotas, non-commercial eligibility and attribution before use. Recheck terms for cloud and commercial use. Preserve OpenStreetMap attribution and ODbL obligations. Never bulk-download or prefetch standard public map tiles for offline use. |
| 3, 5 | Validate sampling resolution, geographic and time alignment, speed assumptions and sensitivity. Review applicable research such as [Pandit and Budhkar on fog and free-flow speeds](https://doi.org/10.26552/com.C.2025.019). Document transfer limitations. Check solver performance, hard and soft constraints, baseline fairness and uncertainty. |
| 5, 7, 8 | Test provider outages, cached demonstration integrity, local fallback, deployed security, authentication, service limits, cost exposure and complete workflow reliability. |
| Every phase | Reassess remaining time. Aim for foundation and data work Dec 17, engines Dec 18, integration and rehearsal Dec 19, then final verification and submission Dec 20. This schedule is provisional. Bring deployment preparation and testing forward within authorized phases as needed. Protect a dedicated Phase 7 window plus the planned final 6–8 hours for submission readiness, recording, upload and verification. Skip optional work first. |

Reference documentation for rechecking provider policies and service limits includes [NOAA GHCNh](https://www.ncei.noaa.gov/products/global-historical-climatology-network-hourly), [AWS Open Data](https://registry.opendata.aws/noaa-ghcnh/), [Open-Meteo terms](https://open-meteo.com/en/terms), [OSRM routing policy](https://routing.openstreetmap.de/about.html), [OSM licensing](https://www.openstreetmap.org/copyright), [OSM tile policy](https://operations.osmfoundation.org/policies/tiles/), [Lambda quotas](https://docs.aws.amazon.com/lambda/latest/dg/gettingstarted-limits.html) and [DynamoDB constraints](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Constraints.html).

## Hackathon compliance and submission

Follow the [Winter Hacks overview](https://www.wemakedevs.org/aws/winter) and [official rules](https://www.wemakedevs.org/aws/winter/rules). Development runs from December 17, 2026 at 8:00 AM IST through the end of Sunday, December 20, 2026 at midnight IST. Finish and submit early. Preserve genuine event-window work. The user confirmed registration, AWS Builder Center student verification and event check-in at Phase 0.4.

The organizers accept functional local AWS tooling. WinterRoute AI additionally requires verified AWS cloud deployment. Show how AWS actually runs the application in the video. Judges see the submitted demonstration, so show tested functionality and measured outcomes.

Submit one entry through the event form with the public GitHub repository, a short writeup covering the problem, build and AWS integration, and a public or unlisted YouTube video **under three minutes**. Disclose OpenAI Codex and every other AI coding tool used in the writeup. Credit third-party work and verify permitted use. Check links while signed out.

Show the original plan, real route and weather, historical fog exposure, forecasts, estimated delays and affected shipments. Evaluate routes and departure windows, show fleet reallocation and the proposed revision, explain trade-offs, compare calculated results, demonstrate human review and approval, and show functional AWS integration. Clearly identify cached, simulated and estimated content.

## Phase completion report

At the end of every phase or authorized subphase, report each item, including empty or untested categories. Redact sensitive values.

1. Phase objectives
2. Completed tasks
3. Files created or modified
4. Dependencies installed
5. Commands executed
6. Tests performed
7. Actual test results
8. Known limitations
9. Remaining issues
10. Acceptance criteria status
11. Final phase verdict
12. Recommended next step

Stop after reporting and wait for the user's explicit authorization before the next phase.
