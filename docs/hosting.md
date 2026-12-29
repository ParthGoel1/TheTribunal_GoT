# Hosting

**Plan:** the existing Render web service on its free plan, with Render's free PostgreSQL (DEC-69). No purchases. The [comparison](#comparison-of-24-december-2026) behind the earlier recommendation is kept below.

## Setting it up

One container serves the site and the API at one address. The database is separate. Everything except the dashboard steps is done from the owner's computer, because the free plan has no terminal.

**Before you start:** the code of Turn 10 must be deployed, and Docker must be running for backups. Use the macOS Terminal app for the commands, not a terminal inside a coding assistant, which may be able to read it. Nothing secret is printed.

### 1. Create the database (Render dashboard)

**New → Postgres**, with these values:

| Field | Value |
|---|---|
| Name | `tribunal-db` |
| Region | The same as the web service |
| PostgreSQL version | **17**, the version the tests use. The default is 18 |
| Plan | **Free** |

When it is available, copy its **External Database URL**.

### 2. Prepare it (Terminal)

```bash
cd backend
```

`connect` asks for the address without showing it, checks it and the server's certificate, and saves it in the macOS keychain:

```bash
uv run python -m tools.hosted connect
```

`prepare` applies all migrations, creates the app's limited account and sets the budget to $0:

```bash
uv run python -m tools.hosted prepare
```

### 3. Configure the web service (Render dashboard)

Open the web service, then **Environment**. Each command copies one secret, so paste it before running the next.

| Kind | Name | Value |
|---|---|---|
| Variable | `TRIBUNAL_DATABASE_URL` | Paste after `uv run python -m tools.hosted app-url` |
| Secret file | `case-bundle.json` | Paste after `uv run python -m tools.hosted case ../private-assets/trb-js-001` |
| Secret file, optional | `background.json` | Paste after `pbcopy < ../private-assets/background.json`. It introduces the story to readers. Without it the briefing leaves that part out |
| Variable | `TRIBUNAL_ASSET_DIR` | `/etc/secrets` |
| Variable | `TRIBUNAL_CLIENT_ADDRESS_HEADER` | `CF-Connecting-IP` |
| Variable | `TRIBUNAL_LIVE_INFERENCE` | `disabled` |

Choose **Save and deploy**. In **Settings**, set the health check path to `/api/health`. The foot of the site then says "Trial storage is ready".

### 4. Create the reviewers (Terminal)

Each command puts one access code into the clipboard. Send it privately before running the next, then copy something else.

```bash
uv run python -m tools.hosted add "Project owner" --owner
```

```bash
uv run python -m tools.hosted add "Professor"
```

```bash
uv run python -m tools.hosted add "Teaching assistant"
```

A reviewer needs only the address of the site and their code, in any current browser. They install nothing and never see an API key. `list`, `new-code "Professor"` and `revoke "Professor"` manage them later. Replacing a code keeps the trials and judgments.

## Real models

They are off. The parts are ready, but **every amount needs the owner's approval first**:

1. Add `OPENROUTER_API_KEY` as a variable at Render. Only the server reads it.
2. Set `TRIBUNAL_LIVE_INFERENCE` to `enabled`. With a budget of $0, every start is still refused. Simulated trials aren't offered in this mode.
3. Allow the approved amount: `uv run python -m tools.hosted budget AMOUNT --note "Approved on …"`. The tool refuses more than $3.00 in total (DEC-70).

`uv run python -m tools.hosted budget 0 --note "Stop"` prevents every further call at once.

## Living with the free plan

Checked on Render's own pages on 28 December 2026 ([evidence](verification.md#facts-checked-before-building)).

