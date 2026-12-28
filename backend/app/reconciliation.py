"""Settle trials whose runner is gone. No model is ever called here."""

import asyncio
import logging

from sqlalchemy.exc import SQLAlchemyError

from app.database import storage_status
from app.store import StoreError, TrialStore

logger = logging.getLogger(__name__)

RECONCILE_SECONDS = 30


def reconcile_interrupted(store: TrialStore) -> None:
    for trial_id in store.interrupted_trials():
        try:
            status = store.reconcile_trial(trial_id)
        except (StoreError, SQLAlchemyError) as error:
            # One bad record must not keep the others waiting. The next pass tries it again.
            logger.error("Could not settle an interrupted trial: %s", type(error).__name__)
        else:
            if status:
                logger.warning("Settled interrupted trial %s as %s", trial_id, status)


async def keep_reconciling(store: TrialStore, seconds: float = RECONCILE_SECONDS) -> None:
    """Settle interrupted trials at startup, then regularly.

    Repeating covers a database that was unavailable at startup or that failed during a trial.
    A trial with a live runner is left alone, whichever process runs it.
    """
    while True:
        try:
            if await asyncio.to_thread(storage_status, store.engine) == "ready":
                await asyncio.to_thread(reconcile_interrupted, store)
        except (StoreError, SQLAlchemyError) as error:
            logger.warning("Could not look for interrupted trials: %s", type(error).__name__)
        await asyncio.sleep(seconds)
