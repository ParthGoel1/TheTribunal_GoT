"""Fuller call records, and a budget that PostgreSQL enforces for every paid trial and attempt."""

from alembic import op

revision = "0005"
down_revision = "0004"

RECORDS = """
ALTER TABLE model_calls
    -- What was asked for, saved before the call. The rest comes from the provider.
    ADD COLUMN requested_settings jsonb,
    ADD COLUMN provider_name text,
    ADD COLUMN finish_reason text,
    -- Already part of output_tokens. Never add the two.
    ADD COLUMN reasoning_tokens integer CHECK (reasoning_tokens >= 0),
    ADD COLUMN http_status integer CHECK (http_status >= 0),
    ADD COLUMN retry_after_ms integer CHECK (retry_after_ms >= 0);

ALTER TABLE call_addenda
    ADD COLUMN provider_name text,
    ADD COLUMN finish_reason text,
    ADD COLUMN reasoning_tokens integer CHECK (reasoning_tokens >= 0),
    ADD COLUMN http_status integer CHECK (http_status >= 0),
    ADD COLUMN retry_after_ms integer CHECK (retry_after_ms >= 0),
    DROP CONSTRAINT addenda_say_something,
    ADD CONSTRAINT addenda_say_something CHECK (
        num_nonnulls(response_text, returned_model, provider_request_id, input_tokens,
                     output_tokens, actual_cost_usd, latency_ms, provider_name, finish_reason,
                     reasoning_tokens, http_status, retry_after_ms) > 0);

ALTER TABLE trials
    ADD COLUMN estimated_cost_usd numeric(14, 8)
        CHECK (estimated_cost_usd >= 0 AND estimated_cost_usd <> 'NaN'),
    ADD COLUMN reserved_cost_usd numeric(14, 8)
        CHECK (reserved_cost_usd >= 0 AND reserved_cost_usd <> 'NaN'),
    ADD CONSTRAINT simulated_trials_cost_nothing CHECK (
        NOT synthetic OR num_nonnulls(estimated_cost_usd, reserved_cost_usd) = 0);

ALTER TABLE model_calls
    ADD CONSTRAINT reservations_are_numbers CHECK (
        estimated_cost_usd <> 'NaN' AND reserved_cost_usd <> 'NaN') NOT VALID;

CREATE OR REPLACE FUNCTION check_model_call() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    outcome text[] := ARRAY['status', 'error_category', 'validation_issues'];
    reply text[] := ARRAY['returned_model', 'provider_request_id', 'response_text',
                          'response_original', 'input_tokens', 'output_tokens',
                          'actual_cost_usd', 'latency_ms', 'finished_at', 'provider_name',
                          'finish_reason', 'reasoning_tokens', 'http_status', 'retry_after_ms'];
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

-- The one place that decides what a call cost, and how that is known.
CREATE OR REPLACE VIEW call_costs AS
    SELECT calls.id AS attempt_id, calls.trial_id, calls.actual_cost_usd AS original_cost_usd,
           coalesce(latest.actual_cost_usd, calls.actual_cost_usd) AS latest_cost_usd,
           CASE WHEN latest.source = 'provider_record' THEN 'corrected'
                WHEN coalesce(latest.actual_cost_usd, calls.actual_cost_usd) IS NOT NULL
                THEN 'reported' ELSE 'unknown' END AS cost_status
    FROM model_calls calls LEFT JOIN LATERAL (
        SELECT actual_cost_usd, source FROM call_addenda
        WHERE attempt_id = calls.id AND actual_cost_usd IS NOT NULL
        ORDER BY position DESC LIMIT 1
    ) latest ON true;
"""

