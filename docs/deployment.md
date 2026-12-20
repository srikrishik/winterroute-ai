# Local AWS execution

## Local execution

The browser sends a same-origin request to Vite at `/api/health`. Vite removes the prefix and proxies to SAM at `127.0.0.1:3000/health`. API Gateway events invoke the Python handler. A successful read of the `health` key proves database connectivity, even for an empty table. The health endpoint cannot change records or start the diagnostic solver.

The host initializer uses `127.0.0.1:8000`. Lambda uses `http://dynamodb:8000` on the Compose network `winterroute-local`. The local adapter accepts only these two addresses and supplies dummy credentials. SAM sets `AWS_SAM_LOCAL=true`. The local wrapper isolates AWS config, disables metadata lookup and uses dummy keys for each command. Use the wrapper from the repository root. Keep the local network and both servers private.

The diagnostic events require exact direct invocation payloads in SAM local. The runtime probe maximizes `3x + 2y` with integers from 0 to 4 and `x + y <= 5`. The unique optimum is 14 at (4, 1). The storage probe writes a UUID-keyed item conditionally, reads it consistently, compares both fields, deletes it conditionally and verifies absence. This diagnostic model makes no transportation decisions.

## Deployment scope

The hackathon demonstration runs locally using AWS SAM CLI,
Python Lambda and DynamoDB Local.

No public cloud deployment is included in the final demonstration.
Keep the local API and database private.
