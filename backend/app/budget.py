"""The budget for paid inference in this database. PostgreSQL enforces it (see migration 0005).

It covers only the calls recorded here. A limit on the provider's key is still needed, because it
also covers calls made elsewhere with the same key.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import Engine

from app.store import run, transaction


@dataclass(frozen=True)
class Budget:
    """For the owner only. Reviewers learn just whether their trial can start."""

    limit_usd: Decimal
    daily_trials_per_reviewer: int
    note: str
    set_at: datetime
    # Costs so far, plus what is reserved for running trials and calls of unknown cost.
    committed_usd: Decimal | None


def set_budget(engine: Engine, limit_usd: Decimal, daily_trials: int, note: str) -> None:
    """Replace the limits. Lower ones also stop the next attempt of a running trial."""
    with transaction(engine) as connection:
        run(
            connection,
            "INSERT INTO inference_budgets (limit_usd, daily_trials_per_reviewer, note)"
            " VALUES (:limit, :daily, :note)",
            limit=limit_usd,
            daily=daily_trials,
            note=note,
        )


def read_budget(engine: Engine) -> Budget | None:
    with transaction(engine) as connection:
        budget = run(
            connection,
            "SELECT limit_usd, daily_trials_per_reviewer, note, set_at,"
            " (SELECT CASE WHEN bool_or(committed_usd IS NULL) THEN NULL"
            "   ELSE coalesce(sum(committed_usd), 0) END FROM trial_commitments) AS committed_usd"
            " FROM inference_budgets ORDER BY position DESC LIMIT 1",
        ).first()
    return None if budget is None else Budget(**budget._mapping)


def refusal_for(engine: Engine, reviewer_id: UUID, maximum_usd: Decimal) -> str | None:
    """Why a trial would be refused now, or None. Only starting it decides for certain."""
    with transaction(engine) as connection:
        return run(
            connection,
            "SELECT budget_refusal(:reviewer, :maximum, 1)",
            reviewer=reviewer_id,
            maximum=maximum_usd,
        ).scalar_one()


def unknown_costs(engine: Engine) -> list[tuple[UUID, str, Decimal | None, str | None, datetime]]:
    """Ended paid calls whose cost is unknown: each with its reservation, which counts until then.

    A call from before migration 0005 has none. It stops all paid work until it is settled."""
    with transaction(engine) as connection:
        return run(
            connection,
            "SELECT model_calls.id, requested_model, model_calls.reserved_cost_usd,"
            " provider_request_id, model_calls.created_at"
            " FROM model_calls JOIN call_costs ON attempt_id = model_calls.id"
            " JOIN trials ON trials.id = model_calls.trial_id"
            " WHERE NOT synthetic AND cost_status = 'unknown'"
            " AND model_calls.status IN ('succeeded', 'failed', 'uncertain')"
            " ORDER BY model_calls.created_at",
        ).all()
