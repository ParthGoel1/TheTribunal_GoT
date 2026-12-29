"""FR-10, NFR-01; AC-11, AC-24: a reply is kept whatever its provider says about usage or cost."""

import asyncio
from decimal import Decimal
from time import monotonic
from typing import Any

import pytest
from sqlalchemy.exc import DBAPIError

from app.execution import run_stored_trial
from app.journal import CallDetails, Reply
from app.pipeline import ModelRequest
from app.store import StorageUnavailable
from tests.test_execution import FlakyStore, begin, run  # noqa: F401 (fixtures)
from tests.test_pipeline import RecordingClient, valid_reply
from tests.test_store import count, execute

NAN, INFINITY = float("nan"), float("inf")
UNUSABLE = [
    *(("input_tokens", value) for value in (-1, 2**31, 12.5, NAN, "12", True, {}, [1])),
    *(("output_tokens", value) for value in (-1, 10**30, INFINITY, b"1")),
    *(("latency_ms", value) for value in (-5, 2**31, 0.5, "fast")),
    *(
        ("actual_cost_usd", value)
        for value in (-0.01, 10**5000, 1e9, NAN, INFINITY, Decimal("NaN"))
    ),
    *(("actual_cost_usd", value) for value in (Decimal("sNaN"), "0.01", True, {"usd": 1})),
    *(("provider_request_id", value) for value in ({"id": 1}, 7, "", "  ", "x" * 501, b"id")),
    *(("returned_model", value) for value in (["m"], 7, "", "x" * 501)),
]


@pytest.mark.parametrize(("name", "value"), UNUSABLE, ids=lambda value: str(type(value).__name__))
def test_unusable_details_become_unknown_and_never_zero(name: str, value: Any) -> None:
    reply = Reply(text="original", **{name: value})
    assert reply.text == "original"
    assert getattr(reply, name) is None


def test_usable_details_are_kept() -> None:
    reply = Reply(
        text="",
        returned_model="vendor/model",
        provider_request_id="gen-1",
        input_tokens=0,
        output_tokens=2**31 - 1,
        actual_cost_usd=0.00012,
        latency_ms=0,
    )
    assert (reply.input_tokens, reply.output_tokens, reply.latency_ms) == (0, 2**31 - 1, 0)
    assert (reply.returned_model, reply.provider_request_id) == ("vendor/model", "gen-1")
    assert reply.actual_cost_usd == Decimal("0.00012")
    assert Reply(text="", actual_cost_usd=0).actual_cost_usd == 0


def test_a_tiny_cost_is_rounded_up_and_never_becomes_free() -> None:
    assert Reply(text="", actual_cost_usd=1e-12).actual_cost_usd == Decimal("0.00000001")


def test_ignored_details_are_logged_by_name_only(caplog) -> None:
    Reply(text="private", provider_request_id={"key": "secret"}, input_tokens=-1)
    assert "provider_request_id" in caplog.text and "input_tokens" in caplog.text
    assert "secret" not in caplog.text and "private" not in caplog.text


def test_a_reply_without_text_is_a_fault_in_the_client() -> None:
    with pytest.raises(TypeError):
        Reply(text=None)  # type: ignore[arg-type]


def test_a_trial_completes_when_every_detail_is_unusable(store, begin, run) -> None:  # noqa: F811
    class Odd(RecordingClient):
        async def complete(self, request: ModelRequest) -> Reply:
            await super().complete(request)
            return Reply(
                text=valid_reply(request.role_id),
                returned_model=["m"],  # type: ignore[arg-type]
                provider_request_id={"id": 1},  # type: ignore[arg-type]
                input_tokens=-1,
                output_tokens=2**31,
                actual_cost_usd=NAN,  # type: ignore[arg-type]
                latency_ms=-5,
            )

    record = run(begin(), Odd())
    assert record.status == "completed"
    assert record.known_cost_usd == 0 and record.cost_is_complete is False
    for role in record.roles:
        [attempt] = role.attempts
        assert attempt.original_text == valid_reply(role.role_id)
        assert attempt.input_tokens is attempt.actual_cost_usd is attempt.latency_ms is None


# Permanent and temporary failures of a save


def test_a_reply_is_kept_even_if_postgresql_refuses_its_details(store, begin, run) -> None:  # noqa: F811
    """A second line of defence, for a rule that the cleaning above does not know about."""
    execute(store, "ALTER TABLE model_calls ADD CONSTRAINT unforeseen CHECK (input_tokens <> 7)")

    class Refused(RecordingClient):
        async def complete(self, request: ModelRequest) -> Reply:
            await super().complete(request)
            return Reply(text=valid_reply(request.role_id), input_tokens=7)

    started = monotonic()
    client = Refused()
    record = run(begin(), client, save_delays=(12,))
    assert monotonic() - started < 10, "a permanent refusal was repeated"
    assert record.status == "completed"
    assert len(client.requests) == 7
    assert record.roles[0].attempts[0].original_text == valid_reply("jon_snow")
    assert record.roles[0].attempts[0].input_tokens is None


def test_a_permanent_refusal_is_not_repeated(store, begin, case) -> None:  # noqa: F811
    trial, client = begin(), RecordingClient()
    execute(
        store, "ALTER TABLE model_calls ADD CONSTRAINT unforeseen CHECK (status = 'x') NOT VALID"
    )
    started = monotonic()
    with pytest.raises(DBAPIError):
        asyncio.run(run_stored_trial(store, trial, case, client, save_delays=(12,)))
    assert monotonic() - started < 10
    assert client.requests == []


def test_a_missing_table_is_not_waited_for(store, begin, case) -> None:  # noqa: F811
    trial = begin()
    execute(store, "ALTER TABLE model_calls RENAME TO gone")
    started = monotonic()
    with pytest.raises(StorageUnavailable):
        asyncio.run(run_stored_trial(store, trial, case, RecordingClient(), save_delays=(12,)))
    assert monotonic() - started < 10


def test_a_temporary_failure_is_still_repeated(store, database, begin, run) -> None:  # noqa: F811
    client = RecordingClient()
    flaky = FlakyStore(database, "record_reply", times=3)
    assert run(begin(), client, using=flaky).status == "completed"
    assert len(client.requests) == count(store, "model_calls") == 7


@pytest.mark.parametrize("value", ["the provider's own words", "", 429, ["provider"], None])
def test_a_reason_that_isnt_ours_is_dropped(value) -> None:
    """Even if a future adapter hands on what a provider wrote."""
    assert CallDetails(rate_limit_reason=value).rate_limit_reason is None
    assert CallDetails(rate_limit_reason="account").rate_limit_reason == "account"
