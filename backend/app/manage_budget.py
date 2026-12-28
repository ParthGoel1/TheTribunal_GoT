"""Set and check the budget for paid inference from a terminal on the server.

    python -m app.manage_budget show
    python -m app.manage_budget set 1.00 --daily-trials 5 --note "Development"
    python -m app.manage_budget settle ATTEMPT_ID COST_USD

Nothing paid can start before a budget is set, and `set 0` stops the next call of a running trial.
`settle` records what the provider's own usage page says about a call of unknown cost.
"""

import argparse
import os
import sys
from decimal import Decimal, InvalidOperation
from uuid import UUID, uuid4

from sqlalchemy import Engine

from app.budget import read_budget, set_budget, unknown_costs
from app.database import connect
from app.journal import CallDetails
from app.store import StoreError, TrialStore


def main(arguments: list[str]) -> int:
    options = _parser().parse_args(arguments)
    url = os.environ.get("TRIBUNAL_DATABASE_URL")
    if not url:
        return _problem("Set TRIBUNAL_DATABASE_URL to the database that holds the trials.")
    engine = connect(url)
    try:
        match options.action:
            case "show":
                _show(engine)
            case "set":
                if not options.note.strip():
                    return _problem("Say what this budget is for.")
                set_budget(engine, options.limit, options.daily_trials, options.note.strip())
                _show(engine)
            case "settle":
                details = CallDetails(actual_cost_usd=options.cost)
                TrialStore(engine).record_correction(uuid4(), options.attempt, details)
                print("Recorded. The original record is kept.")
    except StoreError as error:
        return _problem(f"{error}.")
    finally:
        engine.dispose()
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.manage_budget")
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("show", help="show the budget and calls of unknown cost")
    change = actions.add_parser("set", help="replace the budget; earlier ones stay on record")
    change.add_argument("limit", type=_dollars, help="total for this database, in US dollars")
    change.add_argument("--daily-trials", type=_count, default=5, help="paid trials per reviewer")
    change.add_argument("--note", required=True, help="what it is for")
    settle = actions.add_parser("settle", help="record the real cost of a call")
    settle.add_argument("attempt", type=UUID)
    settle.add_argument("cost", type=_dollars, help="the whole cost of the call, in US dollars")
    return parser


def _dollars(value: str) -> Decimal:
    try:
        amount = Decimal(value)
    except InvalidOperation:
        raise argparse.ArgumentTypeError("not an amount") from None
    if not amount.is_finite() or not 0 <= amount <= 100_000:
        raise argparse.ArgumentTypeError("not a usable amount")
    return amount


def _count(value: str) -> int:
    if not value.isdecimal():
        raise argparse.ArgumentTypeError("not a whole number")
    return int(value)


def _show(engine: Engine) -> None:
    _show_budget(engine)
    if calls := unknown_costs(engine):
        print("\nCalls of unknown cost. Look each one up at the provider, then settle it:")
        for attempt, model, reserved, request_id, created in calls:
            # Calls from before migration 0005 have no reservation, so they stop all paid work.
            counted = "stops all paid work" if reserved is None else f"counts as ${reserved:.4f}"
            print(
                f"{attempt}  {created:%Y-%m-%d %H:%M} UTC  {model}  {counted}"
                f"  request {request_id or 'unknown'}"
            )


def _show_budget(engine: Engine) -> None:
    budget = read_budget(engine)
    if budget is None:
        print("No budget is set, so nothing paid can start.")
        return
    print(f"Limit      ${budget.limit_usd:.2f}  ({budget.note}, set {budget.set_at:%d %B %Y})")
    if budget.committed_usd is None:
        print("Committed  unknown, so nothing paid can start")
    else:
        print(f"Committed  ${budget.committed_usd:.4f}")
        print(f"Left       ${max(Decimal(0), budget.limit_usd - budget.committed_usd):.4f}")
    print(f"Paid trials per reviewer in 24 hours: {budget.daily_trials_per_reviewer}")


def _problem(message: str) -> int:
    print(message, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
