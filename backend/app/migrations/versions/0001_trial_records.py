"""Reviewers, snapshots, trials, role executions, model calls and human judgments.

The database enforces the rules that must hold whatever the application does: ownership,
one active trial per reviewer, valid state changes, and unchangeable records.
"""

from alembic import op

revision = "0001"
down_revision = None

TABLES = """
CREATE TABLE reviewers (
    id uuid PRIMARY KEY,
    label text NOT NULL,
    role text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    revoked_at timestamptz
);

CREATE TABLE snapshots (
    content_hash text PRIMARY KEY,
    content bytea NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE trials (
    id uuid PRIMARY KEY,
    reviewer_id uuid NOT NULL,
    snapshot_hash text NOT NULL,
    mode text NOT NULL,
    model_configuration jsonb NOT NULL,
    synthetic boolean NOT NULL,
    recovery_allowed boolean NOT NULL DEFAULT false,
    status text NOT NULL DEFAULT 'queued',
    error_category text,
    created_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    finished_at timestamptz,
    published_at timestamptz
);

CREATE TABLE role_executions (
    trial_id uuid NOT NULL,
    role_id text NOT NULL,
    model text NOT NULL,
    status text NOT NULL DEFAULT 'pending',
    output jsonb,
    accepted_attempt_id uuid,
    recovered_from_attempt_id uuid,
    error_category text,
    started_at timestamptz,
    finished_at timestamptz,
    PRIMARY KEY (trial_id, role_id)
);

CREATE TABLE model_calls (
    id uuid PRIMARY KEY,
    trial_id uuid NOT NULL,
    role_id text NOT NULL,
    attempt_number integer NOT NULL,
    requested_model text NOT NULL,
    returned_model text,
    provider_request_id text,
    status text NOT NULL DEFAULT 'pending',
    response_text text,
    error_category text,
    validation_issues jsonb,
    input_tokens integer,
    output_tokens integer,
    actual_cost_usd numeric(14, 8),
    estimated_cost_usd numeric(14, 8),
    reserved_cost_usd numeric(14, 8),
    latency_ms integer,
    created_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz
);

CREATE TABLE human_judgments (
    trial_id uuid PRIMARY KEY,
    reviewer_id uuid NOT NULL,
    verdict text NOT NULL,
    reasoning text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
"""

