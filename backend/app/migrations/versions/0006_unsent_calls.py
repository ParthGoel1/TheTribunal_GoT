"""An attempt whose call was never sent, because saving its record took too long."""

from alembic import op

revision = "0006"
down_revision = "0005"

SCRIPT = """
-- Its cost is known without asking anyone. Everything that a provider says about a call is absent.
ALTER TABLE model_calls ADD CONSTRAINT unsent_calls_have_nothing_to_report CHECK (
    error_category IS DISTINCT FROM 'not_sent'
    OR (status = 'failed' AND actual_cost_usd IS NOT DISTINCT FROM 0
        AND num_nonnulls(response_text, response_original, returned_model, provider_name,
                         provider_request_id, finish_reason, input_tokens, output_tokens,
                         reasoning_tokens, latency_ms, http_status, retry_after_ms) = 0));

CREATE FUNCTION check_unsent_call() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Only an attempt without any outcome can turn out to be unsent'
        USING ERRCODE = 'TB001';
END $$;

CREATE TRIGGER check_unsent_call BEFORE UPDATE ON model_calls
    FOR EACH ROW WHEN (NEW.error_category = 'not_sent' AND OLD.status <> 'pending')
    EXECUTE FUNCTION check_unsent_call();

-- As before, with one more way to know a cost. A correction still replaces it.
CREATE OR REPLACE VIEW call_costs AS
    SELECT calls.id AS attempt_id, calls.trial_id, calls.actual_cost_usd AS original_cost_usd,
           coalesce(latest.actual_cost_usd, calls.actual_cost_usd) AS latest_cost_usd,
           CASE WHEN latest.source = 'provider_record' THEN 'corrected'
                WHEN calls.error_category = 'not_sent' THEN 'not_sent'
                WHEN coalesce(latest.actual_cost_usd, calls.actual_cost_usd) IS NOT NULL
                THEN 'reported' ELSE 'unknown' END AS cost_status
    FROM model_calls calls LEFT JOIN LATERAL (
        SELECT actual_cost_usd, source FROM call_addenda
        WHERE attempt_id = calls.id AND actual_cost_usd IS NOT NULL
        ORDER BY position DESC LIMIT 1
    ) latest ON true;
"""


def upgrade() -> None:
    op.execute(SCRIPT)


def downgrade() -> None:
    raise NotImplementedError("Trial records are never dropped by a migration")