| What happens | Effect |
|---|---|
| The site sleeps after 15 minutes without requests | The next visit shows Render's loading page for about a minute. Sign-ins and records are kept, because they are in the database |
| A trial and sleep | A trial takes nine minutes at most and starts with a request, so sleep alone doesn't interrupt it, even if the page is closed |
| Render restarts the app, or a new version is deployed | Running trials get 20 seconds. One that can't finish is settled as interrupted within a few minutes, when the app is next awake. It is never repeated by itself |
| Render restarts the database | Requests fail for a moment and saves are repeated. A longer outage ends a running trial |
| **The database expires 30 days after its creation** and is deleted 14 days later | Make a backup first, then follow [Moving to a new database](#moving-to-a-new-database) |
| 750 free hours and limited traffic per month | One service always fits the hours |

## Backups

Render makes none on this plan. Run this after each important session, and before every migration:

```bash
uv run python -m tools.hosted backup
```

It saves a dump in `~/Tribunal-private-backups`, readable only by you. It then restores the dump into a disposable database and compares every record. Trust only a backup that reports identical records. Sign-ins aren't included.

### Moving to a new database

1. Make a backup and check that it reports identical records.
2. Delete the old database at Render, because only one free database is allowed. **This can't be undone.**
3. Create a new one as in step 1 above, and run `connect` with its address.
4. Run `uv run python -m tools.hosted restore FILE`. It accepts only an empty database.
5. Run `app-url`, and replace `TRIBUNAL_DATABASE_URL` at Render. Codes, trials and judgments work as before.

## Deploying Turn 11.1

**Done on 29 December 2026, 13:52 to 13:55** ([evidence](verification.md#turn-111-deployment-and-turn-12-submission-audit-29-december-2026-started-1352)). The order was rehearsed on 29 December 2026 with a restored copy of the hosted database ([evidence](verification.md#rehearsal-with-a-copy-of-the-hosted-database)).

**Migrate first, then deploy.** The new app can't show any trial without migration `0009`. The app of Turn 11 shows every saved trial with it.

| Step | Where | Effect on visitors |
|---|---|---|
| 1. Check that no trial is running: `uv run python -m tools.hosted status` shows 0 unfinished | Terminal, in `backend/` of the branch of pull request 7 | None |
| 2. `uv run python -m tools.hosted backup`. Go on only if it reports identical records | Terminal | None |
| 3. `uv run python -m tools.hosted prepare` applies `0009` and sets the rights again | Terminal | **Saved trials stay readable. New trials and judgments are refused until step 4 is finished** |
| 4. Merge the pull request at once. If Render doesn't deploy by itself, start the deployment there | GitHub, Render | The old app answers until the new one is healthy |
| 5. Check that the foot of the page says "Trial storage is ready". Open the history, an old trial, a comparison and a rerun preview. Don't start a trial | The site | None |

The refusals in step 3 last as long as a deployment, a few minutes. Announce it to reviewers if somebody may be writing a judgment.

### Going back

1. In Render, open the service's **Events** and roll back to the deployment of `92dcaab` or `f48bd9f`. **Saved trials can be read at once, including those of the new app.** Check afterwards whether automatic deployments are still on.
2. Run `uv run python -m tools.hosted allow-previous-app`. New trials and judgments work again. It changes only the recorded version of the database, and no record.
3. To return to the new app, run `prepare`, then deploy.

**Don't restore the backup to go back**, because that would lose everything saved since. It is only for damaged records: see [Moving to a new database](#moving-to-a-new-database).

If step 3 of the deployment fails, nothing was changed, because a migration is applied completely or not at all. The old app goes on as before.

## Who can do what

| Account | Used by | Rights |
|---|---|---|
| Administrator | The owner's computer only | Migrations, reviewers, codes, budget, backups |
| `tribunal_app` | The running site | Read and add trials, save judgments, open and end sessions. **It can't add reviewers, change codes, raise the budget, delete records or switch off a rule** |

By default Render accepts database connections from any address that has the password. To allow only your own, change the allowed addresses under **Networking** on the database's **Info** page. You then have to update it whenever your address changes.

## Comparison of 24 December 2026

Researched from providers' own pages. Prices are US dollars before tax and can change. **The recommendation below was the agent's advice. The owner chose the free plan instead (DEC-69).**

Needs: one always-on container (512 MB), managed PostgreSQL (1 GB), and a process that keeps running for minutes after the HTTP request that started a trial. The Turn 1 image used about 41 MB of memory when idle.

| Option | Approximate monthly cost | Sleep behavior | Background execution | PostgreSQL | Deployment complexity |
|---|---|---|---|---|---|
| **Render, paid** | $13.30: $7 app, $6 database, $0.30 storage | Paid services do not spin down | Suitable | Fully managed; 3-day point-in-time recovery on the Hobby workspace | Low: builds a Dockerfile, separate managed database |
| **Railway Hobby** | About $5 if usage stays within the included $5; metered above that | Always on | Suitable | Single node maintained by Railway; scheduled backups must be turned on | Low |
| **Fly.io** | $8.39: $4.39 app (512 MB), $4 database; more in some regions | App stops when idle under default launch settings; must be disabled | Suitable only with auto-stop disabled | Managed Developer plan; pauses when idle and usually wakes in under 10 seconds; no point-in-time recovery | Medium: CLI and `fly.toml`, plus wake-up handling |
| **Render, free** | $0 | Spins down after 15 minutes without inbound traffic; may restart at any time | Unsafe for running trials | Expires 30 days after creation; no backups | Low |
| **Railway Free** | $0 with $5 usage credit | Sleeps after 5 to 10 minutes without outbound traffic | Risky | Available within the credit | Low |

### Recommendation

**Render, paid.** It has a fixed price, no sleep configuration to get wrong, and a fully managed database with recovery. Compute is billed by the second, so a short deployment costs less than a full month.

**Railway Hobby** is the better choice if minimizing cost matters most. Its trade-offs are metered billing and backups that need to be switched on.

Free tiers are unsuitable for the submitted application because a sleeping or restarted container would interrupt a trial.

### To confirm before any purchase

- Current prices at checkout, tax, and the closest region.
- How long the application must stay online for assessment.
- Permission to display the case text publicly (DEC-02).

### Sources

- Render: [pricing](https://render.com/pricing), [free tier](https://render.com/docs/free), [backups](https://render.com/docs/postgresql-backups)
- Railway: [pricing](https://railway.com/pricing), [PostgreSQL](https://docs.railway.com/databases/postgresql), [backups](https://docs.railway.com/volumes/backups)
- Fly.io: [pricing](https://fly.io/pricing), [Developer database plan](https://fly.io/changelog/highly-available-managed-postgres-for-4-a-month/), [auto-stop](https://fly.io/docs/launch/autostop-autostart/)
