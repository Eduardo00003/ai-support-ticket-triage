# AI Support Ticket Triage Service

[![Tests](https://github.com/Eduardo00003/ai-support-ticket-triage/actions/workflows/tests.yml/badge.svg)](https://github.com/Eduardo00003/ai-support-ticket-triage/actions/workflows/tests.yml)

A working support-triage portfolio project built with **Python, FastAPI, SQLite, Amazon Bedrock, pytest, and an AWS Lambda adapter**. Includes a browser dashboard, validated categories and summaries, suggested troubleshooting steps, persistent local ticket tracking, and bounded retries.

**Runs locally without AWS credentials.** The default `demo` provider uses transparent deterministic rules. The optional Bedrock provider calls the real Converse API when configured. AWS inference and cloud deployment have not been performed for this project.

## Run locally

Requires Python 3.11 or later.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.lock
pip install --no-deps -e .
uvicorn app.main:app --reload
```

Open **http://127.0.0.1:8000** for the dashboard or **http://127.0.0.1:8000/docs** for interactive API documentation. Submit a ticket such as “Duplicate charge” / “My subscription was charged twice this month.” No `.env` file is required for demo mode. Optional settings are listed in `.env.example`.

The dashboard saves each ticket first and then requests processing. Reloading the server preserves tickets in `data/tickets.db`. Failed or queued tickets can be processed from the queue. An interrupted processing lease expires after three minutes and can then be reclaimed. There is no background worker; pending tickets require an explicit process request.

## What has actually been measured

| Check | Observed result | Scope |
|---|---|---|
| Label agreement | 48/50 (96%) | Offline demo rules on a fixed synthetic fixture |
| Injected failures | 15/15 cases preserved submitted ticket contents | Five failure types at three retry positions |
| Human review-time reduction | Not measured | Interactive trial recorder provided |
| Amazon Bedrock inference | Not run | Adapter contract tested with a mock client |
| AWS Lambda | Local HTTP API adapter smoke test | SAM template included; not deployed |

`data/synthetic_tickets.json` contains 50 synthetic tickets with author-assigned reference labels (10 per category). Labels were created for this project, not independently annotated by human evaluators. The fixture and rules are both part of the project: **96% is not a held-out benchmark or evidence of generalization**. Two natural-language requests fall outside the vocabulary covered by the simple rules; see every prediction in [`reports/evaluation.json`](reports/evaluation.json).

The original résumé figures of 90% agreement and a 60-to-25-second reduction are not claimed as measured outcomes here. Do not describe this as a completed AWS deployment.

## API

```bash
# Returns a durable local record with status "queued".
curl -s http://127.0.0.1:8000/tickets \
  -H 'Content-Type: application/json' \
  -d '{"subject":"Duplicate charge","description":"My subscription was charged twice this month."}'

# Replace TICKET_ID with the returned id.
curl -s -X POST http://127.0.0.1:8000/tickets/TICKET_ID/process
curl -s http://127.0.0.1:8000/tickets/TICKET_ID
curl -s 'http://127.0.0.1:8000/tickets?limit=20&offset=0'
```

A `201` submission response means SQLite committed the ticket. Processing failures return the saved ticket with `status: failed` and a sanitized exception type. Invalid submission payloads receive `422` and are not accepted as tickets. Provider results must match the Pydantic schema before they are stored as completed.

Categories: `billing`, `account`, `technical`, `feature_request`, `general`. Priorities: `low`, `medium`, `high`. Demo priority is a simple rule; all generated suggestions require human review.

Set `TRIAGE_API_KEY` to require an `X-API-Key` header on all ticket endpoints. The dashboard accepts this key in memory. The health endpoint, static dashboard, and API schema are public. Local use binds to loopback by default. Shared deployments need HTTPS, authentication, rate limits, backups, and a ticket-data retention policy. There is no tenant isolation or per-user access control.

## Persistence and retry design

```mermaid
flowchart LR
    A[Submit valid ticket] --> B[(SQLite commit)]
    B --> C[Queued]
    C --> D[Explicit process request]
    D --> E[Atomic lease]
    E --> F[Demo rules or Bedrock]
    F --> G{Schema valid?}
    G -->|Yes| H[Completed + result]
    G -->|No / provider error| I[Bounded retry]
    I -->|Attempts remain| F
    I -->|Exhausted| J[Failed + original ticket retained]
    J --> D
```

Each process request allows up to three attempts with exponential delays. SDK automatic retries are disabled to avoid multiplying the retry budget. Attempts are recorded cumulatively. SQLite conditional updates prevent two requests from claiming the same active ticket. A lease token prevents a stale worker from overwriting a newer worker's result. Process restarts retain queued and failed records; expired processing leases can be reclaimed. Completed tickets are not reprocessed. Repeated submissions create new tickets; submission idempotency is not implemented.

Persistence covers accepted tickets during application/provider failures on an intact local disk. It does not cover disk loss, a failed database commit, or ephemeral Lambda storage. Unexpected provider exceptions are retained as failed records, but process termination requires lease recovery.

## Tests and evaluation

```bash
pytest -q
ruff check .
python scripts/evaluate.py
```

The 15 failure cases cover timeouts, API exceptions, missing output fields, invalid categories, and empty troubleshooting steps. Each failure is injected once, twice, and through all three attempts. Tests verify ticket content survives, retry counts remain bounded, and exhausted tickets can recover on a later process request. Additional tests cover restart persistence, request validation, authentication, pagination, lease recovery, stale-worker protection, the Bedrock request contract, and Lambda event adaptation.

Record real review sessions:

```bash
python scripts/time_review.py --mode baseline --count 20
python scripts/time_review.py --mode assisted --count 20
```

The recorder reveals each ticket, measures elapsed time until you enter a category after reviewing next steps, and appends raw observations to `reports/timing.csv` (git-ignored). It reports the median for that session. Assisted trials use demo output. For a credible study, define the review task consistently, counterbalance the order across reviewers, assess answer quality, and account for familiarity with repeated tickets. No timing data is fabricated or bundled.

## Optional Amazon Bedrock

Configure AWS credentials using the standard AWS credential chain; do not put secrets in source control. Use a model/inference profile available in your region that supports Converse tool use and forced tool choice.

```bash
export TRIAGE_PROVIDER=bedrock
export TRIAGE_MODEL_ID='your-enabled-model-or-inference-profile-id'
export TRIAGE_AWS_REGION=us-east-1
uvicorn app.main:app
```

The AWS identity needs `bedrock:InvokeModel` on the relevant resource(s). Account/model access and permissions must be configured separately. Inference incurs AWS charges. The provider sends ticket text to AWS and requests the `record_triage` tool with the same JSON schema used by local validation. It never silently falls back to demo mode. A missing model ID fails startup; inference errors produce retained failed tickets.

To measure the real provider after configuring access:

```bash
python scripts/evaluate.py --provider bedrock --output reports/bedrock-evaluation.json
```

See the [AWS Converse API reference](https://docs.aws.amazon.com/boto3/latest/reference/services/bedrock-runtime/client/converse.html) for model-specific tool support. Mock contract tests cannot establish live AWS interoperability.

## Optional Lambda demo

`template.yaml` packages the FastAPI app through Mangum for an API Gateway HTTP API. With AWS SAM installed and an AWS account configured:

```bash
sam build
sam deploy --guided
```

Supply an API key of at least 24 characters when prompted. Default provider is `demo`; select `bedrock` and supply a model ID plus its authorized ARN for real inference. Cross-region inference profiles may also need permissions on their underlying model ARNs; extend the IAM policy to the exact resources you use.

**The Lambda template writes SQLite to `/tmp` for demonstration only.** Data can disappear on environment replacement, and separate execution environments do not share the database—even with reserved concurrency set to one. API Gateway may time out before synchronous processing finishes; retries are bounded but the HTTP request duration is not guaranteed to fit the gateway limit. Do not use this template for durable production ticket intake. Replace SQLite with a shared durable store such as DynamoDB or RDS and use an asynchronous queue/worker before production deployment. AWS also cautions against writable shared SQLite on network filesystems in its [FastAPI Lambda example](https://aws.github.io/aws-lambda-web-adapter/examples/fastapi.html).

## Repository map

- `app/` — API, models, providers, SQLite repository, retry service, dashboard
- `tests/` — functional and injected-failure tests
- `data/` — synthetic labeled fixture; local database is ignored
- `scripts/` — reproducible evaluation and real timing recorder
- `reports/` — checked-in demo evaluation
- `template.yaml` — optional, undeployed Lambda demo
- `.github/workflows/tests.yml` — lint, tests, and demo evaluation on Python 3.11 and 3.13

## Honest résumé wording

> Built a Python/FastAPI support-ticket triage service with SQLite persistence, structured-output validation, and an optional Amazon Bedrock adapter; achieved 96% agreement on 50 synthetic fixture tickets using an offline rules-based demo.
>
> Preserved submitted tickets across 15 injected provider and validation failure cases using bounded retries and persistent status tracking; included a locally tested Lambda adapter and deployment template.

Add review-time savings, Bedrock accuracy, or deployment claims only after running and recording those experiments.

## License

MIT. See [LICENSE](LICENSE).
