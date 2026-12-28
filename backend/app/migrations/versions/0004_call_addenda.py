"""Finished records stay unchanged; late replies and corrections are added beside them."""

from alembic import op

revision = "0004"
down_revision = "0003"

SCRIPT = """
-- NaN passes a check for "not negative". NOT VALID leaves older rows as they are.
ALTER TABLE model_calls
    ADD CONSTRAINT costs_are_numbers CHECK (actual_cost_usd <> 'NaN') NOT VALID;

-- What became known about a call after its outcome was recorded. Rows are only ever added.
--   late_reply:      the reply arrived after the trial had ended. A call has at most one reply.
--   provider_record: usage or cost learned later. A cost is the whole cost of the call, so the
--                    latest one replaces earlier ones and is never added to them.
CREATE TABLE call_addenda (
    id uuid PRIMARY KEY,
    attempt_id uuid NOT NULL REFERENCES model_calls (id),
    position bigint GENERATED ALWAYS AS IDENTITY,
    source text NOT NULL CHECK (source IN ('late_reply', 'provider_record')),
    response_text text,
    response_original bytea,
    returned_model text,
    provider_request_id text,
    input_tokens integer CHECK (input_tokens >= 0),
    output_tokens integer CHECK (output_tokens >= 0),
    actual_cost_usd numeric(14, 8) CHECK (actual_cost_usd >= 0 AND actual_cost_usd <> 'NaN'),
    latency_ms integer CHECK (latency_ms >= 0),
    recorded_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT only_late_replies_have_text CHECK (
        (source = 'late_reply') = (response_text IS NOT NULL)),
    CONSTRAINT original_bytes_need_text CHECK (
        response_original IS NULL OR response_text IS NOT NULL),
    CONSTRAINT addenda_say_something CHECK (
        num_nonnulls(response_text, returned_model, provider_request_id, input_tokens,
                     output_tokens, actual_cost_usd, latency_ms) > 0)
);
CREATE UNIQUE INDEX one_late_reply_per_attempt ON call_addenda (attempt_id)
    WHERE source = 'late_reply';
CREATE INDEX addenda_by_attempt ON call_addenda (attempt_id, position);

CREATE TRIGGER call_addenda_are_immutable BEFORE UPDATE OR DELETE ON call_addenda
    FOR EACH ROW EXECUTE FUNCTION refuse_change();
CREATE TRIGGER call_addenda_are_not_emptied BEFORE TRUNCATE ON call_addenda
    FOR EACH STATEMENT EXECUTE FUNCTION refuse_change();


CREATE FUNCTION check_call_addendum() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    attempt model_calls%ROWTYPE;
    trial_status text;
BEGIN
    -- One addendum at a time for each attempt, so that `position` gives the order they were saved.
    SELECT * INTO attempt FROM model_calls WHERE id = NEW.attempt_id FOR UPDATE;
    SELECT status INTO trial_status FROM trials WHERE id = attempt.trial_id FOR SHARE;
    IF trial_status IN ('queued', 'running_advocates', 'running_judges') THEN
        IF NEW.source = 'late_reply' OR attempt.status IN ('pending', 'received') THEN
            RAISE EXCEPTION 'This attempt can still be recorded itself' USING ERRCODE = 'TB001';
        END IF;
    ELSIF NEW.source = 'late_reply' AND attempt.status <> 'uncertain' THEN
        RAISE EXCEPTION 'This attempt already has an outcome' USING ERRCODE = 'TB001';
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER check_call_addendum BEFORE INSERT ON call_addenda
    FOR EACH ROW EXECUTE FUNCTION check_call_addendum();


CREATE FUNCTION refuse_change_after_trial() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF (SELECT status FROM trials WHERE id = OLD.trial_id FOR SHARE)
        NOT IN ('queued', 'running_advocates', 'running_judges')
    THEN
        RAISE EXCEPTION 'An attempt of a finished trial cannot change' USING ERRCODE = 'TB001';
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER attempts_of_finished_trials_are_immutable BEFORE UPDATE ON model_calls
    FOR EACH ROW EXECUTE FUNCTION refuse_change_after_trial();


-- The one place that decides what a call cost. Add up latest_cost_usd, never the addenda.
CREATE VIEW call_costs AS
    SELECT calls.id AS attempt_id, calls.trial_id, calls.actual_cost_usd AS original_cost_usd,
           coalesce(latest.actual_cost_usd, calls.actual_cost_usd) AS latest_cost_usd
    FROM model_calls calls LEFT JOIN LATERAL (
        SELECT actual_cost_usd FROM call_addenda
        WHERE attempt_id = calls.id AND actual_cost_usd IS NOT NULL
        ORDER BY position DESC LIMIT 1
    ) latest ON true;
"""


def upgrade() -> None:
    op.execute(SCRIPT)


def downgrade() -> None:
    raise NotImplementedError("Trial records are never dropped by a migration")
