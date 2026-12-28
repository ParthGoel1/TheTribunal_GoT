"""Provision and revoke reviewers from a terminal on the server.

    python -m app.manage_reviewers add "Course reviewer"
    python -m app.manage_reviewers list
    python -m app.manage_reviewers new-code REVIEWER_ID
    python -m app.manage_reviewers revoke REVIEWER_ID

A code is shown once and can't be recovered, only replaced. There is no web page for this.
"""

import argparse
import os
import sys
from uuid import UUID

from app.access import ReviewerAccess
from app.database import connect
from app.store import StoreError, TrialStore, run, transaction


def main(arguments: list[str]) -> int:
    options = _parser().parse_args(arguments)
    url = os.environ.get("TRIBUNAL_DATABASE_URL")
    if not url:
        return _problem("Set TRIBUNAL_DATABASE_URL to the database that holds the reviewers.")
    engine = connect(url)
    store = TrialStore(engine)
    access = ReviewerAccess(store)
    try:
        match options.action:
            case "add":
                if not options.label.strip():
                    return _problem("Give the reviewer a label.")
                reviewer = store.add_reviewer(
                    options.label.strip(), "owner" if options.owner else "reviewer"
                )
                print(f"Added reviewer {reviewer}")
                _show_code(access.issue_code(reviewer))
            case "new-code":
                _show_code(access.issue_code(options.reviewer))
            case "revoke":
                access.revoke(options.reviewer)
                print("Revoked. The reviewer is signed out, and their trials are kept.")
            case "list":
                _show_reviewers(store)
    except StoreError as error:
        return _problem(f"{error}.")
    finally:
        engine.dispose()
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.manage_reviewers")
    actions = parser.add_subparsers(dest="action", required=True)
    add = actions.add_parser("add", help="create a reviewer and show their access code once")
    add.add_argument("label", help="a private label; avoid personal details")
    add.add_argument("--owner", action="store_true", help="the project owner")
    actions.add_parser("list", help="list reviewers without their codes")
    replace = actions.add_parser("new-code", help="replace a lost code and end its sessions")
    replace.add_argument("reviewer", type=UUID)
    revoke = actions.add_parser("revoke", help="stop a reviewer from signing in")
    revoke.add_argument("reviewer", type=UUID)
    return parser


def _show_code(code: str) -> None:
    print(f"Access code: {code}")
    print("Give it to the reviewer privately. It can't be shown again.")


def _show_reviewers(store: TrialStore) -> None:
    with transaction(store.engine) as connection:
        reviewers = run(connection, "SELECT * FROM reviewers ORDER BY created_at").all()
    for reviewer in reviewers:
        state = "revoked" if reviewer.revoked_at else "active"
        print(f"{reviewer.id}  {state:8}  {reviewer.role:8}  {reviewer.label}")


def _problem(message: str) -> int:
    print(message, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