CONSTRAINTS = """
ALTER TABLE reviewers
    ADD CHECK (label ~ '\\S'),
    ADD CHECK (role IN ('owner', 'reviewer'));

ALTER TABLE snapshots
    ADD CONSTRAINT snapshot_hash_matches
        CHECK (content_hash = encode(sha256(content), 'hex'));

ALTER TABLE trials
    ADD FOREIGN KEY (reviewer_id) REFERENCES reviewers (id),
    ADD FOREIGN KEY (snapshot_hash) REFERENCES snapshots (content_hash),
    ADD CONSTRAINT trial_and_owner UNIQUE (id, reviewer_id),
    ADD CHECK (mode IN ('single_model', 'seven_models')),
    ADD CHECK (status IN ('queued', 'running_advocates', 'running_judges',
                          'completed', 'completed_recovered', 'failed')),
    ADD CONSTRAINT finished_trials_have_an_end_time CHECK (
        (finished_at IS NOT NULL) = (status IN ('completed', 'completed_recovered', 'failed'))),
    ADD CONSTRAINT failed_trials_have_a_reason CHECK (
        (error_category IS NOT NULL) = (status = 'failed')),
    ADD CONSTRAINT only_completed_trials_are_published CHECK (
        published_at IS NULL OR status IN ('completed', 'completed_recovered'));

CREATE UNIQUE INDEX one_active_trial_per_reviewer ON trials (reviewer_id)
    WHERE status IN ('queued', 'running_advocates', 'running_judges');
CREATE INDEX trial_history ON trials (reviewer_id, created_at DESC);
CREATE INDEX trials_by_snapshot ON trials (snapshot_hash);

ALTER TABLE model_calls
    ADD FOREIGN KEY (trial_id, role_id) REFERENCES role_executions (trial_id, role_id),
    ADD CONSTRAINT one_row_per_attempt_number UNIQUE (trial_id, role_id, attempt_number),
    ADD CONSTRAINT attempt_and_role UNIQUE (id, trial_id, role_id),
    ADD CHECK (attempt_number >= 1),
    ADD CHECK (status IN ('pending', 'succeeded', 'failed', 'uncertain')),
    ADD CHECK ((finished_at IS NULL) = (status = 'pending')),
    ADD CHECK (status <> 'succeeded' OR response_text IS NOT NULL),
    ADD CHECK ((error_category IS NOT NULL) = (status = 'failed')),
    ADD CHECK (input_tokens >= 0),
    ADD CHECK (output_tokens >= 0),
    ADD CHECK (latency_ms >= 0),
    ADD CHECK (actual_cost_usd >= 0),
    ADD CHECK (estimated_cost_usd >= 0),
    ADD CHECK (reserved_cost_usd >= 0);

-- A call whose outcome is unknown may have been billed, so nothing may repeat it silently.
CREATE UNIQUE INDEX one_unresolved_attempt_per_role ON model_calls (trial_id, role_id)
    WHERE status IN ('pending', 'uncertain');
CREATE UNIQUE INDEX one_successful_attempt_per_role ON model_calls (trial_id, role_id)
    WHERE status = 'succeeded';

ALTER TABLE role_executions
    ADD FOREIGN KEY (trial_id) REFERENCES trials (id),
    ADD CONSTRAINT accepted_attempt_belongs_to_role
        FOREIGN KEY (accepted_attempt_id, trial_id, role_id)
        REFERENCES model_calls (id, trial_id, role_id),
    ADD FOREIGN KEY (recovered_from_attempt_id) REFERENCES model_calls (id),
    ADD CHECK (role_id IN ('jon_snow', 'tyrion_lannister', 'daenerys_targaryen', 'grey_worm',
                           'judge_a', 'judge_b', 'judge_c')),
    ADD CHECK (status IN ('pending', 'running', 'succeeded', 'recovered', 'failed', 'uncertain')),
    ADD CHECK ((output IS NOT NULL) = (status IN ('succeeded', 'recovered'))),
    ADD CHECK (jsonb_typeof(output) = 'object'),
    ADD CHECK ((accepted_attempt_id IS NOT NULL) = (status = 'succeeded')),
    ADD CHECK ((recovered_from_attempt_id IS NOT NULL) = (status = 'recovered')),
    ADD CHECK (status <> 'recovered' OR role_id NOT LIKE 'judge%'),
    ADD CHECK ((error_category IS NOT NULL) = (status = 'failed'));

ALTER TABLE human_judgments
    ADD FOREIGN KEY (trial_id, reviewer_id) REFERENCES trials (id, reviewer_id),
    ADD CHECK (verdict IN ('JUSTIFIED', 'NOT JUSTIFIED', 'UNDECIDED')),
    ADD CHECK (length(reasoning) <= 5000);
"""

