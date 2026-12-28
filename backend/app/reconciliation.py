"""Settle trials whose runner is gone. No model is ever called here."""

import asyncio
import logging

from app.database import storage_status
from app.store import TrialStore

logger = logging.getLogger(__name__)

RECONCILE_SECONDS = 30


def reconcile_interrupted(store: TrialStore) -> None:
    for trial_id in store.interrupted_trials():
        try:
            status = store.reconcile_trial(trial_id)
        except Exception as error:
            # One bad record must not keep the others waiting. The next pass tries it again.
            # A message can hold private text, so record only the type.
            logger.error("Could not settle trial %s: %s", trial_id, type(error).__name__)
        else:
            if status:
                logger.warning("Settled interrupted trial %s as %s", trial_id, status)


async def keep_reconciling(store: TrialStore, seconds: float = RECONCILE_SECONDS) -> None:
    """Settle interrupted trials at startup, then regularly.

    Repeating covers a database that was unavailable at startup or that failed during a trial.
    A trial is left alone while its runner is alive or its calls may still be answered.
    """
    while True:
        try:
            if await asyncio.to_thread(storage_status, store.engine) == "ready":
                await asyncio.to_thread(reconcile_interrupted, store)
        except Exception as error:  # Nothing may end this loop except stopping the app.
            logger.error("Could not look for interrupted trials: %s", type(error).__name__)
        await asyncio.sleep(seconds)