BUDGET = """
-- Every change is a new row, and the latest one applies.
CREATE TABLE inference_budgets (
    position bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    limit_usd numeric(14, 8) NOT NULL CHECK (limit_usd >= 0 AND limit_usd <> 'NaN'),
    daily_trials_per_reviewer integer NOT NULL CHECK (daily_trials_per_reviewer >= 0),
    note text NOT NULL CHECK (note ~ '\\S'),
    set_at timestamptz NOT NULL DEFAULT now()
);
CREATE TRIGGER budgets_are_immutable BEFORE UPDATE OR DELETE ON inference_budgets
    FOR EACH ROW EXECUTE FUNCTION refuse_change();
CREATE TRIGGER budgets_are_not_emptied BEFORE TRUNCATE ON inference_budgets
    FOR EACH STATEMENT EXECUTE FUNCTION refuse_change();

-- What each paid trial takes from the budget. NULL means that nobody can tell.
--   While it runs: its whole reservation, or its charges if those are higher.
--   Afterwards:    its charges.
-- The charge of a call is its cost, or its reservation while the cost is unknown.
CREATE VIEW trial_commitments AS
    SELECT trials.id AS trial_id, trials.reviewer_id, trials.created_at, calls.charges_usd,
           CASE WHEN calls.unbounded THEN NULL
                WHEN trials.status NOT IN ('queued', 'running_advocates', 'running_judges')
                THEN calls.charges_usd
                WHEN trials.reserved_cost_usd IS NULL THEN NULL
                ELSE greatest(trials.reserved_cost_usd, calls.charges_usd) END AS committed_usd
    FROM trials CROSS JOIN LATERAL (
        SELECT coalesce(sum(coalesce(latest_cost_usd, reserved_cost_usd)), 0) AS charges_usd,
               coalesce(bool_or(latest_cost_usd IS NULL AND reserved_cost_usd IS NULL), false)
                   AS unbounded
        FROM model_calls JOIN call_costs ON attempt_id = id
        WHERE model_calls.trial_id = trials.id
    ) calls
    WHERE NOT trials.synthetic;

-- Why the budget doesn't allow what is planned on top of what is committed, or NULL if it does.
-- The daily number of trials is checked only if a reviewer is given.
CREATE FUNCTION budget_refusal(
    for_reviewer uuid, planned_usd numeric DEFAULT 0, planned_trials integer DEFAULT 0
) RETURNS text LANGUAGE plpgsql AS $$
DECLARE
    budget inference_budgets%ROWTYPE;
    committed numeric;
    unbounded boolean;
BEGIN
    SELECT * INTO budget FROM inference_budgets ORDER BY position DESC LIMIT 1;
    IF NOT FOUND THEN
        RETURN 'no_budget';
    END IF;
    SELECT coalesce(sum(committed_usd), 0), coalesce(bool_or(committed_usd IS NULL), false)
        INTO committed, unbounded FROM trial_commitments;
    IF unbounded THEN
        RETURN 'unbounded_spending';
    END IF;
    IF committed + planned_usd > budget.limit_usd THEN
        RETURN 'budget_exceeded';
    END IF;
    IF for_reviewer IS NOT NULL AND planned_trials + (
        SELECT count(*) FROM trial_commitments
        WHERE reviewer_id = for_reviewer AND created_at > now() - interval '24 hours'
    ) > budget.daily_trials_per_reviewer THEN
        RETURN 'trial_limit_reached';
    END IF;
    RETURN NULL;
END $$;

-- SQLSTATE TB003: refused by the budget. The message is the reason code.
-- These run after the row was added, so it is already counted, and a repeated start that adds
-- nothing isn't checked again. The lock lasts until the transaction ends, so that simultaneous
-- decisions are made one after another, each seeing the ones before it.
CREATE FUNCTION check_trial_budget() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    refusal text;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended('tribunal inference budget', 0));
    refusal := CASE WHEN NEW.reserved_cost_usd IS NULL THEN 'unbounded_spending'
                    ELSE budget_refusal(NEW.reviewer_id) END;
    IF refusal IS NOT NULL THEN
        RAISE EXCEPTION USING ERRCODE = 'TB003', MESSAGE = refusal;
    END IF;
    RETURN NULL;
END $$;

CREATE TRIGGER check_trial_budget AFTER INSERT ON trials
    FOR EACH ROW WHEN (NOT NEW.synthetic) EXECUTE FUNCTION check_trial_budget();

CREATE FUNCTION check_attempt_budget() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    trial trials%ROWTYPE;
    refusal text;
BEGIN
    SELECT * INTO trial FROM trials WHERE id = NEW.trial_id;
    IF trial.synthetic THEN
        RETURN NULL;
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended('tribunal inference budget', 0));
    IF NEW.reserved_cost_usd IS NULL OR trial.reserved_cost_usd IS NULL THEN
        refusal := 'unbounded_spending';
    ELSIF (SELECT charges_usd FROM trial_commitments WHERE trial_id = trial.id)
        > trial.reserved_cost_usd
    THEN
        refusal := 'reservation_exceeded';
    ELSE
        refusal := budget_refusal(NULL);
    END IF;
    IF refusal IS NOT NULL THEN
        RAISE EXCEPTION USING ERRCODE = 'TB003', MESSAGE = refusal;
    END IF;
    RETURN NULL;
END $$;

CREATE TRIGGER check_attempt_budget AFTER INSERT ON model_calls
    FOR EACH ROW EXECUTE FUNCTION check_attempt_budget();
"""


def upgrade() -> None:
    for script in (RECORDS, BUDGET):
        op.execute(script)


def downgrade() -> None:
    raise NotImplementedError("Trial records are never dropped by a migration")
