# Verification log

Entries record only what was actually done and observed. Times are IST.

## Run 0A: initial planning (24 December 2026, before 14:31)

- **Pre-run commit:** none. This run occurred before the repository was initialized, so the commit-before-every-run rule was not met for it. This is recorded as an exception and is not backdated.
- **Task:** review the planning documents and asset pack, inspect the environment, and propose the first eight turns without writing application code.
- **Changed project files:** none.
- **Observed environment:** no Git repository; Python 3.12 available with 3.14 as default; Node 26; PostgreSQL 15 running locally but not on PATH; Docker installed but not running; no OpenRouter key in the agent's shell.
- **Source asset:** course pack `.docx`, SHA-256 `d3e4d486cb9e06a751cda38d5153975ec6bbb15522809c1d8783901e3bb3d916`. It was read locally; all seven profiles and the charge sheet were present.
- **Outcome:** plan proposed, then approved by the owner with decisions DEC-01 to DEC-11.

## Run 0B: repository baseline (24 December 2026, started about 14:31)

- **Scope:** NFR-08, AC-21 (part). Initialize Git, exclude restricted files, record decisions, make the baseline commit.
- **Pre-run commit:** none possible; this run creates the first commit. The planning documents as received were edited before that commit, so their earlier text is not in Git history.
- **Changed paths:** `.gitignore`, `spec.md`, `CLAUDE.md`, `README.md`, `docs/decisions.md`, `docs/verification.md`.
- **Checks:** `.gitignore` was created before anything was staged; staged file names and content were checked for restricted assets and credentials before committing.
- **Result commit:** the repository's root commit (`git rev-list --max-parents=0 HEAD`). A commit cannot contain its own hash.
- **Not done:** no application code, tests, live inference, spending, push or deployment.
- **Review status:** awaiting owner review.
