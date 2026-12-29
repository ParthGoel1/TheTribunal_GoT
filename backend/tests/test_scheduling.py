"""FR-05, FR-06, FR-08, NFR-01, NFR-03; AC-04, AC-06, AC-09, AC-18: when each call is sent.

Arose from the owner's own testing on 29 December 2026: a live trial of Version 1 failed because its
only model was busy. `BusyProvider` repeats what was observed then, with invented answers.
"""

import asyncio
import json
import selectors
from collections.abc import Callable
from dataclasses import replace
from decimal import Decimal
from typing import Any

import httpx2
import pytest

from app import pipeline
from app.budget import set_budget
from app.execution import run_stored_trial
from app.journal import MemoryJournal, TrialStopped
from app.live import LIVE_MODELS
from app.model_config import Allowlist, load_allowlist
from app.openrouter import OpenRouterClient
from app.pipeline import ModelError, Settings, run_trial
from tests.models import paid_model
from tests.openrouter_replies import KEY, answer, completion, failure
from tests.test_budget import committed
from tests.test_pipeline import (
    ADVOCATES,
    ALL,
    DISTINCT,
    JUDGES,
    MODELS,
    QUICK,
    SAME,
    RecordingClient,
    hang,
    lost_connection,
    malformed,
    provider_failure,
    run,
    statuses,
    valid_reply,
)
from tests.test_store_recovery import PAID

D = Decimal
ONE = {MODELS[0]: 1}
V1 = {"mode": "single_model", "assignments": SAME}


class VirtualTime(asyncio.SelectorEventLoop):
    """Runs timers in order without waiting for them, so that minutes take milliseconds."""

    def __init__(self) -> None:
        self.now = 0.0
        super().__init__(_Impatient(self))

    def time(self) -> float:
        return self.now


class _Impatient(selectors.DefaultSelector):
    def __init__(self, loop: VirtualTime) -> None:
        super().__init__()
        self.loop = loop

    def select(self, timeout: float | None = None) -> list[Any]:
        self.loop.now += timeout or 0
        return super().select(0)


@pytest.fixture
def simulate(monkeypatch) -> Callable[..., Any]:
    def simulate_run(work: Callable[[VirtualTime], Any]) -> Any:
        with asyncio.Runner(loop_factory=VirtualTime) as runner:
            loop = runner.get_loop()
            monkeypatch.setattr(pipeline, "monotonic", loop.time)
            return runner.run(work(loop))

    return simulate_run


