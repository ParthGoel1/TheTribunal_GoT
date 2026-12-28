"""Run by test_lost_claims.py in its own process: a healthy runner whose calls take a while."""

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


class PatientClient:
    """Reports each call and answers once the file `go` exists."""

    def __init__(self, go: Path) -> None:
        self.go = go

    async def complete(self, request: ModelRequest) -> Reply:
        print(request.role_id, flush=True)
        while not self.go.exists():
            await asyncio.sleep(0.05)
        return Reply(text=valid_reply(request.role_id))


if __name__ == "__main__":
    url, trial, directory, manifest, go = sys.argv[1:]
    case = load_case(Path(directory), Path(manifest))
    client = PatientClient(Path(go))
    print(asyncio.run(run_stored_trial(TrialStore(connect(url)), UUID(trial), case, client)))
