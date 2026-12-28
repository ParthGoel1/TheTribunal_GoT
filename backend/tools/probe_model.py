"""Make one paid call with an invented case, to see how a real model and provider behave.

    python -m tools.probe_model judge_a openai/gpt-oss-120b

It needs everything that live trials need (see app/live.py) and uses the same client, prompts,
schemas, settings and checks. It never repeats a call. Each call is reserved in LEDGER before it is
sent, and a call of unknown cost keeps counting at its reservation. Trials in the database count
too. The official case can't be chosen here.
"""

import argparse
import asyncio
import fcntl
import json
import os
import sys
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.budget import read_budget
from app.contracts import OutputInvalid, check_response, parse_advocate_result, parse_judge_result
from app.costs import call_cost, requested_settings
from app.database import connect
from app.journal import CallDetails, Reply
from app.live import DATABASE, LiveInference, LiveInferenceMisconfigured, load_live
from app.model_config import check_identity
from app.pipeline import (
    OUTPUT_SCHEMAS,
    ModelError,
    ModelRequest,
    OutcomeUnknown,
    Settings,
    call_model,
)
from app.prompts import advocate_prompt, judge_prompt
from app.roles import ROLES
from app.store import StoreError
from tools.invented_case import INVENTED_ARGUMENTS, INVENTED_CASE

# What the owner allows for all development calls together: probes and trials.
CEILING = Decimal("0.80")
LEDGER = Path(__file__).parents[2] / "docs" / "live-probes.jsonl"
DETAILS = (
    "returned_model",
    "provider_name",
    "finish_reason",
    "input_tokens",
    "output_tokens",
    "reasoning_tokens",
    "latency_ms",
    "http_status",
)


class ProbeRefused(Exception):
    """Nothing was sent."""


class Ledger:
    """One line when a call is reserved and one when it ends. Lines are only added."""

    def __init__(self, path: Path) -> None:
        self.path = path

    @property
    def committed(self) -> Decimal:
        """Reported costs, plus the reservation of every call whose cost is unknown."""
        if not self.path.exists():
            return Decimal(0)
        counted: dict[str, Decimal] = {}
        try:
            for line in self.path.read_text().splitlines():
                entry = json.loads(line)
                amount = (
                    entry["reserved_usd"] if entry["event"] == "reserved" else entry["cost_usd"]
                )
                if amount is not None:
                    counted[entry["id"]] = Decimal(amount)
        except (ValueError, KeyError, TypeError, InvalidOperation) as error:
            raise ProbeRefused("The ledger is damaged, so nobody can say what is spent") from error
        return sum(counted.values(), Decimal(0))

    def reserve(self, amount: Decimal, elsewhere: Decimal, **facts: Any) -> str:
        with self.path.open("a") as file:
            # Two probes at once must not both count on the same money.
            fcntl.flock(file, fcntl.LOCK_EX)
            total = self.committed + elsewhere + amount
            if total > CEILING:
                raise ProbeRefused(f"The total could reach ${total}, above ${CEILING}")
            probe_id = str(uuid4())
            reserved = {"event": "reserved", "id": probe_id, "reserved_usd": str(amount)}
            self._write(file, reserved | facts)
        return probe_id

    def finish(self, probe_id: str, cost: Decimal | None, **facts: Any) -> None:
        with self.path.open("a") as file:
            reported = None if cost is None else str(cost)  # Zero is a report too.
            self._write(file, {"event": "ended", "id": probe_id, "cost_usd": reported} | facts)

    def _write(self, file: Any, entry: Mapping[str, Any]) -> None:
        file.write(
            json.dumps({"at": datetime.now(UTC).isoformat(timespec="seconds")} | entry) + "\n"
        )
        file.flush()
        os.fsync(file.fileno())


def probe(
    live: LiveInference, ledger: Ledger, elsewhere: Decimal, role_id: str, model_id: str
) -> dict[str, Any]:
    """Send one request and describe what came back. `elsewhere` is what trials have committed."""
    role = next((role for role in ROLES if role.id == role_id), None)
    model = next((entry for entry in live.allowlist.models if entry.id == model_id), None)
    if role is None or model is None or model.problem is not None:
        raise ProbeRefused("Choose a known role and an approved model")
    judge = role.kind == "judge"
    prompt = (
        judge_prompt(INVENTED_CASE, role.id, INVENTED_ARGUMENTS)
        if judge
        else advocate_prompt(INVENTED_CASE, role.id)
    )
    settings, schema = Settings(), OUTPUT_SCHEMAS[role.kind]
    cost = call_cost(model, prompt, schema, settings)
    request = ModelRequest(role.id, model.id, prompt, schema, settings)
    probe_id = ledger.reserve(
        cost.maximum,
        elsewhere,
        role=role.id,
        model=model.id,
        settings=requested_settings(model, settings),
    )

    answer = asyncio.run(call_model(request, live.client))
    output, issues = None, []
    if isinstance(answer, ModelError | OutcomeUnknown):
        outcome = answer.category
        details = answer.details or CallDetails()
    else:
        details = answer
        try:
            parse = parse_judge_result if judge else parse_advocate_result
            output = check_response(parse, answer.text, answer.finish_reason)
            outcome = "succeeded"
        except OutputInvalid as error:
            outcome = error.category
            issues = [f"{issue.path or 'whole reply'}: {issue.message}" for issue in error.issues]
    identity = check_identity(model, details.returned_model, details.provider_name)
    facts = {
        "outcome": outcome,
        "passed": outcome == "succeeded" and identity == "verified",
        "identity": identity,
        "issues": issues,
    } | {name: getattr(details, name) for name in DETAILS}
    # The ledger is public, and this ID belongs to the key's account: show it, don't save it.
    ledger.finish(probe_id, details.actual_cost_usd, **facts)
    known = details.actual_cost_usd
    return facts | {
        "role": role.id,
        "model": model.id,
        "provider_request_id": details.provider_request_id,
        "estimated_usd": str(cost.estimated),
        "reserved_usd": str(cost.maximum),
        "cost_usd": None if known is None else str(known),
        "output": output and output.model_dump(mode="json"),
        "text": answer.text if output is None and isinstance(answer, Reply) else None,
    }


def committed_by_trials(url: str) -> Decimal:
    engine = connect(url)
    try:
        budget = read_budget(engine)
    finally:
        engine.dispose()
    # Without a budget, no paid trial can ever have started.
    committed = Decimal(0) if budget is None else budget.committed_usd
    if committed is None:
        raise ProbeRefused("The database has a paid call that nobody can price")
    return committed


def main(arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.probe_model")
    parser.add_argument("role", help="for example judge_a")
    parser.add_argument("model", help="an approved model")
    options = parser.parse_args(arguments)
    ledger = Ledger(LEDGER)
    try:
        live = load_live(os.environ)
        if live is None:
            raise ProbeRefused("Live inference is off")
        elsewhere = committed_by_trials(os.environ[DATABASE])
        result = probe(live, ledger, elsewhere, options.role, options.model)
    except (ProbeRefused, LiveInferenceMisconfigured, StoreError) as error:
        print(f"Nothing was sent. {error}.", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, ensure_ascii=False))
    print(f"Committed in all: ${ledger.committed + elsewhere} of ${CEILING}")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
