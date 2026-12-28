"""Rules for the reviewer's own judgment. Its table has existed since migration 0001."""

from alembic import op

revision = "0008"
down_revision = "0007"

SCRIPT = """
-- No reasoning is stored as NULL, so that it is never confused with reasoning that says nothing.
ALTER TABLE human_judgments
    ADD CONSTRAINT reasoning_says_something CHECK (reasoning ~ '\\S');

-- Completed trials never change again, so one that may be judged now can always be judged.
CREATE FUNCTION check_human_judgment() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND (NEW.trial_id, NEW.reviewer_id, NEW.created_at)
        IS DISTINCT FROM (OLD.trial_id, OLD.reviewer_id, OLD.created_at)
    THEN
        RAISE EXCEPTION 'A judgment stays with its trial, its reviewer and its first date'
            USING ERRCODE = 'TB002';
    END IF;
    IF (SELECT status FROM trials WHERE id = NEW.trial_id)
        NOT IN ('completed', 'completed_recovered')
    THEN
        RAISE EXCEPTION 'Only a completed trial can be judged' USING ERRCODE = 'TB001';
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER judgments_need_a_completed_trial BEFORE INSERT OR UPDATE ON human_judgments
    FOR EACH ROW EXECUTE FUNCTION check_human_judgment();
"""


def upgrade() -> None:
    op.execute(SCRIPT)


def downgrade() -> None:
    raise NotImplementedError("Trial records are never dropped by a migration")
