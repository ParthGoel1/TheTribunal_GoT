"""Reuse arguments across schedules, and record why a service was too busy.

No stored record is changed. Snapshots stay complete, and only the comparison of two of them leaves
out when calls were sent.

It can be applied again, because `tools.hosted allow-previous-app` lets the app of Turn 11 back in
by changing only the recorded version. That app works with everything added here.
"""

from alembic import op

revision = "0009"
down_revision = "0008"

COMPARISON = """
-- Whether two trials asked the same questions in the same way. The settings left out here decide
-- only when calls are sent. SCHEDULING in app/snapshots.py is the same list, and a test compares
-- them. Anything else that differs counts.
CREATE OR REPLACE FUNCTION snapshots_agree(one text, other text) RETURNS boolean
LANGUAGE plpgsql STABLE AS $$
DECLARE
    contents jsonb[];
BEGIN
    IF one = other THEN
        RETURN true;
    END IF;
    SELECT array_agg(CASE WHEN document ? 'settings' THEN
               jsonb_set(document, '{settings}', (document -> 'settings') - ARRAY[
                   'concurrency', 'retry_delay_seconds', 'rate_limit_delay_seconds',
                   'max_retry_after_seconds', 'deadline_seconds'])
               ELSE document END)
        INTO contents
        FROM (SELECT convert_from(content, 'UTF8')::jsonb AS document
              FROM snapshots WHERE content_hash IN (one, other)) found;
    RETURN coalesce(cardinality(contents) = 2 AND contents[1] = contents[2], false);
EXCEPTION WHEN data_exception THEN
    RETURN false;  -- One of them can't be read, so nobody can tell.
END $$;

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
        -- The snapshot holds the case, profiles, prompts, evidence rules, schemas and settings. The
        -- app also compares the providers and what was asked of them.
        IF NOT EXISTS (
            SELECT FROM role_executions source
            JOIN trials origin ON origin.id = source.trial_id
            WHERE source.accepted_attempt_id = NEW.recovered_from_attempt_id
              AND source.role_id = NEW.role_id
              AND source.model = NEW.model
              AND source.output = NEW.output
              AND origin.status = 'completed'
              AND origin.reviewer_id = trial.reviewer_id
              AND snapshots_agree(origin.snapshot_hash, trial.snapshot_hash)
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
"""

REASONS = """
-- Our own words for the kinds of limit. The provider's text is never stored.
ALTER TABLE model_calls DROP CONSTRAINT IF EXISTS only_rate_limits_have_a_reason;
ALTER TABLE model_calls ADD COLUMN IF NOT EXISTS rate_limit_reason text
    CONSTRAINT known_rate_limit_reasons CHECK (rate_limit_reason IN
        ('provider', 'account', 'new_account', 'held_credit', 'unspecified')),
    ADD CONSTRAINT only_rate_limits_have_a_reason CHECK (
        rate_limit_reason IS NULL OR error_category IS NOT DISTINCT FROM 'rate_limited');
ALTER TABLE call_addenda ADD COLUMN IF NOT EXISTS rate_limit_reason text
    CONSTRAINT known_rate_limit_reasons CHECK (rate_limit_reason IN
        ('provider', 'account', 'new_account', 'held_credit', 'unspecified'));

CREATE OR REPLACE FUNCTION check_model_call() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    outcome text[] := ARRAY['status', 'error_category', 'validation_issues'];
    reply text[] := ARRAY['returned_model', 'provider_request_id', 'response_text',
                          'response_original', 'input_tokens', 'output_tokens',
                          'actual_cost_usd', 'latency_ms', 'finished_at', 'provider_name',
                          'finish_reason', 'reasoning_tokens', 'http_status', 'retry_after_ms',
                          'rate_limit_reason'];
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
    op.execute(COMPARISON)
    op.execute(REASONS)


def downgrade() -> None:
    raise NotImplementedError("Trial records are never dropped by a migration")
