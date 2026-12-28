"""Bounded retries, replies saved before validation, checked reuse, and one active paid trial."""

from alembic import op

revision = "0002"
down_revision = "0001"

CONSTRAINTS = """
-- The original bytes of a reply that PostgreSQL text cannot hold, such as a null character.
ALTER TABLE model_calls
    ADD COLUMN response_original bytea,
    ADD CHECK (response_original IS NULL OR response_text IS NOT NULL);

-- 'received': the reply is saved, but it has not been checked against its contract yet.
ALTER TABLE model_calls
    DROP CONSTRAINT model_calls_status_check,
    ADD CONSTRAINT model_calls_status_check
        CHECK (status IN ('pending', 'received', 'succeeded', 'failed', 'uncertain')),
    DROP CONSTRAINT model_calls_check1,
    ADD CONSTRAINT replies_are_kept
        CHECK (status NOT IN ('received', 'succeeded') OR response_text IS NOT NULL),
    DROP CONSTRAINT model_calls_check2,
    ADD CONSTRAINT failed_attempts_have_a_reason CHECK (
        CASE status WHEN 'failed' THEN error_category IS NOT NULL
                    WHEN 'uncertain' THEN true
                    ELSE error_category IS NULL END),
    ADD CONSTRAINT one_retry_per_role CHECK (attempt_number <= 2);

DROP INDEX one_unresolved_attempt_per_role;
CREATE UNIQUE INDEX one_unresolved_attempt_per_role ON model_calls (trial_id, role_id)
    WHERE status IN ('pending', 'received', 'uncertain');

-- Every row in this index has the same value, so there can be only one.
CREATE UNIQUE INDEX one_active_paid_trial ON trials (synthetic)
    WHERE NOT synthetic AND status IN ('queued', 'running_advocates', 'running_judges');
"""