# SQLSTATE TB001: a state change that is not allowed. TB002: a record that must not change.
TRIGGERS = """
CREATE FUNCTION refuse_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% records cannot be changed or removed', TG_TABLE_NAME
        USING ERRCODE = 'TB002';
END $$;

CREATE TRIGGER snapshots_are_immutable BEFORE UPDATE OR DELETE ON snapshots
    FOR EACH ROW EXECUTE FUNCTION refuse_change();
CREATE TRIGGER trials_are_kept BEFORE DELETE ON trials
    FOR EACH ROW EXECUTE FUNCTION refuse_change();
CREATE TRIGGER role_executions_are_kept BEFORE DELETE ON role_executions
    FOR EACH ROW EXECUTE FUNCTION refuse_change();
CREATE TRIGGER model_calls_are_kept BEFORE DELETE ON model_calls
    FOR EACH ROW EXECUTE FUNCTION refuse_change();
CREATE TRIGGER snapshots_are_not_emptied BEFORE TRUNCATE ON snapshots
    FOR EACH STATEMENT EXECUTE FUNCTION refuse_change();
CREATE TRIGGER trials_are_not_emptied BEFORE TRUNCATE ON trials
    FOR EACH STATEMENT EXECUTE FUNCTION refuse_change();
CREATE TRIGGER role_executions_are_not_emptied BEFORE TRUNCATE ON role_executions
    FOR EACH STATEMENT EXECUTE FUNCTION refuse_change();
CREATE TRIGGER model_calls_are_not_emptied BEFORE TRUNCATE ON model_calls
    FOR EACH STATEMENT EXECUTE FUNCTION refuse_change();


CREATE FUNCTION check_trial() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    progress text[] := ARRAY['status', 'error_category', 'started_at', 'finished_at',
                             'published_at'];
    arguments integer;
    results integer;
    recovered integer;
    running integer;
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'queued' THEN
            RAISE EXCEPTION 'A trial must begin as queued' USING ERRCODE = 'TB001';
        END IF;
        RETURN NEW;
    END IF;

    IF to_jsonb(OLD) - progress IS DISTINCT FROM to_jsonb(NEW) - progress THEN
        RAISE EXCEPTION 'The setup of a trial cannot be changed' USING ERRCODE = 'TB002';
    END IF;
    IF OLD.status = NEW.status THEN
        -- Publication is the only thing that may change without a new status.
        IF to_jsonb(OLD) - 'published_at' IS DISTINCT FROM to_jsonb(NEW) - 'published_at' THEN
            RAISE EXCEPTION 'Trial details change only with its status' USING ERRCODE = 'TB002';
        END IF;
        RETURN NEW;
    END IF;

    IF (OLD.status, NEW.status) NOT IN (
        ('queued', 'running_advocates'), ('queued', 'failed'),
        ('running_advocates', 'running_judges'), ('running_advocates', 'failed'),
        ('running_judges', 'completed'), ('running_judges', 'completed_recovered'),
        ('running_judges', 'failed')
    ) THEN
        RAISE EXCEPTION 'A trial cannot go from % to %', OLD.status, NEW.status
            USING ERRCODE = 'TB001';
    END IF;

    SELECT count(*) FILTER (WHERE output IS NOT NULL AND role_id NOT LIKE 'judge%'),
           count(*) FILTER (WHERE output IS NOT NULL),
           count(*) FILTER (WHERE status = 'recovered'),
           count(*) FILTER (WHERE status = 'running')
        INTO arguments, results, recovered, running
        FROM role_executions WHERE trial_id = NEW.id;
    IF (NEW.status = 'running_judges' AND arguments <> 4)
        OR (NEW.status = 'completed' AND (results <> 7 OR recovered <> 0))
        OR (NEW.status = 'completed_recovered' AND (results <> 7 OR recovered = 0))
        OR (NEW.status = 'failed' AND running <> 0)
    THEN
        RAISE EXCEPTION 'The role results do not allow the status %', NEW.status
            USING ERRCODE = 'TB001';
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER check_trial BEFORE INSERT OR UPDATE ON trials
    FOR EACH ROW EXECUTE FUNCTION check_trial();


CREATE FUNCTION check_role_execution() RETURNS trigger LANGUAGE plpgsql AS $$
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
        ('uncertain', 'succeeded'), ('uncertain', 'failed'),
        ('failed', 'running'), ('failed', 'recovered')
    ) THEN
        RAISE EXCEPTION 'A role cannot go from % to %', OLD.status, NEW.status
            USING ERRCODE = 'TB001';
    END IF;
    IF NEW.status = 'recovered' AND NOT trial.recovery_allowed THEN
        RAISE EXCEPTION 'Recovery was not chosen for this trial' USING ERRCODE = 'TB001';
    END IF;
    IF NEW.status = 'succeeded' AND NOT EXISTS (
        SELECT FROM model_calls WHERE id = NEW.accepted_attempt_id AND status = 'succeeded'
    ) THEN
        RAISE EXCEPTION 'A role succeeds only with a successful attempt' USING ERRCODE = 'TB001';
    END IF;
    IF NEW.status = 'failed' AND EXISTS (
        SELECT FROM model_calls WHERE trial_id = NEW.trial_id AND role_id = NEW.role_id
            AND status IN ('pending', 'uncertain')
    ) THEN
        RAISE EXCEPTION 'A role cannot fail while an attempt is unresolved'
            USING ERRCODE = 'TB001';
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER check_role_execution BEFORE INSERT OR UPDATE ON role_executions
    FOR EACH ROW EXECUTE FUNCTION check_role_execution();


CREATE FUNCTION check_model_call() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    result text[] := ARRAY['status', 'returned_model', 'provider_request_id', 'response_text',
                           'error_category', 'validation_issues', 'input_tokens',
                           'output_tokens', 'actual_cost_usd', 'latency_ms', 'finished_at'];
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

    IF to_jsonb(OLD) - result IS DISTINCT FROM to_jsonb(NEW) - result
       OR OLD.status IN ('succeeded', 'failed')
       OR OLD.status = NEW.status
    THEN
        RAISE EXCEPTION 'A recorded attempt cannot be rewritten' USING ERRCODE = 'TB002';
    END IF;
    IF NEW.status = 'pending' THEN
        RAISE EXCEPTION 'An attempt cannot become pending again' USING ERRCODE = 'TB001';
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER check_model_call BEFORE INSERT OR UPDATE ON model_calls
    FOR EACH ROW EXECUTE FUNCTION check_model_call();
"""


def upgrade() -> None:
    for script in (TABLES, CONSTRAINTS, TRIGGERS):
        op.execute(script)


def downgrade() -> None:
    raise NotImplementedError("Trial records are never dropped by a migration")
