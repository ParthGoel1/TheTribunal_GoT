# Tribunal

**Seven AI participants. Three independent judgments. One human decision.**

Tribunal is a cognified web application developed for Plaksha University's Agentic Software Engineering course by Parth Goel. Its fixed case asks whether Jon Snow was justified in killing Daenerys Targaryen, based on the information available to him at the time.

> The application supports moral and political deliberation; it does not determine a correct moral answer or issue a legal judgment.

**Status:** app shell, case briefing, trial setup and the seven-role pipeline, using placeholder models and a fake model. Trials can be stored, retried and recovered, but not started from the interface yet.  
**Live application:** https://tribunal-6rzy.onrender.com (early preview, without the case text or trials; the first visit after a quiet period can be slow).

## How the Tribunal works

1. Review the official charge sheet (TRB-JS-001).
2. Select a model configuration and explicitly start a trial.
3. Four independent advocates present defence and prosecution arguments.
4. Three independent judges apply separate philosophical frameworks to the charge sheet and all four arguments.
5. Inspect the individual verdicts, supporting reasoning, uncertainty, time and cost.
6. Make your own judgment, optionally record it, revisit past trials and compare configurations.

No majority vote, composite verdict or machine-recommended final decision is generated.

## Execution modes

| | Version 1 | Version 2 |
|---|---|---|
| Models | One | Seven distinct |
| Role invocations in a fresh successful trial | Seven | Seven |
| Profiles and case | Identical | Identical |
| Workflow and output formats | Identical | Identical |

Retries can add paid calls. If opted-in historical argument recovery is used, the output and source are explicitly marked; recovered runs are not treated as fully fresh trials. Replays do not call an LLM. Reruns create new records with their saved configuration and immutable prompt/case snapshot.

| Advocates | Judges |
|---|---|
| Jon Snow — Defence | A — Duty and Right (Kant-inspired) |
| Tyrion Lannister — Defence | B — Harm and Liberty (Mill-inspired) |
| Daenerys Targaryen — Prosecution | C — Power and Responsibility (Arendt-inspired) |
| Grey Worm — Prosecution | |

## Architecture

```text
React + TypeScript (browser)
          |
    FastAPI REST API
          |
    Validate / authorize / budget gate
          |
    4 independent advocates  -> validate all arguments
          |
    3 independent judges     -> validate separate judgments
          |
    Human judgment (optional, separate)
          |
    PostgreSQL: snapshots, trials, results, call ledger

All provider requests use the backend's shared OpenRouter adapter.
```

The app deploys as one container serving both the built frontend and the API, with PostgreSQL for trial records. The server owns execution, persistence and access control. The browser never receives the OpenRouter key. The inference workflow is fixed and uses native Python orchestration.

## Running the project

Currently available: service status, the case briefing, and a trial setup form that checks a configuration. Its models are synthetic placeholders, and starting a trial is disabled. **Show sample results** runs the seven-role pipeline with a fake model on an invented case; its text and verdicts mean nothing about the real case. **Sample to show** also offers retries, a trial in progress, a reused argument and three kinds of failure. The server can run stored trials with a fake model, but no feature starts one yet. OpenRouter is not used yet.

**Prerequisites:** [uv](https://docs.astral.sh/uv/) (it provides Python 3.12), Node.js 26, and Docker for the container.

### Development

Start the API:

```bash
cd backend && uv run uvicorn app.main:app --reload --port 8000
```

In a second terminal, start the frontend and open http://localhost:5173. It forwards `/api` requests to the API.

```bash
cd frontend && npm ci && npm run dev
```

### Case assets

The official case text is not in this repository. Without it the app runs, but the briefing reports that the case files aren't installed. With an authorized copy of the course pack, extract and verify it from `backend/`:

```bash
uv run python -m tools.extract_case PATH_TO_PACK.docx ../private-assets/trb-js-001
```

Then set `TRIBUNAL_ASSET_DIR` when starting the API:

```bash
TRIBUNAL_ASSET_DIR=../private-assets/trb-js-001 uv run uvicorn app.main:app --reload --port 8000
```

The files must match the hashes in `backend/app/case_manifest.json`. Do not make a server with these files publicly reachable until redistribution is permitted: `GET /api/case` has no sign-in yet.

### Database

The app runs without PostgreSQL; it then reports that trials can't be saved. To use a local database, start one:

```bash
docker run --detach --name tribunal-db --publish 127.0.0.1:55432:5432 --env POSTGRES_USER=tribunal --env POSTGRES_PASSWORD=local-only --volume tribunal-db:/var/lib/postgresql/data postgres:17-alpine
```

Create or update its tables, and repeat this whenever a migration is added:

```bash
cd backend && TRIBUNAL_DATABASE_URL=postgresql://tribunal:local-only@127.0.0.1:55432/tribunal uv run alembic upgrade head
```

Set the same `TRIBUNAL_DATABASE_URL` when starting the API. **Service status** then shows "Trial storage is ready". The password above is only for a database on your own computer. Back up a database that matters before migrating it. Structure, rules, failure handling and backups are described in [docs/database.md](docs/database.md).

### Container

```bash
docker build -t tribunal . && docker run --rm -p 8000:8000 tribunal
```

Then open http://localhost:8000. Supported settings are listed in [.env.example](.env.example).

### Checks

Backend tests need Docker running: they start a disposable PostgreSQL and remove it afterwards. To use another server, set `TRIBUNAL_TEST_DATABASE_URL`; the tests create and drop only their own databases there.

```bash
cd backend && uv run pytest && uv run ruff check . && uv run ruff format --check .
```

```bash
cd frontend && npm test && npm run build
```

```bash
./scripts/smoke_container.sh
```

For a deployed instance, demos published by the owner will be public; live execution and private trial data will require an individual reviewer access code. An owner-funded $5 inference budget ($1 development, $3 hosted, $1 reserved) targets roughly ten live trials, subject to actual usage and model prices.

The official case asset pack is not included in this repository because redistribution permission has not been confirmed. Hosting is separate.

## Engineering and verification

| Document | Purpose |
|---|---|
| [spec.md](spec.md) | Product requirements, contracts, acceptance criteria and approved decisions |
| [CLAUDE.md](CLAUDE.md) | Agent instructions, TDD, guardrails and current state |
| [docs/decisions.md](docs/decisions.md) | Decisions, alternatives, approvals |
| [docs/contracts.md](docs/contracts.md) | What is checked in model output, and what needs human review |
| [docs/database.md](docs/database.md) | Trial records, retries, interrupted trials, migrations, backup and recovery |
| [docs/design.md](docs/design.md) | Visual direction, design rules and foundations |
| [docs/hosting.md](docs/hosting.md) | Hosting options, prices and recommendation |
| [docs/verification.md](docs/verification.md) | Real build turns, test results, live evaluations, limitations |

Development uses bounded agent turns with a Git commit before each run. TDD is used for deterministic behavior, fake model responses for repeatable testing, PostgreSQL integration and browser checks for full workflows, and explicit budgeted live evaluations for AI quality. No tests are claimed to pass before they are actually run.

The public repository and verified deployed application form the course submission. Customer decisions and the specification-to-verification chain are recorded in the repository. The owner reports an extended deadline of approximately one week; the exact updated date is to be confirmed.

Source: official updated Jon Snow asset pack, course documentation/lecture decks and customer-approved scope. Use course material only as authorized. Do not commit secrets or private correspondence.