FUNCTIONS = """
CREATE OR REPLACE FUNCTION check_role_execution() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    trial trials%ROWTYPE;
BEGIN
    -- Wait for any change to the trial itself, and stop it changing during this one.
    SELECT * INTO trial FROM trials WHERE id = NEW.trial_id FOR SHARE;

    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'pending' OR trial.status <> 'queued' THEN
            RAISE EXCEPTION 'Roles are created as pending in a queued trial'
                USING ERRCODE = 'TB001';
        END IF;
        IF NEW.model IS DISTINCT FROM trial.model_configuration -> 'assignments' ->> NEW.role_id
        THEN
            RAISE EXCEPTION 'A role must use its assigned model' USING ERRCODE = 'TB002';
        END IF;
        RETURN NEW;
    END IF;

    IF (OLD.trial_id, OLD.role_id, OLD.model) IS DISTINCT FROM
       (NEW.trial_id, NEW.role_id, NEW.model)
       OR OLD.output IS NOT NULL
       OR OLD.status = NEW.status
    THEN
        RAISE EXCEPTION 'A role''s setup and accepted result cannot be changed'
            USING ERRCODE = 'TB002';
    END IF;
    IF trial.status <> (CASE WHEN NEW.role_id LIKE 'judge%' THEN 'running_judges'
                             ELSE 'running_advocates' END)
    THEN
        RAISE EXCEPTION 'This role cannot change while the trial is %', trial.status
            USING ERRCODE = 'TB001';
    END IF;
    IF (OLD.status, NEW.status) NOT IN (
        ('pending', 'running'),
        ('running', 'succeeded'), ('running', 'failed'), ('running', 'uncertain'),
        ('uncertain', 'succeeded'), ('uncertain', 'failed'), ('uncertain', 'recovered'),
        ('failed', 'running'), ('failed', 'recovered')
    ) THEN
        RAISE EXCEPTION 'A role cannot go from % to %', OLD.status, NEW.status
            USING ERRCODE = 'TB001';
    END IF;
    IF NEW.status = 'recovered' THEN
        IF NOT trial.recovery_allowed THEN
            RAISE EXCEPTION 'Recovery was not chosen for this trial' USING ERRCODE = 'TB001';
        END IF;
        -- The snapshot holds the case, profiles, prompts, evidence rules, schemas and settings.
        IF NOT EXISTS (
            SELECT FROM role_executions source
            JOIN trials origin ON origin.id = source.trial_id
            WHERE source.accepted_attempt_id = NEW.recovered_from_attempt_id
              AND source.role_id = NEW.role_id
              AND source.model = NEW.model
              AND source.output = NEW.output
              AND origin.status = 'completed'
              AND origin.reviewer_id = trial.reviewer_id
              AND origin.snapshot_hash = trial.snapshot_hash
              AND origin.synthetic = trial.synthetic
        ) THEN
            RAISE EXCEPTION 'The earlier argument does not match this trial'
                USING ERRCODE = 'TB002';
        END IF;
    END IF;
    IF NEW.status = 'succeeded' AND NOT EXISTS (
        SELECT FROM model_calls WHERE id = NEW.accepted_attempt_id AND status = 'succeeded'
    ) THEN
        RAISE EXCEPTION 'A role succeeds only with a successful attempt' USING ERRCODE = 'TB001';
    END IF;
    IF NEW.status = 'failed' AND EXISTS (
        SELECT FROM model_calls WHERE trial_id = NEW.trial_id AND role_id = NEW.role_id
            AND status IN ('pending', 'received', 'uncertain')
    ) THEN
        RAISE EXCEPTION 'A role cannot fail while an attempt is unresolved'
            USING ERRCODE = 'TB001';
    END IF;
    RETURN NEW;
END $$;


CREATE OR REPLACE FUNCTION check_model_call() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    outcome text[] := ARRAY['status', 'error_category', 'validation_issues'];
    reply text[] := ARRAY['returned_model', 'provider_request_id', 'response_text',
                          'response_original', 'input_tokens', 'output_tokens',
                          'actual_cost_usd', 'latency_ms', 'finished_at'];
    role role_executions%ROWTYPE;
BEGIN
    IF TG_OP = 'INSERT' THEN
        SELECT * INTO role FROM role_executions
            WHERE trial_id = NEW.trial_id AND role_id = NEW.role_id;
        IF NEW.status <> 'pending' OR role.status IS DISTINCT FROM 'running' THEN
            RAISE EXCEPTION 'An attempt is recorded as pending, for a running role'
                USING ERRCODE = 'TB001';
        END IF;
        IF NEW.requested_model <> role.model THEN
            RAISE EXCEPTION 'An attempt must use the assigned model' USING ERRCODE = 'TB002';
        END IF;
        RETURN NEW;
    END IF;

    IF to_jsonb(OLD) - outcome - reply IS DISTINCT FROM to_jsonb(NEW) - outcome - reply
       OR OLD.status IN ('succeeded', 'failed')
       OR OLD.status = NEW.status
    THEN
        RAISE EXCEPTION 'A recorded attempt cannot be rewritten' USING ERRCODE = 'TB002';
    END IF;
    IF NEW.status = 'pending' OR (OLD.status = 'received' AND NEW.status = 'uncertain') THEN
        RAISE EXCEPTION 'An attempt cannot go from % to %', OLD.status, NEW.status
            USING ERRCODE = 'TB001';
    END IF;
    IF OLD.status = 'received' AND to_jsonb(OLD) - outcome IS DISTINCT FROM to_jsonb(NEW) - outcome
    THEN
        RAISE EXCEPTION 'A saved reply cannot be changed' USING ERRCODE = 'TB002';
    END IF;
    RETURN NEW;
END $$;
"""


def upgrade() -> None:
    for script in (CONSTRAINTS, FUNCTIONS):
        op.execute(script)


def downgrade() -> None:
    raise NotImplementedError("Trial records are never dropped by a migration")
