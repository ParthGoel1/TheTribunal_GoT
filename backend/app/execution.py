"""Run a stored trial: the shared pipeline, with every step saved to PostgreSQL."""

import asyncio
import json
import logging
from collections.abc import Callable, Sequence
from time import monotonic
from typing import Any, Literal
from uuid import UUID, uuid4

from sqlalchemy.exc import DBAPIError

from app.case_assets import Case
from app.contracts import AdvocateResult, JudgeResult
from app.costs import call_cost, requested_settings
from app.issues import Issue
from app.journal import (
    Attempt,
    CallDetails,
    DoubtCategory,
    FailureCategory,
    Reply,
    TrialStatus,
    TrialStopped,
)
from app.pipeline import ModelClient, ModelRequest, Settings, conduct_trial
from app.snapshots import snapshot_trial
from app.store import (
    BudgetRefused,
    InvalidTransition,
    StorageNotMigrated,
    StorageUnavailable,
    TrialPlan,
    TrialStore,
)

logger = logging.getLogger(__name__)

# About 30 seconds in all. An unsaved reply exists only in memory while these run.
SAVE_DELAYS = (0.25, 0.5, 1, 2, 4, 8, 15)
# No repeat begins later than this, however slowly each one fails. store.SETTLE_MARGIN relies on it.
SAVE_SECONDS = 40


class StoreJournal:
    """Saves each step, repeating only the save if storage fails. Every save is safe to repeat."""

    def __init__(
        self,
        store: TrialStore,
        trial_id: UUID,
        plan: TrialPlan,
        save_delays: Sequence[float] = SAVE_DELAYS,
    ) -> None:
        self.store = store
        self.trial_id = trial_id
        self.plan = plan
        self.save_delays = save_delays

    async def advance(self, status: Literal["running_advocates", "running_judges"]) -> None:
        await self._save(self.store.advance_trial, self.trial_id, status)

    async def finish(self, status: TrialStatus, error_category: str | None = None) -> None:
        if status == "failed":
            await self._save(self.store.fail_trial, self.trial_id, error_category)
        else:
            await self._save(self.store.advance_trial, self.trial_id, status)

    async def begin(self, request: ModelRequest) -> Attempt:
        attempt_id = uuid4()  # Chosen once, so that repeating the save can't create two attempts.
        model = self.plan.models.get(request.model)
        cost = None
        if model and not self.plan.synthetic:
            cost = call_cost(model, request.prompt, request.output_schema, request.settings)
        try:
            number = await self._save(
                self.store.begin_attempt,
                self.trial_id,
                request.role_id,
                attempt_id,
                cost and cost.estimated,
                cost and cost.maximum,
                requested_settings(model, request.settings),
            )
        except BudgetRefused as refusal:
            logger.warning("Trial %s may not send another call: %s", self.trial_id, refusal)
            raise TrialStopped("budget_refused") from refusal
        return Attempt(attempt_id, request.role_id, number)

    async def not_sent(self, attempt: Attempt) -> None:
        await self._save(self.store.record_not_sent, attempt.id)

    async def received(self, attempt: Attempt, reply: Reply) -> None:
        try:
            await self._save(self.store.record_reply, attempt.id, reply)
        except DBAPIError as error:
            # PostgreSQL refused something about it for good. The text matters most, so keep that.
            logger.error("Saving a reply without its details (%s)", type(error).__name__)
            await self._save(self.store.record_reply, attempt.id, Reply(text=reply.text))

    async def succeeded(
        self, attempt: Attempt, reply: Reply, output: AdvocateResult | JudgeResult
    ) -> None:
        await self._save(self.store.record_success, attempt.id, reply)

    async def failed(
        self,
        attempt: Attempt,
        category: FailureCategory,
        issues: Sequence[Issue] = (),
        reply: CallDetails | None = None,
    ) -> None:
        await self._save(self.store.record_failure, attempt.id, category, issues, reply)

    async def uncertain(
        self, attempt: Attempt, category: DoubtCategory, reply: CallDetails | None = None
    ) -> None:
        await self._save(self.store.record_uncertain, attempt.id, category, reply)

    async def recover(self, role_id: str) -> AdvocateResult | None:
        return await self._save(self.store.recover_argument, self.trial_id, role_id)

    async def _save(self, operation: Callable[..., Any], *values: Any) -> Any:
        """Repeat only what may work next time. A refusal by PostgreSQL is raised at once."""
        give_up = monotonic() + SAVE_SECONDS
        for delay in (*self.save_delays, None):
            try:
                return await asyncio.to_thread(operation, *values)
            except StorageUnavailable as error:
                too_late = delay is None or monotonic() + delay > give_up
                if too_late or isinstance(error, StorageNotMigrated):
                    raise
                # The message can name the host or user, so record only the type.
                logger.warning("Saving failed (%s); repeating the save", type(error).__name__)
            await asyncio.sleep(delay)


async def run_stored_trial(
    store: TrialStore,
    trial_id: UUID,
    case: Case,
    client: ModelClient,
    save_delays: Sequence[float] = SAVE_DELAYS,
) -> TrialStatus:
    """Run a queued trial to its end and return its final status.

    An error means the trial could not be recorded to its end. It then has no runner, and
    reconciliation settles it (see reconciliation.py). A trial is never resumed.
    """
    claim = store.claim(trial_id)
    await asyncio.to_thread(claim.__enter__)
    try:
        plan = await asyncio.to_thread(store.trial_plan, trial_id)
        if plan.status != "queued":
            raise InvalidTransition("Only a queued trial can be run")
        journal = StoreJournal(store, trial_id, plan, save_delays)
        snapshot = await asyncio.to_thread(store.get_snapshot, plan.snapshot_hash)
        settings = Settings.model_validate(json.loads(snapshot.content)["settings"])
        if snapshot_trial(case, settings) != snapshot:
            # The requests would not match the record of what this trial used.
            await journal.finish("failed", "case_changed")
        else:
            try:
                await conduct_trial(case, plan.assignments, client, settings, journal, plan.limits)
            except (StorageUnavailable, DBAPIError):
                store.mark_calls_over(trial_id)  # The pipeline waits for every call it sent.
                raise
        return (await asyncio.to_thread(store.trial_plan, trial_id)).status
    finally:
        await asyncio.to_thread(claim.__exit__, None, None, None)
