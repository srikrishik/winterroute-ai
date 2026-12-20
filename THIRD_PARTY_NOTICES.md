# Third-Party Notices and Acknowledgements

WinterRoute AI is licensed under the MIT License.
Third-party software, datasets and services remain
subject to their respective licenses and usage terms.

## 1. Frontend software

| Component | License |
| --- | --- |
| React and React DOM | MIT |
| Vite | MIT |
| Tailwind CSS | MIT |
| Recharts | MIT |
| Leaflet | BSD-2-Clause |
| D3 components | ISC / BSD-3-Clause |
| Redux Toolkit | MIT |
| Babel | MIT |
| Rollup | MIT |
| esbuild | MIT |
| Lightning CSS | MPL-2.0 |
| Playwright | Apache-2.0 |
| caniuse-lite | CC-BY-4.0 |
| graceful-fs | BlueOak-1.0.0 |
| victory-vendor | MIT AND ISC AND BSD-3-Clause |

## 2. Python software

| Component | License |
| --- | --- |
| Python | PSF License |
| Google OR-Tools | Apache-2.0 |
| Boto3 and Botocore | Apache-2.0 |
| NumPy | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| Pandas | BSD-3-Clause |
| Pydantic and Pydantic Core | MIT |
| HTTPX and HTTPCore | BSD-3-Clause |
| AnyIO | MIT |
| Protobuf | BSD-3-Clause |
| Certifi | MPL-2.0 |
| urllib3 | MIT |
| python-dateutil | BSD-3-Clause |
| pytz | MIT |
| tzdata | Apache-2.0 |
| typing_extensions | PSF-2.0 |
| Pytest | MIT |
| Pygments | BSD-2-Clause |

## 3. Infrastructure and development tools

- AWS SAM CLI: Apache-2.0.
- AWS Lambda: subject to applicable AWS service terms.
- DynamoDB Local: subject to applicable AWS software
  license and usage terms.
- Docker Engine: Apache-2.0.
- Node.js: MIT, with additional third-party notices.

Official resources:

- https://github.com/aws/aws-sam-cli
- https://aws.amazon.com/service-terms/
- https://aws.amazon.com/dynamodb/
- https://github.com/moby/moby
- https://github.com/nodejs/node

## 4. Data sources and external services

### OpenStreetMap

Copyright OpenStreetMap contributors.

Road and geographic data are provided under the
Open Database License (ODbL).

- https://www.openstreetmap.org/copyright
- https://operations.osmfoundation.org/policies/tiles/

### OSRM and FOSSGIS

Routing geometry, distances and baseline durations
are obtained through the FOSSGIS OSRM routing service.

OSRM software is licensed under BSD-2-Clause.
Hosted routing remains subject to provider policies.

- https://github.com/Project-OSRM/osrm-backend
- https://routing.openstreetmap.de/about.html

### Open-Meteo

Weather forecasts are provided by Open-Meteo.
Weather data is licensed under CC BY 4.0.

WinterRoute AI derives visibility risk, route exposure
and modeled travel-time estimates from these forecasts.

Hosted API access remains subject to applicable
usage limits and commercial-use terms.

- https://open-meteo.com/
- https://open-meteo.com/en/terms
- https://creativecommons.org/licenses/by/4.0/

### NOAA NCEI

Historical weather observations are obtained from the
NOAA National Centers for Environmental Information
Global Historical Climatology Network Hourly dataset.

Dataset license: CC0 1.0.

WinterRoute AI derives historical visibility statistics,
fog frequencies and station coverage from these records.

- https://registry.opendata.aws/noaa-ghcnh/
- https://creativecommons.org/publicdomain/zero/1.0/

## 5. License scope and redistribution

The MIT License applies to original WinterRoute AI
software and documentation that the copyright holder
has the right to license.

It does not replace third-party licenses, copyright
notices, attribution requirements or service terms.

The software tables above summarize selected dependencies
using available package metadata. They are not an
exhaustive redistribution compliance inventory.

Exact dependency versions are recorded in:

- backend/requirements.txt
- requirements-dev.txt
- frontend/package.json
- frontend/package-lock.json

Anyone redistributing dependencies, bundled applications
or container images must preserve applicable upstream
license texts, copyright notices, required source-code
availability and other redistribution obligations.

See docs/data-integration.md for detailed data provenance,
attribution, transformations and provider usage policies.

All third-party trademarks remain the property of their
respective owners. No endorsement is implied.
