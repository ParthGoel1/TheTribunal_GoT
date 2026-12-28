# Hosting comparison

Researched on 24 December 2026 from providers' own pages. Prices are US dollars before tax and can change. **On 28 December 2026 an early preview was verified on Render at https://tribunal-6rzy.onrender.com. The owner was advised to use the free plan. The owner then chose the free plan for the finished application too, with free PostgreSQL and no purchases (DEC-69). The recommendation below is the agent's earlier advice and was not followed.** Nothing has been created yet.

Needs: one always-on container (512 MB), managed PostgreSQL (1 GB), and a process that keeps running for minutes after the HTTP request that started a trial. The Turn 1 image used about 41 MB of memory when idle.

| Option | Approximate monthly cost | Sleep behavior | Background execution | PostgreSQL | Deployment complexity |
|---|---|---|---|---|---|
| **Render, paid** | $13.30: $7 app, $6 database, $0.30 storage | Paid services do not spin down | Suitable | Fully managed; 3-day point-in-time recovery on the Hobby workspace | Low: builds a Dockerfile, separate managed database |
| **Railway Hobby** | About $5 if usage stays within the included $5; metered above that | Always on | Suitable | Single node maintained by Railway; scheduled backups must be turned on | Low |
| **Fly.io** | $8.39: $4.39 app (512 MB), $4 database; more in some regions | App stops when idle under default launch settings; must be disabled | Suitable only with auto-stop disabled | Managed Developer plan; pauses when idle and usually wakes in under 10 seconds; no point-in-time recovery | Medium: CLI and `fly.toml`, plus wake-up handling |
| **Render, free** | $0 | Spins down after 15 minutes without inbound traffic; may restart at any time | Unsafe for running trials | Expires 30 days after creation; no backups | Low |
| **Railway Free** | $0 with $5 usage credit | Sleeps after 5 to 10 minutes without outbound traffic | Risky | Available within the credit | Low |

## Recommendation

**Render, paid.** It has a fixed price, no sleep configuration to get wrong, and a fully managed database with recovery. Compute is billed by the second, so a short deployment costs less than a full month.

**Railway Hobby** is the better choice if minimizing cost matters most. Its trade-offs are metered billing and backups that need to be switched on.

Free tiers are unsuitable for the submitted application because a sleeping or restarted container would interrupt a trial.

## What the free plan means for Turn 10

- **Sleep:** the service stops after 15 minutes without incoming requests, and the first visit afterwards is slow. An open trial page keeps asking for progress; a closed one doesn't.
- **Restarts:** a restart can interrupt a trial at any time. Such a trial is settled as interrupted and never repeated by itself.
- **Database:** it expires 30 days after its creation and has no backups. Backups must be made by hand.
- **To check first:** the current limits on Render's own pages. The table is from 24 December 2026.

## To confirm before any purchase

- Current prices at checkout, tax, and the closest region.
- How long the application must stay online for assessment.
- Permission to display the case text publicly (DEC-02).

## Sources

- Render: [pricing](https://render.com/pricing), [free tier](https://render.com/docs/free), [backups](https://render.com/docs/postgresql-backups)
- Railway: [pricing](https://railway.com/pricing), [PostgreSQL](https://docs.railway.com/databases/postgresql), [backups](https://docs.railway.com/volumes/backups)
- Fly.io: [pricing](https://fly.io/pricing), [Developer database plan](https://fly.io/changelog/highly-available-managed-postgres-for-4-a-month/), [auto-stop](https://fly.io/docs/launch/autostop-autostart/)