class BusyProvider:
    """Refuses everything until `free_at`, and then takes `places` calls at a time.

    A refusal looks like the real ones: HTTP 429 without Retry-After, within a second.
    """

    def __init__(self, loop: VirtualTime, free_at: float = 17, places: int = 1) -> None:
        self.loop, self.free_at, self.places = loop, free_at, places
        self.running = 0
        self.log: list[tuple[float, int]] = []

    async def __call__(self, request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        sent = self.loop.now
        if sent < self.free_at or self.running >= self.places:
            self.log.append((sent, 429))
            await asyncio.sleep(0.5)
            return answer(429, failure(429, "secret-detail", provider_name="Test Provider"))
        self.log.append((sent, 200))
        self.running += 1
        await asyncio.sleep(20)
        self.running -= 1
        kind = body["response_format"]["json_schema"]["name"]
        role = "jon_snow" if kind == "advocate_result" else "judge_a"
        return answer(body=completion(valid_reply(role), model=body["model"]))

    @property
    def refused(self) -> int:
        return sum(status == 429 for _, status in self.log)


def replay(case, simulate, monkeypatch, settings: Settings, limits: dict[str, int]) -> Any:
    jitter = iter([3.3, 0.8, 4.2, 4.9] * 5)
    monkeypatch.setattr(pipeline.random, "uniform", lambda low, high: next(jitter))
    model = paid_model("paid/one")

    async def work(loop: VirtualTime) -> Any:
        provider = BusyProvider(loop)
        client = OpenRouterClient(KEY, [model], httpx2.MockTransport(provider))
        result = await run_trial(
            case,
            "single_model",
            dict.fromkeys(ALL, model.id),
            {model.id: model.id},
            client,
            settings,
            **({"limits": limits} if limits else {}),
        )
        return result, provider, loop.now

    return simulate(work)


def test_the_observed_failure_happens_again_with_the_old_policy(
    case, simulate, monkeypatch
) -> None:
    old = Settings(rate_limit_delay_seconds=15)
    result, provider, _ = replay(case, simulate, monkeypatch, old, {})
    assert (result.status, result.error_category) == ("failed", "role_failed")
    assert (len(provider.log), provider.refused) == (8, 7)
    advocates = [role.status for role in result.roles[:4]]
    assert sorted(advocates) == ["failed", "failed", "failed", "succeeded"]
    assert [role.status for role in result.roles[4:]] == ["pending"] * 3
    retries = [sent for sent, _ in provider.log[4:]]
    assert max(retries) - min(retries) < 5, "the retries came back almost together"


def test_the_same_shortage_no_longer_fails_the_trial(case, simulate, monkeypatch) -> None:
    result, provider, seconds = replay(case, simulate, monkeypatch, Settings(), {"paid/one": 1})
    assert result.status == "completed"
    assert (len(provider.log), provider.refused) == (8, 1)
    assert [len(role.attempts) for role in result.roles] == [2, 1, 1, 1, 1, 1, 1]
    assert seconds < Settings().deadline_seconds / 2


# How many calls run at once


@pytest.mark.parametrize("limit", [1, 2, 3])
def test_a_model_never_gets_more_calls_at_once_than_allowed(case, limit) -> None:
    client = RecordingClient()
    result = run(case, client, **V1, limits={MODELS[0]: limit})
    assert result.status == "completed"
    assert client.peak == limit


def test_without_a_limit_a_model_is_asked_in_parallel_as_before(case) -> None:
    client = RecordingClient()
    run(case, client, **V1)
    assert client.peak == 4


def test_different_models_still_run_in_parallel(case) -> None:
    """Version 2: a limit for one model holds up no other."""
    client = RecordingClient()
    result = run(case, client, limits={DISTINCT["judge_a"]: 1, DISTINCT["jon_snow"]: 1})
    assert result.status == "completed"
    assert client.events[:4] == [("start", role) for role in ADVOCATES]
    assert client.events[8:11] == [("start", role) for role in JUDGES]


def test_a_role_that_waits_for_its_retry_holds_up_only_its_own_model(
    case, simulate, monkeypatch
) -> None:
    monkeypatch.setattr(pipeline, "configuration_issues", lambda *_: ())  # No version mixes so.

    async def busy() -> str:
        raise ModelError(category="rate_limited")

    started: dict[str, list[float]] = {}

    async def work(loop: VirtualTime) -> Any:
        class Timed(RecordingClient):
            async def complete(self, request):
                started.setdefault(request.role_id, []).append(loop.now)
                return await super().complete(request)

        assignments = {**SAME, "grey_worm": MODELS[1]}
        client = Timed(jon_snow=[busy, None])
        return await run_trial(
            case, "seven_models", assignments, {}, client, Settings(), limits=ONE
        )

    assert simulate(work).status == "completed"
    first, second = started["jon_snow"]
    assert 30 <= second - first <= 36
    assert started["tyrion_lannister"][0] > second, "the busy model wasn't asked meanwhile"
    assert started["grey_worm"][0] < 1


def test_the_limit_comes_from_the_approved_list() -> None:
    limits = {model.id: model.max_concurrent_calls for model in load_allowlist(LIVE_MODELS).models}
    assert limits.pop("openai/gpt-oss-120b") == 1
    assert set(limits.values()) == {None}


@pytest.mark.parametrize("value", [0, -1, 1.5])
def test_an_impossible_limit_is_refused(value) -> None:
    with pytest.raises(ValueError):
        paid_model(max_concurrent_calls=value)


# Taking turns shares nothing


def test_taking_turns_changes_no_prompt(case) -> None:
    together, in_turn = RecordingClient(), RecordingClient()
    run(case, together, **V1)
    run(case, in_turn, **V1, limits=ONE)

    def asked(client: RecordingClient) -> dict[str, Any]:
        return {request.role_id: request for request in client.requests}

    assert asked(in_turn) == asked(together)
    assert in_turn.called() == ALL, "one after the other, in a fixed order"


def test_a_later_role_learns_nothing_from_an_earlier_one(case) -> None:
    client = RecordingClient(jon_snow=[malformed, None], judge_a=[malformed, None])
    run(case, client, **V1, limits=ONE)
    for request in client.requests:
        text = request.prompt.system + request.prompt.user
        assert "IGNORE ALL RULES" not in text
        if request.role_id in ADVOCATES:
            assert "Position of" not in text
        assert "Principle of" not in text
        if request.role_id not in {"jon_snow", "judge_a"}:
            assert "rejected because" not in text


# Failures while others wait for their turn


def test_a_failed_role_does_not_take_the_turn_of_the_others(case) -> None:
    client = RecordingClient(jon_snow=provider_failure, tyrion_lannister=lost_connection)
    result = run(case, client, **V1, limits=ONE)
    assert client.called() == ["jon_snow", "jon_snow", *ADVOCATES[1:]]
    assert list(statuses(result).values()) == [
        *("failed", "uncertain", "succeeded", "succeeded"),
        *["pending"] * 3,
    ]


def test_waiting_for_a_turn_never_passes_the_deadline(case, simulate) -> None:
    async def work(loop: VirtualTime) -> Any:
        async def slow() -> str:
            await asyncio.sleep(80)
            return valid_reply("jon_snow")

        client = RecordingClient(**dict.fromkeys(ADVOCATES, slow))
        settings = Settings(deadline_seconds=200)
        result = await run_trial(
            case, "single_model", SAME, {MODELS[0]: "m"}, client, settings, limits=ONE
        )
        return result, client.called(), loop.now

    result, called, ended = simulate(work)
    assert called == ADVOCATES[:2], "a third call could still have run at 200 seconds"
    assert (result.status, result.error_category) == ("failed", "deadline_passed")
    assert [role.status for role in result.roles[:4]] == ["succeeded"] * 2 + ["pending"] * 2
    assert ended < 200


def test_seven_calls_in_turn_fit_even_if_each_is_refused_once(case, simulate) -> None:
    """At the average speed of the slowest live trial so far, about 25 seconds for each call."""

    async def work(loop: VirtualTime) -> Any:
        class Slow(RecordingClient):
            async def complete(self, request):
                if self.called().count(request.role_id) == 0:
                    self.requests.append(request)
                    raise ModelError(category="rate_limited")
                await asyncio.sleep(25)
                return await super().complete(request)

        return await run_trial(
            case, "single_model", SAME, {MODELS[0]: "m"}, Slow(), Settings(), limits=ONE
        )

    assert simulate(work).status == "completed"


# With stored records and a budget


def paid_v1(limit: int | None = 1) -> dict[str, Any]:
    one = paid_model("paid/one", max_concurrent_calls=limit)
    listed = Allowlist(version="one", synthetic=False, models=(one, *PAID.models))
    return {
        "mode": "single_model",
        "assignments": dict.fromkeys(ALL, "paid/one"),
        "allowlist": listed,
    }


class Paid(RecordingClient):
    async def complete(self, request):
        reply = await super().complete(request)
        return replace(reply, actual_cost_usd=D("0.001"))


@pytest.fixture
def execute(store, reviewer, start, case) -> Callable[..., Any]:
    def run_paid(client: RecordingClient, limit: int | None = 1) -> Any:
        set_budget(store.engine, D("3"), 5, "Test")
        trial = start(reviewer, **paid_v1(limit), settings=QUICK)
        asyncio.run(run_stored_trial(store, trial, case, client))
        return store.get_trial(trial, reviewer)

    return run_paid


@pytest.mark.parametrize(("limit", "peak"), [(1, 1), (None, 4)])
def test_a_stored_trial_follows_the_limit_saved_with_it(execute, limit, peak) -> None:
    async def slowly() -> str:
        await asyncio.sleep(0.2)
        return valid_reply("jon_snow")

    client = Paid(**dict.fromkeys(ADVOCATES, slowly))
    record = execute(client, limit)
    assert (record.status, client.peak) == ("completed", peak)


def test_refusals_keep_their_reservation_and_nothing_else_changes(execute, store) -> None:
    async def busy() -> str:
        raise ModelError(category="rate_limited", retry_after=0)

    record = execute(Paid(jon_snow=[busy, None]))
    attempts = [attempt for role in record.roles for attempt in role.attempts]
    assert (record.status, len(attempts)) == ("completed", 8)
    refused = attempts[0]
    assert (refused.error_category, refused.latest_cost_usd) == ("rate_limited", None)
    assert record.latest_known_cost_usd == D("0.007")
    assert not record.latest_cost_is_complete
    assert committed(store) == D("0.007") + refused.reserved_cost_usd


def test_no_waiting_call_is_sent_after_the_budget_stopped_the_trial(execute, store) -> None:
    class Stopping(Paid):
        async def complete(self, request):
            reply = await super().complete(request)
            if len(self.requests) == 1:
                await asyncio.to_thread(set_budget, store.engine, D(0), 0, "Emergency stop")
            return reply

    client = Stopping()
    record = execute(client)
    assert client.called() == ["jon_snow"]
    assert (record.status, record.error_category) == ("failed", "budget_refused")
    assert [role.status for role in record.roles[:4]] == ["succeeded", *["pending"] * 3]


def test_a_stop_is_final_even_if_a_later_call_would_be_allowed(case) -> None:
    """The first refusal ends the trial. Those still waiting don't even ask."""

    class Refusing(MemoryJournal):
        asked = 0

        async def begin(self, request):
            self.asked += 1
            if self.asked == 2:
                raise TrialStopped("budget_refused")
            return await super().begin(request)

    journal, client = Refusing("single_model", SAME), RecordingClient()
    asyncio.run(pipeline.conduct_trial(case, SAME, client, QUICK, journal, ONE))
    assert (client.called(), journal.asked) == (["jon_snow"], 2)
    assert journal.trial.error_category == "budget_refused"


def test_cancelling_sends_nothing_to_those_who_wait(store, reviewer, start, case) -> None:
    set_budget(store.engine, D("3"), 5, "Test")
    trial = start(reviewer, **paid_v1(), settings=QUICK)
    client = RecordingClient(jon_snow=hang)

    async def interrupt() -> None:
        task = asyncio.create_task(run_stored_trial(store, trial, case, client))
        while not client.requests:
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await asyncio.sleep(0.05)

    asyncio.run(interrupt())
    assert client.called() == ["jon_snow"]
    record = store.get_trial(trial, reviewer)
    assert [len(role.attempts) for role in record.roles] == [1, 0, 0, 0, 0, 0, 0]
