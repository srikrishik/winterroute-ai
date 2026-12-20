# WinterRoute AI submission packet

## Entry fields

| Field | Value |
| --- | --- |
| Project | WinterRoute AI |
| Theme | Winter Safety & Commute |
| Repository | [srikrishik/winterroute-ai](https://github.com/srikrishik/winterroute-ai) |
| Demo video | Add the public or unlisted YouTube URL after recording and upload |
| AWS environment shown | AWS SAM CLI with Python Lambda and DynamoDB Local |
| Deployment scope | Local AWS demonstration |
| AI coding tools | OpenAI Codex in VS Code and ChatGPT. |

The event closes at the end of December 20, 2026 IST (18:30 UTC). The entry includes a public GitHub repository, a short writeup, and a public or unlisted YouTube video under three minutes. The event accepts an AWS SAM CLI demo that shows the application working. [Event overview and deadline](https://www.wemakedevs.org/aws/winter) · [Official rules](https://www.wemakedevs.org/aws/winter/rules)

## Writeup

Small dispatch teams can lose delivery time when winter fog hits a highway during the festive rush. WinterRoute AI helps a dispatcher on the Delhi–Ambala corridor understand when visibility could slow a delivery, compare routes and departure times, and choose a feasible vehicle allocation before approving a revised plan.

The control center combines road routes from OpenStreetMap and FOSSGIS OSRM, recent Open-Meteo forecasts when available, and five winters of NOAA station observations. It separates forecast risk from historical station coverage. A Python model estimates segment travel times, and Google OR-Tools CP-SAT allocates simulated shipments subject to vehicle capacity, availability and mandatory deadlines. The workbench compares the conventional and optimized results on the same inputs and shows modeled lateness, exposure and unassigned shipments. A reviewer decides whether a proposed revision becomes active.

The demonstrated application runs Python Lambda locally through AWS SAM CLI and persists snapshots, dispatch records and plan decisions in DynamoDB Local. The video demonstrates the local AWS workflow. ETA and delivery counts are model estimates. The fleet, shipments and named disruption are simulated. OpenAI Codex was used for AI-assisted development, implementation, debugging and testing. ChatGPT was used for project planning, architectural guidance, troubleshooting and documentation. I directed the development process, made project decisions and tested the resulting application.

Data credits are in the [data runbook](data-integration.md). See the [README](../README.md) for setup and the [model methodology](intelligence.md) for assumptions.

## Record the demo in about 2:45

Before recording, start the local workbench and confirm health. Open a new session and run one scenario to warm the Lambda. Use the genuine provider snapshot if it is usable. With expired weather, display the age and Unknown state, run the labelled hypothetical comparison and show the blocked live approval path. An approval recording from a disposable test stack must carry a visible **Simulated forecast fixture** caption throughout that segment. Keep the proof of local AWS execution visible.

| Time | Screen and action | Narration |
| --- | --- | --- |
| 0:00–0:16 | **Overview**. Show both roads, three vehicles, eight shipments and forecast freshness. With an active plan, show its revision or delivery metrics. | “A small Delhi–Ambala dispatch team has eight simulated festive shipments and three vehicles. Fog can change which plan still fits the delivery commitments.” |
| 0:16–0:43 | **Route intelligence**. Select the alternative and inspect a segment. Show forecast provenance and valid time or the unavailable state. Compare departures and point out waiting and expected arrival. | “These are actual OSRM car routes. The model matches hourly visibility to estimated traversal and carries the resulting delay into the next segment. Missing coverage leaves the risk unknown.” |
| 0:43–1:00 | **Historical weather**. Select a winter and 08:30 IST. Show station-hour counts, sparse coverage and the historical overlay. | “Here are five winters of NOAA station observations. Low visibility and reported fog have separate counts, and the map shows gaps in station support.” |
| 1:00–1:35 | **Scenarios → Hypothetical → Primary route disruption**. Run, then show assignments and reasons. | “With the primary route blocked in this simulation, CP-SAT evaluates eligible departures and assigns loads subject to vehicle availability, capacity and deadlines.” Read the assigned and unassigned counts actually displayed. |
| 1:35–1:56 | **Analytics**. Compare conventional and optimized delivery counts, time, exposure and distance. | “Both cases use the same shipments and disruption. Read assigned counts alongside travel time, so a shorter plan with dropped deliveries is visible.” Point out one actual change and one unchanged or worse result when shown. |
| 1:56–2:28 | **Replanning**. With usable inputs, show the active plan, add a route restriction, generate a proposal, inspect affected shipments, and approve after review. Show rejection preserving the active revision if time permits. With expired weather, show the blocked proposal and that the active plan stays intact. | “A proposal stays separate until the dispatcher reviews it. A missing forecast can block a live revision.” |
| 2:28–2:45 | **Status** and local SAM terminal. Show a successful browser request and the DynamoDB Local health check. Explain the local AWS integration. | “The browser reaches Python Lambda through the AWS SAM local API. DynamoDB Local stores the prepared data and plan decisions. This demonstration runs locally using AWS SAM CLI.” |

## Screenshot checklist

- [ ] Overview showing the corridor, operational counts and forecast state.
- [ ] Route intelligence with two routes, segment legend, timestamps and source.
- [ ] Historical weather with the selected hour or winter, station count or coverage and separate historical overlay.
- [ ] Scenario inputs showing the hypothetical label, followed by assignments and reasons.
- [ ] Analytics showing both assigned and unassigned counts and at least one time or risk trade-off.
- [ ] Replanning showing the active and proposed states, approval or rejection, or the explicit expired-weather failure. Label simulated weather fixtures when used.
- [ ] Status page and a cropped SAM terminal showing the local runtime and DynamoDB Local response. Review frames for account identifiers, operator information, tokens and paths or logs that contain private data.

## Final submission checklist

- [ ] Review the final Git diff and choose the exact files to publish. Preserve the event-window commit history.
- [ ] Obtain approval before committing, pushing, uploading or submitting.
- [ ] Confirm AI tool disclosures with the participant and verify the final GitHub revision in a signed-out browser.
- [ ] Upload the video to YouTube as public or unlisted, confirm its runtime is under three minutes and test playback while signed out.
- [ ] Paste the repository, video URL and writeup into the event form. Verify the submission receipt.
