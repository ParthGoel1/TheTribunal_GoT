# Tribunal

**Seven AI participants. Three independent judgments. One human decision.**

Tribunal is a cognified web application developed for Plaksha University's Agentic Software Engineering course by Parth Goel. Its fixed case asks whether Jon Snow was justified in killing Daenerys Targaryen, based on the information available to him at the time.

> The application supports moral and political deliberation; it does not determine a correct moral answer or issue a legal judgment.

**Status:** a signed-in reviewer can read the case, start a trial, watch it and replay it from their history. Seven real models are approved and were tested in live trials of both versions, and the hosted site uses them within a small budget. Everywhere else a fake model writes placeholder text by default. After reading a completed trial, a reviewer can record a private judgment of their own. They can also compare two of their trials, download a trial's records, and run a trial again. Nobody has run a rerun with real models yet. Publishing real trials is deferred. The [submission audit](docs/submission-audit.md) lists what is met and what isn't.  
**Live application:** https://tribunal-6rzy.onrender.com (the case and trials need a private access code; visitors can see the setup; the first visit after a quiet period can take about a minute).

## For the evaluator

1. **Open** https://tribunal-6rzy.onrender.com. After a quiet period the first page can take about a minute, because the free host sleeps.
2. **Sign in** with the access code that the project owner sent you privately. You need no API key and install nothing.
3. **Read the case** under **Case briefing**.
4. **Run a trial** under **New trial**. Keep the default models and start it once. You can close the page; the trial keeps running.
   - **Version 1:** one model plays all seven roles, one after another. The latest run took about three and a half minutes.
   - **Version 2:** seven different models. Recent runs took about half a minute.
5. **Read the results:** four arguments and three separate verdicts, with models, time and cost. Then record your own verdict under **Your judgment**, if you like.
6. **Look back** under **Your trials**, which starts empty because every reviewer sees only their own. Reopening a trial calls no model. Once two trials are completed, you can compare them.
7. **Download the records** as JSON under **Export and rerun**, below an ended trial.

Each reviewer can start five trials in 24 hours, and only one trial runs at a time on the whole site. If a provider refuses calls, a trial can fail; it is then shown as failed, never as a verdict. The [submission audit](docs/submission-audit.md) lists what is met and what isn't.

## Engineering decisions and development process

[Engineering decisions and reflection](docs/engineering-decisions.md)
explains how I approached the assignment, what I learned from two
Tribunal projects by other developers, how I supervised the coding
agents, and how intermediate audits changed the development plan. It also
covers a real failure during live testing, the resulting redesign,
and what I would do differently.

The supporting records are available in:

- [Project specification](spec.md)
- [Decision log](docs/decisions.md)
- [Agent-led Turn 7 audit](docs/audit-turn-7.md)
- [Verification history](docs/verification.md)
- [Personal evaluation of model responses](docs/owner-review.md)
- [Final submission audit](docs/submission-audit.md)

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

Retries can add paid calls. If opted-in historical argument recovery is used, the output and source are explicitly marked; recovered runs are not treated as fully fresh trials. Replays do not call an LLM. A rerun is a new trial with the same models, prompts and case. It is refused, with the reason, if any of these is no longer the same.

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

**Without signing in**, visitors can check a trial setup. While real models are off, they can also use **Show sample results**, which runs the seven-role pipeline with a fake model on an invented case. **Sample to show** also offers retries, a trial in progress, a reused argument and three kinds of failure. This needs no database. The hosted site uses real models, so it has no public samples.

**After signing in** with an access code, a reviewer has three pages: **Case briefing**, **New trial** and **Your trials**. A trial keeps running if its page is closed. Opening an earlier one never calls a model, and live trials can be read in simulation mode too. Below the results, **Your judgment** saves one optional, private verdict per trial. **Your trials** offers two completed trials for comparison: their verdicts, arguments, time, tokens and cost beside each other, without a winner or score. **Export and rerun**, below an ended trial, has two private JSON files and starts the same setup again after a confirmation that shows the cost. This needs PostgreSQL, and the case files for the briefing and trials.

**Real models** are off by default and on at the hosted site. Every trial there costs a little money, and the database refuses calls beyond the approved budget. Trial records are private. See [docs/inference.md](docs/inference.md).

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

The official case text is not in this repository. Without it the app runs, but signed-in reviewers see that the case files aren't installed and can't start trials. With an authorized copy of the course pack, extract and verify it from `backend/`:

```bash
uv run python -m tools.extract_case PATH_TO_PACK.docx ../private-assets/trb-js-001
```

