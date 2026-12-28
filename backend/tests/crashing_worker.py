"""Run by test_crash.py in its own process, which is then killed in the middle of a trial."""

import asyncio
import sys
from pathlib import Path
from uuid import UUID

from app.case_assets import load_case
from app.database import connect
from app.execution import run_stored_trial
from app.pipeline import ModelRequest, Reply
from app.store import TrialStore
from tests.test_pipeline import valid_reply


class StallingClient:
    """Answers for one advocate; every other call never returns."""

    async def complete(self, request: ModelRequest) -> Reply:
        print(request.role_id, flush=True)
        if request.role_id != "jon_snow":
            await asyncio.sleep(3600)
        return Reply(text=valid_reply(request.role_id))


if __name__ == "__main__":
    url, trial, directory, manifest = sys.argv[1:]
    case = load_case(Path(directory), Path(manifest))
    asyncio.run(run_stored_trial(TrialStore(connect(url)), UUID(trial), case, StallingClient()))
