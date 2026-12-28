"""Runs trials in the background of this process, apart from the requests that start them.

A trial is protected from running twice by its claim and its status in PostgreSQL (see
store.py), not by this class. A trial whose runner disappears is settled by reconciliation.
"""

import asyncio
import logging
from uuid import UUID

from app.case_assets import Case
from app.execution import SAVE_DELAYS, run_stored_trial
from app.pipeline import ModelClient
from app.store import InvalidTransition, TrialAlreadyRunning, TrialEnded, TrialStore

logger = logging.getLogger(__name__)


class TrialRunner:
    def __init__(self, store: TrialStore, grace_seconds: float = 20) -> None:
        self.store = store
        self.grace_seconds = grace_seconds
        self.active: dict[UUID, asyncio.Task[None]] = {}  # Also keeps the tasks alive.
        self._stopping = False

    def launch(self, trial_id: UUID, case: Case, client: ModelClient) -> None:
        """Run a queued trial. Repeating this for the same trial is harmless."""
        if self._stopping or trial_id in self.active:
            return
        task = asyncio.create_task(self._run(trial_id, case, client))
        self.active[trial_id] = task
        task.add_done_callback(lambda _: self.active.pop(trial_id, None))

    async def _run(self, trial_id: UUID, case: Case, client: ModelClient) -> None:
        try:
            status = await run_stored_trial(self.store, trial_id, case, client, SAVE_DELAYS)
        except TrialEnded:
            logger.warning("Trial %s was settled elsewhere while it still ran", trial_id)
        except (InvalidTransition, TrialAlreadyRunning):
            logger.info("Trial %s has already been picked up", trial_id)
        except Exception as error:
            # The message can hold model or database details, so record only the type.
            logger.error("Trial %s stopped early: %s", trial_id, type(error).__name__)
        else:
            logger.info("Trial %s ended as %s", trial_id, status)

    async def stop(self) -> None:
        """Give running trials a moment to finish, then abandon them.

        An abandoned trial is settled as interrupted the next time an app looks for one."""
        self._stopping = True
        tasks = list(self.active.values())
        if not tasks:
            return
        _, unfinished = await asyncio.wait(tasks, timeout=self.grace_seconds)
        for task in unfinished:
            task.cancel()
        await asyncio.gather(*unfinished, return_exceptions=True)