Then set `TRIBUNAL_ASSET_DIR` when starting the API:

```bash
TRIBUNAL_ASSET_DIR=../private-assets/trb-js-001 uv run uvicorn app.main:app --reload --port 8000
```

The files must match the hashes in `backend/app/case_manifest.json`. Only signed-in reviewers can read them. Even so, do not make a server with these files publicly reachable until redistribution and access arrangements are confirmed.

### Database

The app runs without PostgreSQL, but then nobody can sign in. To use a local database, start one:

```bash
docker run --detach --name tribunal-db --publish 127.0.0.1:55432:5432 --env POSTGRES_USER=tribunal --env POSTGRES_PASSWORD=local-only --volume tribunal-db:/var/lib/postgresql/data postgres:17-alpine
```

Create or update its tables, and repeat this whenever a migration is added:

```bash
cd backend && TRIBUNAL_DATABASE_URL=postgresql://tribunal:local-only@127.0.0.1:55432/tribunal uv run alembic upgrade head
```

Set the same `TRIBUNAL_DATABASE_URL` when starting the API. The foot of the page then shows "Trial storage is ready". The password above is only for a database on your own computer. Back up a database that matters before migrating it. Structure, rules, failure handling and backups are described in [docs/database.md](docs/database.md).

### Reviewers

Create a reviewer and their access code. The code is shown once:

```bash
cd backend && TRIBUNAL_DATABASE_URL=postgresql://tribunal:local-only@127.0.0.1:55432/tribunal uv run python -m app.manage_reviewers add "Local reviewer"
```

Replacing, listing and revoking codes is described in [docs/api.md](docs/api.md). Use Chrome for local work, because Safari may refuse the secure session cookie on `http://localhost`.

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

GitHub Actions is set up to run the same checks and the container smoke test for every push to `main` and every pull request ([ci.yml](.github/workflows/ci.yml)). It uses invented fixtures, needs no secrets and calls no model.

To host the application, follow [docs/hosting.md](docs/hosting.md).

The case, live execution and trial data require an individual reviewer access code. No trial is public. Publishing real trials (FR-20) was deferred by the project owner, because the case and the answers may contain restricted course material. One OpenRouter key with a $5 limit is shared by development (at most $0.80) and hosted trials (at most $3, of which $0.50 is approved so far). Ten live trials were a target, not a quota.

The official case asset pack is not included in this repository because redistribution permission has not been confirmed. Hosting is separate.

## Engineering and verification

| Document | Purpose |
|---|---|
| [spec.md](spec.md) | Product requirements, contracts, acceptance criteria and approved decisions |
| [CLAUDE.md](CLAUDE.md) | Agent instructions, TDD, guardrails and current state |
| [docs/decisions.md](docs/decisions.md) | Decisions, alternatives, approvals |
| [docs/contracts.md](docs/contracts.md) | What is checked in model output, and what needs human review |
| [docs/api.md](docs/api.md) | Endpoints, reviewers and access codes, security rules, background trials |
| [docs/inference.md](docs/inference.md) | Real model calls: switching them on, costs, budget, failures and time limits |
| [docs/database.md](docs/database.md) | Trial records, retries, interrupted trials, migrations, backup and recovery |
| [docs/design.md](docs/design.md) | Visual direction, design rules and foundations |
| [docs/hosting.md](docs/hosting.md) | Setting up the hosted site, reviewers, backups, limits of the free plan |
| [docs/audit-turn-7.md](docs/audit-turn-7.md) | Audit of the project after Turn 7 |
| [docs/remediation-turn-7-5.md](docs/remediation-turn-7-5.md) | What was done about each audit finding |
| [docs/submission-audit.md](docs/submission-audit.md) | Final audit: every acceptance criterion, security, access and remaining limits |
| [docs/verification.md](docs/verification.md) | Real build turns, test results, live evaluations, limitations |

Development uses bounded agent turns with a Git commit before each run. TDD is used for deterministic behavior, fake model responses for repeatable testing, PostgreSQL integration and browser checks for full workflows, and explicit budgeted live evaluations for AI quality. No tests are claimed to pass before they are actually run.

The public repository and verified deployed application form the course submission. Customer decisions and the specification-to-verification chain are recorded in the repository. The revised final deadline is 29 December 2026, 23:55 IST.

Source: official updated Jon Snow asset pack, course documentation/lecture decks and customer-approved scope. Use course material only as authorized. Do not commit secrets or private correspondence.
