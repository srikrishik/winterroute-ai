# Local and cloud boundaries

## Local execution

The browser sends a same-origin request to Vite at `/api/health`. Vite removes the prefix and proxies to SAM at `127.0.0.1:3000/health`. API Gateway events invoke the Python handler. A successful read of the `health` key proves database connectivity, even for an empty table. The public API can neither change records nor start the diagnostic solver.

The host initializer uses `127.0.0.1:8000`. Lambda uses `http://dynamodb:8000` on the Compose network `winterroute-local`. The local adapter accepts only these two addresses and supplies dummy credentials. SAM sets `AWS_SAM_LOCAL=true`. The local wrapper isolates AWS config, disables metadata lookup and uses dummy keys for each command. Use the wrapper from the repository root. Keep the local network and both servers private.

The diagnostic events require exact direct invocation payloads in SAM local. The runtime probe maximizes `3x + 2y` with integers from 0 to 4 and `x + y <= 5`. The unique optimum is 14 at (4, 1). The storage probe writes a UUID-keyed item conditionally, reads it consistently, compares both fields, deletes it conditionally and verifies absence. This diagnostic model makes no transportation decisions.

## Phase 7 transition

Cloud deployment is mandatory after the local MVP is functional and tested. No cloud commands belong in the local setup.

1. Verify account, region, credits, service limits, hosting choices, pricing, usage and cleanup. Include storage for packaged artifacts, logs, API calls, database operations, hosting and data transfer. Target ₹0 additional expenditure. Obtain explicit approval before creating potentially chargeable resources.
2. Use a separately authorized SAM cloud configuration with a deployment identity. Never reuse the local wrapper or dummy credentials. The template defines a Python 3.12 x86_64 ZIP function, implicit REST API and on-demand DynamoDB table with a string partition key. Check the [Lambda package quotas](https://docs.aws.amazon.com/lambda/latest/dg/gettingstarted-limits.html) again before deploying. Measure the build including any layers and plan S3-backed artifact transport for a ZIP above 50 MiB.
3. Lambda uses its execution role and the stack's table reference when running in AWS. The local endpoint is ignored there. The current table permission is restricted to GetItem for the health key and the prepared-data namespace. The local operator publishes prepared snapshots using a loopback-only command. Design and verify a separate scoped cloud publishing identity in Phase 7. Add only justified permissions as business operations are implemented. Reassess authentication, allowed origins, logging and diagnostic isolation before any public release. Test authorized cloud writes and reads using the implemented application workflow.
4. Build the frontend for AWS hosting with a same-origin API path or a public HTTPS `VITE_API_BASE_URL` set to the API stage URL. Vite's local proxy is absent from the static build. Configure the proxy on the hosting service or explicitly permit the chosen frontend origin on the API. Never expose secrets through Vite.
5. Verify the deployed browser, API Gateway, Lambda and DynamoDB together. Rehearse the complete demo including human approval, record deployment evidence and security checks, update diagrams, verify costs and retain the tested local fallback.
