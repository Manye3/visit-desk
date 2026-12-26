# Visit Desk

Visit Desk helps a dispatcher confirm home appliance repairs in Hindi and English, recover cancelled slots and keep unresolved visits off the dispatch list. Try the text simulator with ten visits, three technicians and four waiting customers. It uses fictional data and never dials a phone.

[Three-minute demo](https://github.com/Manye3/visit-desk/raw/refs/heads/main/docs/VisitDesk_Demo.mp4) · [Dispatch flow](docs/flow.md) · [Integration design](docs/integration.pdf) · [Scenario results](docs/results.md) · [Sample data](examples/training.jsonl)

[Hindi confirmation](https://aws.smith.langchain.com/public/864a7b71-6855-4df9-84fc-287a7db7dc98/r) · [Simulated timeout](https://aws.smith.langchain.com/public/ca285792-6e22-4982-9e2c-0b7cd02596e4/r) · [Live verification](https://github.com/Manye3/visit-desk/actions/runs/51994182673)

The captioned demo starts with the local simulator. At **2:02** it switches to a [separate connected run](https://github.com/Manye3/visit-desk/actions/runs/51991851395) with the same sample cases before dispatcher intervention. The PostgreSQL schedule appears at **2:14** and the MongoDB document and handoff query at **2:30**.

A reservation stays occupied until a cancellation or a successful move. Only **confirmed** visits are ready for dispatch.

## Run the connected application

Use Docker Compose v2 with Linux containers. From the repository root, create a local `.env` from `.env.example`. In PowerShell use `Copy-Item .env.example .env` on a fresh checkout.

1. Set `DESK_MODE=live`, `GEMINI_MODEL` to a Gemini model available to your account with structured output, and `GOOGLE_API_KEY` to the corresponding key.
2. For the trace demonstration, set `LANGSMITH_TRACING=true`, `LANGSMITH_API_KEY` and a project name. Set `LANGSMITH_ENDPOINT` to match your workspace, for example `https://apac.api.smith.langchain.com` for APAC or `https://eu.api.smith.langchain.com` for the EU. The demo needs both read and write access. A tracing-only key cannot verify or share runs. Use synthetic replies only. Leave tracing disabled for local work.
3. Run the commands below. Docker supplies the database URLs inside the network.

```sh
docker compose up -d --build
docker compose logs -f web
```

Open [Visit Desk](http://127.0.0.1:8080) or the [API explorer](http://127.0.0.1:8080/docs). After changing the environment, run `docker compose up -d --force-recreate web`. Use `docker compose down` to stop. The two volumes persist.

| Mode | Conversation flow | Stores | Credentials |
|---|---|---|---|
| live | LangGraph, LangChain, Gemini extraction and retrieved answers | PostgreSQL and MongoDB | Gemini, optional LangSmith |
| graph | LangGraph with deterministic text rules | PostgreSQL and MongoDB | None by default |
| offline | Same decision functions, local text rules, no graph runtime | SQLite | None |

Compose defaults to **graph** if no mode is supplied. Use it to check both databases before enabling Gemini. Direct Python startup defaults to **offline**. The mode label at the top of the UI shows which path is in use.

## Quick local preview

Use Python 3.12. These are the PowerShell commands for a clean checkout.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-offline.txt
.\start-local.cmd
```

On macOS or Linux, create a virtual environment, activate it and run `python -m pip install -r requirements-offline.txt` followed by `DESK_MODE=offline python -m app`. The address is the same as above. With an existing Python environment containing the requirements, `python -m app` is sufficient. Installation requires package access. The local preview runs without external services once installed.

## Try a call

- Select Anu Sharma, press **1** and ask “What is the inspection fee?” The answer uses P01. Then send **फ्रिज ठंडा नहीं हो रहा है, मेट्रो गेट 2 के पास, सुबह 9 से 11 बजे।** Open the structured data to inspect the extraction.
- Select Ravi Jain and press **2**. Neha accepts the newly available 9 am slot. Open Schedule to see the same technician with a different customer.
- To try a move on a fresh run, select Ravi, press **3** and send **Water leak, near City Park, 4 to 6 pm**. The old slot is released only after the change succeeds.
- **Run sample day** submits predefined replies for untouched visits through the normal API. **New day** creates an isolated copy for tomorrow. Save the current URL to revisit a specific run.
- **Review** lists handoffs with urgent cases first. A dispatcher can keep the hold with a note, verify cancellation or enter verified details to resolve it. For Kabir use **Water leak, near City Park, 11 to 1 pm**. The simulator assumes the operator has already verified the facts. It cannot assess an appliance hazard.

## Decisions and storage

The [flow diagram](docs/flow.md) shows the graph and the [one-page integration design](docs/integration.pdf) proposes a booking-platform connection. The external webhooks in that proposal are outside this simulator.

- **PostgreSQL** stores runs, customers and contact preferences, visits, technicians, waiting list, call responses and reservations. Each run is a separate simulated service day. A unique key on run, technician and time window covers holds and confirmations. A second key limits each visit to one reservation. The schedule query joins these reservations to visit status. There is no second schedule to drift out of sync.
- **MongoDB** stores one document per turn with transcript input, reply, extracted fields when available, decision, reason and handoff status. The event ID is its document key. SQL retains the input and decision so a failed projection can be replayed. Unsent rows are retried at startup, after a new event or from the footer. Replaying them never books a second appointment.
- **Concurrency** uses a short lock on the run during writes. External model calls happen before that lock. Inside the transaction the service rechecks event identity, visit version and capacity. A retry with the same event ID returns the original outcome. Conflicting reuse returns 409. Different simulated days can write independently in PostgreSQL.
- **Handoff** uses a persisted review stage. Each event is a new graph invocation. The same visit thread continues on a dispatcher action, even after restart. A person can resolve one case while other calls proceed.
- **Retrieval** matches bilingual aliases in [the FAQ and price list](app/faq.json). Live mode sends the retrieved row and question to Gemini through LangChain. The model must confirm coverage and return the matching source ID. The agent then quotes the stored answer verbatim. Ambiguous or unsupported questions go to review. A visit fee cannot substitute for a repair estimate.
- **Failure policy** keeps a hold on no answer, uncertain availability, an unavailable slot or invalid model output. One invalid key gets a retry. Repeated uncertainty leads to review. Hazard and opt-out flags are independent. The waiting list uses insertion order for eligible customers and pre-scripted acceptance or decline.

## Tests and evidence

```sh
python -m pytest -q
python -m scripts.evidence
docker compose exec -T -e TEST_STACK=1 web python -m pytest -q -p no:cacheprovider
```

The first two commands run in the Python environment at the repository root. The last runs inside a connected Compose stack and adds a LangGraph test with both real databases and deterministic replies. It creates a separate run. The stack test skips unless explicitly enabled. The included workflow runs this check on GitHub. The [recorded results](docs/results.md) come from local rules and SQLite. [Ten JSONL pairs](examples/training.jsonl) use the extraction schema. No model was trained.

### Database demonstration

Start a fresh sample day and use the same run for the two queries. Use PowerShell for these commands.

```powershell
docker compose exec -T postgres psql -U desk -d repair -c "\dt" -c "\d reservations"
Get-Content docs/schedule.sql -Raw | docker compose exec -T postgres psql -U desk -d repair
Get-Content docs/review.js -Raw | docker compose exec -T mongo mongosh repair_desk --quiet
```

[PostgreSQL query](docs/schedule.sql) lists the latest day by technician and hour. [MongoDB query](docs/review.js) prints a saved document and historical handoffs from the most recently active run. Refresh pending sync before comparing results. A resolved case stays in the historical log.

### LangSmith demonstration

This repository's workflow uses the AWS US host `https://aws.api.smith.langchain.com`. If you use a different region, set the repository variable `LANGSMITH_ENDPOINT` to your workspace's API host. Local Compose reads the endpoint from `.env`.

In live mode with tracing enabled, run `docker compose exec -T web python -m scripts.traces`. It creates a fresh mock day, verifies a Hindi confirmation using Gemini, checks the English inspection fee against P01 and deliberately injects a provider timeout. The failure must reach LangSmith while the booking service keeps the original reservation for human review. Each graph run uses the event UUID for correlation.

The command keeps traces private by default. Add `--share` to make just the confirmation and timeout traces viewable by link. The Connected demo workflow provides the same choice on manual runs of main. It requires the two repository secrets `GOOGLE_API_KEY` and `LANGSMITH_API_KEY`. Use only synthetic inputs. An optional `GEMINI_MODEL` variable selects a different supported model.

## Boundaries

This is a local, single-operator exercise. There is no authentication, speech recognition, automatic outbound calling or production webhook receiver. Keep the UI on loopback. The local parser recognises a limited vocabulary and explicit numeric time ranges. Live mode also requires a verifiable window. Human review covers unsupported wording. A fresh run is a new fictional customer population. Persistent consent across real service days would need the booking platform’s permanent customer IDs. Production use would also need access controls, audit retention limits and an independent sync worker.
