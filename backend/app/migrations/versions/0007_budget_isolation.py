"""Budget decisions are made only by transactions that see everything committed before them."""

from alembic import op

revision = "0007"
down_revision = "0006"

SCRIPT = """
-- Everything that may change a decision takes this lock, and keeps it until its transaction ends.
-- Nobody who holds it may still wait for a row, because the others hold theirs while they wait.
CREATE FUNCTION lock_inference_budget() RETURNS void LANGUAGE sql AS $$
    SELECT pg_advisory_xact_lock(hashtextextended('tribunal inference budget', 0));
$$;

-- To be called before the budget is read. With REPEATABLE READ and SERIALIZABLE a transaction goes
-- on seeing the state in which it began, so it would miss what others reserved while it waited.
CREATE FUNCTION begin_budget_decision() RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    IF current_setting('transaction_isolation') <> 'read committed' THEN
        RAISE EXCEPTION USING ERRCODE = 'TB003', MESSAGE = 'unsafe_isolation',
            HINT = 'Paid trials and attempts can only be recorded with READ COMMITTED';
    END IF;
    PERFORM lock_inference_budget();
END $$;

CREATE OR REPLACE FUNCTION check_trial_budget() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    refusal text;
BEGIN
    PERFORM begin_budget_decision();
    refusal := CASE WHEN NEW.reserved_cost_usd IS NULL THEN 'unbounded_spending'
                    ELSE budget_refusal(NEW.reviewer_id) END;
    IF refusal IS NOT NULL THEN
        RAISE EXCEPTION USING ERRCODE = 'TB003', MESSAGE = refusal;
    END IF;
    RETURN NULL;
END $$;

CREATE OR REPLACE FUNCTION check_attempt_budget() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    trial trials%ROWTYPE;
    refusal text;
BEGIN
    SELECT * INTO trial FROM trials WHERE id = NEW.trial_id;
    IF trial.synthetic THEN
        RETURN NULL;
    END IF;
    PERFORM begin_budget_decision();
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

-- A decision waits for a new limit or a corrected cost that is being saved, and then counts it.
-- They decide nothing themselves, so they may use any isolation level.
CREATE FUNCTION announce_budget_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_TABLE_NAME = 'inference_budgets' OR NOT (
        SELECT synthetic FROM trials JOIN model_calls ON trial_id = trials.id
        WHERE model_calls.id = (to_jsonb(NEW) ->> 'attempt_id')::uuid
    ) THEN
        PERFORM lock_inference_budget();
    END IF;
    RETURN NULL;
END $$;

CREATE TRIGGER announce_new_limits AFTER INSERT ON inference_budgets
    FOR EACH ROW EXECUTE FUNCTION announce_budget_change();
CREATE TRIGGER announce_corrected_costs AFTER INSERT ON call_addenda
    FOR EACH ROW WHEN (NEW.actual_cost_usd IS NOT NULL)
    EXECUTE FUNCTION announce_budget_change();
"""


def upgrade() -> None:
    op.execute(SCRIPT)


def downgrade() -> None:
    raise NotImplementedError("Trial records are never dropped by a migration")
