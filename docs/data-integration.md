# Phase 2 data integration

Delhi–Ambala is the initial configurable corridor. Its two roads come from the FOSSGIS OSRM car profile. Station observations support seasonal analysis around the corridor and do not measure road conditions. Phase 2 supplies data for later risk, ETA, departure and fleet models.

## Prepare and publish

Run from the repository root with the Phase 1 environment. If the old in-memory DynamoDB is still running, check every table and preserve any records before allowing Compose to replace it. The Phase 2 configuration keeps data on the project volume `winterroute_operations`. A one-time Compose service sets directory ownership for the image's UID 1000. It has no network access. DynamoDB itself runs as the image's non-root user and binds to 127.0.0.1 on the host.

```bash
docker compose up -d dynamodb
PYTHONPATH=backend .venv/bin/python scripts/init_db.py
.venv/bin/python scripts/prepare_history.py --verify-manual-snapshot
PYTHONPATH=backend .venv/bin/python scripts/publish_corridor.py --live \
  --capture-routes data/raw/routing/delhi-ambala.json \
  --capture-weather data/raw/weather/ambala.json
```

`--verify-manual-snapshot` applies to the supplied research snapshot. For other inputs omit it and inspect the reported coverage. The selected station files, all six year directories from the research, the station list and the NOAA PDFs are in `data/raw/noaa/`. The source copies in `/tmp` remain intact. Git ignores the raw files, prepared artifacts and provider cache. For another workstation place the appropriate station-year PSV files and station list under the same layout or pass `--input` and `--output`. The NOAA path is `s3://noaa-ghcnh-pds/hourly/access/by-year/{year}/psv/GHCNh_{station}_{year}.psv`. Public downloads use `aws s3 cp --no-sign-request --region us-east-1`. Credit NOAA National Centers for Environmental Information (NCEI) GHCNh. WinterRoute AI derives coverage, visibility and fog frequencies, hotspots and replay inputs from those observations. [NOAA data registry](https://registry.opendata.aws/noaa-ghcnh/) · [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/)

Use `--config` to select another validated corridor file. Use `--history` if its prepared summary is elsewhere. The initial simulation has one hub, three vehicles and eight shipments, with 4,000 kg capacity and 3,450 kg demand. Vehicle capacity is hard and targets are soft. `planning_start` is optional and accepts an ISO 8601 timestamp with an offset. The API derives UTC availability and delivery target times.

Reuse the active publication during an outage. Routes, station analysis and hypothetical simulations remain available after weather expiry. For a new local database, omit `--live` and supply `--capture-routes` to publish a geometry-and-history fallback. It can also be published when the active snapshot has no usable weather. A capture-only publication cannot replace an active usable forecast. The optional `--capture-weather` stores the original Ambala capture separately for inspection. Its timestamp is preserved and the capture is excluded from segment forecasting.

## Providers and freshness

- **Routing.** OSRM returns real GeoJSON road geometry, baseline distance, duration and per-edge annotations. Stable route IDs hash the geometry, and duplicate geometries collapse to one alternative. An absent alternative is reported explicitly. Endpoints and cache ages are operator configurable. Display © OpenStreetMap contributors, the ODbL link and a link to fix the map. Only the general car profile was verified. Public FOSSGIS use is limited to one request per second and light use. Refresh uses an identifiable user agent and at least 1.05 seconds between requests to the same origin. [FOSSGIS policy](https://routing.openstreetmap.de/about.html) · [OpenStreetMap licence](https://www.openstreetmap.org/copyright)
- **Segmentation.** Segment cuts follow cumulative OSRM edge distance, initially every 10 km. Along-edge interpolation inserts boundary and midpoint coordinates. Allocate edge time in proportion to its covered distance. Normalize distances and durations independently using authoritative route total divided by the raw annotation sum. Raw annotations and scale factors are retained. The final segment closes the duration residual. The totals must match within 0.000001 m and 0.000001 s. Duration discrepancies in this capture were 42.4 s and 49.9 s.
- **Weather.** The refresh deduplicates requested midpoints to five decimal places and requests up to 50 locations per batch. A response retains the requested coordinate and grid coordinate independently. It carries UTC timestamps, canonical units, nullable values, missing-hour counts per variable and model-derived current conditions. The default horizon is 72 hours. WinterRoute AI derives route exposure, risk bands and modeled ETA from Open-Meteo hourly values, without imputing visibility. The free hosted API is for qualifying non-commercial use and is subject to published limits. [Open-Meteo forecast API](https://open-meteo.com/en/docs) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) · [Hosted API terms](https://open-meteo.com/en/terms)
- **Map tiles.** Leaflet requests the official public tiles for interactive views with visible OSM attribution. The browser sends its normal user agent and referrer and respects the service's cache headers. Do not bulk-download or prefetch public tiles for offline use. The route geometry, markers, overlays and map controls render from the prepared data when tiles are blocked or disabled with `VITE_MAP_TILES_URL=off`. [OpenStreetMap tile usage policy](https://operations.osmfoundation.org/policies/tiles/)
- **Refresh and cache.** Requests and retries are bounded. The publisher serializes refresh runs locally, uses normalized endpoint and parameter keys, and honors Retry-After within the retry budget. Defaults are 24 hours fresh and at most seven days stale for routes, and 30 minutes fresh and at most six hours stale for weather. Weather payloads past their valid horizon are unavailable even within the cache age limit. The API reads a stored snapshot and recalculates age on each request. The source field records acquisition as live, HTTP cache or manual capture. A manually captured route can still be inspected when stale or unavailable and always carries provenance. Browser requests have no provider network path. Recheck provider terms and introduce an appropriate refresh scheduler and access controls during authorized later work.

## NOAA quality and coverage

The preparation script reads explicit PSV headers and preserves source URI, SHA-256, station coordinates and per-element source, quality and measurement codes. It converts visibility from km to m and wind from m/s to km/h. Five UTC winters run December 2021 to February 2026 with 10,824 hours per station. Monthly and seasonal coverage use UTC. The diurnal coverage breakdown uses Asia/Kolkata. Valid zero values count as observations.

Official visibility filtering uses P and quality 1 for sources 220, 221, 222, 223, 347 and 348. In the supplied snapshot all accepted visibility originates from 220 or 223. The documented legacy ISD group uses N and quality 1 or 5, except source 343 has no documented legacy quality code and is retained as unqualified. Other source codes are retained for inspection without adding them to the accepted denominator. Calculated and rejected values have distinct statuses. Count eligible input rows for the manual regression. Remove exact normalized duplicates from the report archive and choose the earliest accepted visibility report in each UTC hour, breaking ties by source and normalized record. This avoids counting several sub-hourly reports as extra hours. It also means a short visibility episode within an hour can be missed by the hourly series. The archive preserves the other reports.

Inspect MW, AW and AU slots 1–3 independently. The NOAA tables identify station fog, distant fog, preceding-hour fog, and obstructions such as mist, smoke, dust and haze. Preserve the original field and code, and keep calculated classifications distinct from accepted reports. Blank or unsupported quality codes stay unqualified. The Agra example `FG:45` with 600 m visibility includes calculated present weather. It does not by itself prove an accepted fog observation. The preliminary threshold is visibility below 1,000 m. It does not define road risk or imply fog. [GHCNh documentation](https://www.ncei.noaa.gov/products/global-historical-climatology-network-hourly)

| Station | Accepted visibility input records | Unique hours | Coverage |
| --- | ---: | ---: | ---: |
| Delhi IGI | 21,407 | 10,744 | 99.26% |
| Delhi Safdarjung | 4,053 | 3,793 | 35.04% |
| Ambala | 3,548 | 3,548 | 32.78% |
| Karnal | 369 | 369 | 3.41% |

The four corridor stations contribute 29,377 accepted input records and 18,454 unique station-hours. Karnal coverage is sparse. The history API includes approximate station-to-route distances from a station-centered local projection. It publishes coverage metadata only. The offline prepared `*.reports.ndjson.gz` and `*.hourly.ndjson.gz` files contain the normalized records. Their original raw data and the normalized time series stay outside the Lambda package.

## API and storage

The prepared-data routes return JSON and a snapshot version. The local editable logistics operation is documented in the [workbench runbook](ui-integration.md). The publisher prepares routes, logistics, forecast location records, historical coverage and the NOAA intelligence bundle before switching the active DynamoDB pointer. A live refresh with zero usable forecast locations fails without replacing the active publication. A partial refresh reuses still-usable records for matching points, retaining their retrieval times and age policies and labelling them as cached. Other gaps remain explicitly unavailable. Failed preparation or writes leave the previous pointer active. A retry can write the same content-versioned records again. Compression and bounded shards keep items below 400 KiB. Old publication versions are retained locally. The publisher targets DynamoDB Local only.

| Endpoint | Data |
| --- | --- |
| `/health` | Existing service and database read check |
| `/data/corridor` | Selected corridor and station configuration |
| `/data/routes` | Route IDs, provenance, totals and segment counts |
| `/data/routes/{route_id}` | GeoJSON, raw annotations, snapped waypoints and provenance |
| `/data/routes/{route_id}/segments` | Segmented shapes, midpoint coordinates, baseline totals and reconciliation |
| `/data/weather/{segment_id}` | Up to seven days of time-indexed weather for the segment, or explicit unavailability |
| `/data/weather-capture` | Optional historical Open-Meteo capture for Ambala |
| `/data/history` | Five-winter station coverage, classifications and prepared artifact metadata |
| `/data/logistics` | Simulated hub, fleet and shipments with optional `?planning_start=...` |

Run the SAM build and start commands from the README, then use `scripts/verify_corridor.py --require-forecast` while forecast snapshots are available. Use `--base-url http://127.0.0.1:3001` when running SAM on another local port. Run without `--require-forecast` for offline mode. Restart SAM after adding or changing event mappings. Stop containers with `docker compose down` to retain the named volume.
