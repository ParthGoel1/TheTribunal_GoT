"""NFR-02; AC-17: rules that matter once the app is behind a public hosting proxy."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.access import ReviewerAccess
from app.case_assets import ASSET_IDS, CaseAssetsInvalid, CaseAssetsMissing, load_case
from app.main import create_app
from tests.clients import browser, url
from tests.synthetic_case import write_case

HEADER = "CF-Connecting-IP"


@pytest.fixture
def site(tmp_path: Path) -> Path:
    site = tmp_path / "site"
    (site / "assets").mkdir(parents=True)
    (site / "index.html").write_text("<title>Tribunal</title>")
    (site / "assets" / "app-1a2b.js").write_text("console.log('app')")
    return site


@pytest.fixture
def hosted(store, site: Path) -> TestClient:
    return browser(
        create_app(database_url=url(store.engine), static_dir=site, client_address_header=HEADER)
    )


def attempt(client: TestClient, code: str = "wrong", **headers: str) -> int:
    names = {name.replace("_", "-"): value for name, value in headers.items()}
    return client.post("/api/session", json={"code": code}, headers=names).status_code


# Whose failed attempts count together


def test_failures_of_one_visitor_do_not_block_another(hosted, store, reviewer) -> None:
    code = ReviewerAccess(store).issue_code(reviewer)
    stranger, guest = "203.0.113.5", "198.51.100.7"
    assert [attempt(hosted, CF_Connecting_IP=stranger) for _ in range(11)] == [401] * 10 + [429]
    assert attempt(hosted, code, CF_Connecting_IP=stranger) == 429
    assert attempt(hosted, code, CF_Connecting_IP=guest) == 200


def test_headers_that_visitors_can_invent_change_nothing(hosted) -> None:
    results = [
        attempt(
            hosted,
            CF_Connecting_IP="203.0.113.5",
            X_Forwarded_For=f"192.0.2.{n}",
            True_Client_IP=f"192.0.2.{n}",
        )
        for n in range(11)
    ]
    assert results == [401] * 10 + [429]


def test_the_header_is_ignored_unless_it_was_configured(store) -> None:
    client = browser(create_app(database_url=url(store.engine)))
    results = [attempt(client, CF_Connecting_IP=f"192.0.2.{n}") for n in range(11)]
    assert results == [401] * 10 + [429]


def test_one_ipv6_network_counts_as_one_visitor(hosted) -> None:
    results = [attempt(hosted, CF_Connecting_IP=f"2001:db8:1:2::{n:x}") for n in range(1, 12)]
    assert results == [401] * 10 + [429]
    assert attempt(hosted, CF_Connecting_IP="2001:db8:1:3::1") == 401


def test_an_ipv4_address_in_ipv6_form_is_still_its_own_visitor(hosted) -> None:
    results = [attempt(hosted, CF_Connecting_IP=f"::ffff:192.0.2.{n}") for n in range(1, 12)]
    assert results == [401] * 11


@pytest.mark.parametrize("headers", [{}, {"CF_Connecting_IP": "not an address"}])
def test_without_a_usable_address_the_limit_still_applies(hosted, headers) -> None:
    assert [attempt(hosted, **headers) for _ in range(11)] == [401] * 10 + [429]


def test_stray_spaces_in_the_setting_do_not_switch_it_off(store) -> None:
    client = browser(
        create_app(database_url=url(store.engine), client_address_header=f" {HEADER} ")
    )
    results = [attempt(client, CF_Connecting_IP=f"192.0.2.{n}") for n in range(11)]
    assert results == [401] * 11


def test_a_header_that_never_arrives_is_reported_once_without_addresses(hosted, caplog) -> None:
    for _ in range(3):
        attempt(hosted, X_Forwarded_For="192.0.2.77")
    warnings = [record.getMessage() for record in caplog.records if HEADER in record.getMessage()]
    assert len(warnings) == 1 and "together" in warnings[0]
    assert "x-forwarded-for" in warnings[0] and "true-client-ip" not in warnings[0]
    assert "192.0.2" not in caplog.text


def test_a_header_without_an_address_is_reported_too(hosted, caplog) -> None:
    attempt(hosted, CF_Connecting_IP="PRIVATE")
    assert any("together" in line for line in caplog.messages)
    assert "PRIVATE" not in caplog.text


@pytest.mark.parametrize(("header", "expected"), [(HEADER, "each visitor"), (None, "together")])
def test_the_start_says_how_sign_ins_are_counted(store, header, expected, caplog) -> None:
    caplog.set_level("INFO")
    with browser(create_app(database_url=url(store.engine), client_address_header=header)):
        pass
    assert any("sign-ins" in line and expected in line for line in caplog.messages)


# What every answer tells the browser


@pytest.mark.parametrize("path", ["/", "/trials", "/assets/app-1a2b.js", "/api/health", "/api/no"])
def test_every_answer_has_protective_headers(hosted, path: str) -> None:
    headers = hosted.get(path).headers
    policy = headers["content-security-policy"]
    assert "default-src 'self'" in policy and "frame-ancestors 'none'" in policy
    assert "unsafe" not in policy
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] == "same-origin"
    assert headers["strict-transport-security"] == "max-age=31536000"


def test_pages_are_checked_again_but_built_files_are_kept(hosted) -> None:
    # An old page would ask for files that a new deployment no longer has.
    assert hosted.get("/").headers["cache-control"] == "no-cache"
    assert hosted.get("/trials/1").headers["cache-control"] == "no-cache"
    assert "immutable" in hosted.get("/assets/app-1a2b.js").headers["cache-control"]
    assert "immutable" not in hosted.get("/assets/gone.js").headers.get("cache-control", "")


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_no_automatic_api_pages(store, path: str) -> None:
    assert browser(create_app()).get(path).status_code == 404


# The case as one private file


def bundle(directory: Path, target: Path) -> Path:
    target.mkdir()
    texts = {name: (directory / f"{name}.json").read_text("utf-8") for name in ASSET_IDS}
    file = target / "case-bundle.json"
    file.write_text(json.dumps(texts) + "\n")  # A web form may add a line break.
    return file


def test_one_bundle_gives_exactly_the_same_case(tmp_path: Path) -> None:
    manifest = write_case(tmp_path / "case")
    bundle(tmp_path / "case", tmp_path / "secrets")
    assert load_case(tmp_path / "secrets", manifest) == load_case(tmp_path / "case", manifest)


def test_a_changed_bundle_is_refused(tmp_path: Path) -> None:
    manifest = write_case(tmp_path / "case")
    file = bundle(tmp_path / "case", tmp_path / "secrets")
    file.write_text(file.read_text().replace("Synthetic guide", "Another guide"))
    with pytest.raises(CaseAssetsInvalid, match="guide"):
        load_case(tmp_path / "secrets", manifest)


@pytest.mark.parametrize("content", ["", "not json", "[]", '{"guide": 1}', '{"extra": "x"}'])
def test_a_broken_bundle_is_refused_without_quoting_it(tmp_path: Path, content: str) -> None:
    manifest = write_case(tmp_path / "case")
    file = bundle(tmp_path / "case", tmp_path / "secrets")
    file.write_text(content)
    with pytest.raises(CaseAssetsInvalid) as error:
        load_case(tmp_path / "secrets", manifest)
    assert not content or content not in str(error.value)


def test_a_bundle_without_an_asset_names_it(tmp_path: Path) -> None:
    manifest = write_case(tmp_path / "case")
    file = bundle(tmp_path / "case", tmp_path / "secrets")
    texts = json.loads(file.read_text())
    del texts["judge_b"]
    file.write_text(json.dumps(texts))
    with pytest.raises(CaseAssetsMissing, match="judge_b"):
        load_case(tmp_path / "secrets", manifest)
