"""FR-10, NFR-02, NFR-03; AC-11, AC-27: single live calls with invented material.

The provider is an in-memory stand-in, so nothing is ever sent or bought.
"""

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx2
import pytest
from sqlalchemy import Engine

from app.budget import set_budget
from app.live import LiveInference
from app.openrouter import OpenRouterClient
from tests.models import paid_list
from tests.openrouter_replies import KEY, Provider, answer, completion, failure
from tests.test_pipeline import valid_reply
from tools import probe_model
from tools.invented_case import INVENTED_ARGUMENTS, INVENTED_CASE
from tools.probe_model import CEILING, Ledger, ProbeRefused, probe

D = Decimal
PAID = paid_list()
JUDGE, ADVOCATE = "paid/judge_a", "paid/grey_worm"


@pytest.fixture
def ledger(tmp_path: Path) -> Ledger:
    return Ledger(tmp_path / "probes.jsonl")


def live(provider: Provider) -> LiveInference:
    transport = httpx2.MockTransport(provider)
    return LiveInference(PAID, OpenRouterClient(KEY, PAID.models, transport))


def reply(role: str, model: str, **changes: Any) -> httpx2.Response:
    return answer(body=completion(valid_reply(role), model=model, **changes))


def test_a_valid_answer_passes_and_counts_at_its_reported_cost(ledger: Ledger) -> None:
    provider = Provider(reply("judge_a", JUDGE))
    result = probe(live(provider), ledger, D(0), "judge_a", JUDGE)
    assert result["passed"] and result["identity"] == "verified"
    assert result["reasoning_tokens"] == 120
    assert ledger.committed == D("0.00096")
    assert len(provider.requests) == 1


def test_the_provider_request_id_is_shown_but_never_enters_the_public_ledger(
    ledger: Ledger,
) -> None:
    result = probe(live(Provider(reply("judge_a", JUDGE))), ledger, D(0), "judge_a", JUDGE)
    assert result["provider_request_id"]
    assert "provider_request_id" not in ledger.path.read_text()
    assert result["provider_request_id"] not in ledger.path.read_text()


def test_it_sends_only_invented_material(ledger: Ledger) -> None:
    provider = Provider(reply("judge_a", JUDGE))
    probe(live(provider), ledger, D(0), "judge_a", JUDGE)
    body = json.loads(provider.requests[0].content)
    assert INVENTED_CASE.charge_sheet.title in body["messages"][1]["content"]
    assert INVENTED_ARGUMENTS["grey_worm"].position in body["messages"][1]["content"]
    assert body["provider"]["data_collection"] == "deny"
    assert body["provider"]["allow_fallbacks"] is False


@pytest.mark.parametrize(
    ("response", "outcome"),
    [
        (answer(503, failure(503)), "provider_unavailable"),
        (httpx2.ReadTimeout("slow"), "outcome_unknown"),
        (answer(body=completion("{}", model=JUDGE, usage={"cost": None})), "invalid_output"),
    ],
)
def test_a_failed_call_is_not_repeated_and_an_unknown_cost_keeps_its_reservation(
    ledger: Ledger, response: Any, outcome: str
) -> None:
    provider = Provider(response)
    result = probe(live(provider), ledger, D(0), "judge_a", JUDGE)
    assert (result["passed"], result["outcome"]) == (False, outcome)
    assert ledger.committed == D(result["reserved_usd"]) > 0
    assert len(provider.requests) == 1


@pytest.mark.parametrize(
    ("changes", "outcome"),
    [
        ({"model": "other/model"}, "wrong_model"),
        ({"provider": "Someone else"}, "wrong_provider"),
        ({"choice": {"finish_reason": "length"}}, "truncated"),
    ],
)
def test_a_substitute_or_a_cut_off_answer_fails_but_its_cost_counts(
    ledger: Ledger, changes: dict[str, Any], outcome: str
) -> None:
    body = completion(valid_reply("judge_a"), **{"model": JUDGE} | changes)
    result = probe(live(Provider(answer(body=body))), ledger, D(0), "judge_a", JUDGE)
    assert (result["passed"], result["outcome"]) == (False, outcome)
    assert ledger.committed == D("0.00096")


def test_an_answer_that_hides_its_provider_does_not_pass(ledger: Ledger) -> None:
    provider = Provider(reply("judge_a", JUDGE, provider=None))
    result = probe(live(provider), ledger, D(0), "judge_a", JUDGE)
    assert (result["passed"], result["identity"]) == (False, "unverified")


def test_the_reservation_is_on_disk_before_anything_is_sent(ledger: Ledger) -> None:
    seen: list[Decimal] = []

    def respond(_: httpx2.Request) -> httpx2.Response:
        seen.append(Ledger(ledger.path).committed)
        return reply("grey_worm", ADVOCATE)

    result = probe(live(Provider(respond)), ledger, D(0), "grey_worm", ADVOCATE)
    assert seen == [D(result["reserved_usd"])]


def test_nothing_is_sent_if_the_total_could_pass_the_ceiling(ledger: Ledger) -> None:
    provider = Provider(reply("judge_a", JUDGE))
    probe(live(provider), ledger, D(0), "judge_a", JUDGE)
    # Trials in the database and earlier probes count together.
    with pytest.raises(ProbeRefused):
        probe(live(provider), ledger, CEILING - D("0.002"), "judge_a", JUDGE)
    assert len(provider.requests) == 1
    assert ledger.committed == D("0.00096")


@pytest.mark.parametrize(("role", "model"), [("judge_a", "paid/none"), ("nobody", JUDGE)])
def test_only_known_roles_and_approved_models_can_be_probed(
    ledger: Ledger, role: str, model: str
) -> None:
    provider = Provider(reply("judge_a", JUDGE))
    with pytest.raises(ProbeRefused):
        probe(live(provider), ledger, D(0), role, model)
    assert provider.requests == []


def test_a_damaged_ledger_stops_paid_calls(ledger: Ledger) -> None:
    ledger.path.write_text('{"id": "x"\n')
    provider = Provider(reply("judge_a", JUDGE))
    with pytest.raises(ProbeRefused):
        probe(live(provider), ledger, D(0), "judge_a", JUDGE)
    assert provider.requests == []


def test_the_command_does_nothing_while_live_inference_is_off(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("TRIBUNAL_LIVE_INFERENCE", raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
    assert probe_model.main(["judge_a", JUDGE]) == 2
    assert "off" in capsys.readouterr().err


def test_trials_in_the_database_count_and_the_key_is_never_shown(
    database: Engine,
    ledger: Ledger,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    set_budget(database, D("0.20"), 5, "Test")
    provider = Provider(reply("judge_a", JUDGE))
    monkeypatch.setattr(probe_model, "load_live", lambda _: live(provider))
    monkeypatch.setattr(probe_model, "LEDGER", ledger.path)
    address = database.url.render_as_string(hide_password=False)
    monkeypatch.setenv("TRIBUNAL_DATABASE_URL", address)
    assert probe_model.main(["judge_a", JUDGE]) == 0
    printed = capsys.readouterr()
    assert KEY not in printed.out + printed.err + ledger.path.read_text()
    monkeypatch.setattr(probe_model, "committed_by_trials", lambda _: CEILING)
    assert probe_model.main(["judge_a", JUDGE]) == 2
    assert len(provider.requests) == 1
