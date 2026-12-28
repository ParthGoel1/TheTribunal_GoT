"""Access codes and sessions for reviewers, and trial starts that are safe to repeat."""

from alembic import op

revision = "0003"
down_revision = "0002"

SCRIPT = """
-- Only a salted hash of a code is kept. `lookup` is its first group and is not secret.
CREATE TABLE access_codes (
    id uuid PRIMARY KEY,
    reviewer_id uuid NOT NULL REFERENCES reviewers (id),
    lookup text NOT NULL UNIQUE,
    code_hash text NOT NULL CHECK (code_hash LIKE 'scrypt$%'),
    created_at timestamptz NOT NULL DEFAULT now(),
    revoked_at timestamptz
);
CREATE UNIQUE INDEX one_working_code_per_reviewer ON access_codes (reviewer_id)
    WHERE revoked_at IS NULL;

-- Sessions only sign a reviewer in. Records belong to the reviewer, never to a session.
CREATE TABLE sessions (
    token_hash text PRIMARY KEY CHECK (token_hash ~ '^[0-9a-f]{64}$'),
    access_code_id uuid NOT NULL REFERENCES access_codes (id),
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    CHECK (expires_at > created_at)
);
CREATE INDEX sessions_by_code ON sessions (access_code_id);

-- The browser chooses request_id once per start, so a repeated request finds the same trial.
ALTER TABLE trials
    ADD COLUMN request_id uuid,
    ADD CONSTRAINT one_trial_per_request UNIQUE (reviewer_id, request_id);
"""


def upgrade() -> None:
    op.execute(SCRIPT)


def downgrade() -> None:
    raise NotImplementedError("Trial records are never dropped by a migration")
