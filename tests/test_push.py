"""`mode` and `push`: opt-in copy of a profile's token to remote runners.

No subprocess, no network: rsync and the HTTP call are stubbed. Fake tokens only.
"""

import gzip
import json
import os
import subprocess

import pytest

from owa_piggy import cli as cli_mod
from owa_piggy import push as push_mod
from tests.conftest import read_settings, write_doc

RT = "fake-rt-for-tests"


@pytest.fixture
def profiles(tmp_config, monkeypatch, clean_env):
    """Three profiles under the sandbox root: plain (no mode), local (client), remote (vps,cf)."""
    root = tmp_config.parent.parent
    base = {"OWA_REFRESH_TOKEN": RT, "OWA_TENANT_ID": "contoso-tid", "OWA_EMAIL": "a@example.com"}
    paths = {
        "plain": write_doc(root / "plain" / "config.json", base),
        "local": write_doc(root / "local" / "config.json", {**base, "OWA_MODE": "client"}),
        "remote": write_doc(
            root / "remote" / "config.json",
            {**base, "OWA_MODE": "vps,cf", "OWA_RT_ISSUED_AT": "2026-12-07T10:00:00Z"},
        ),
    }
    for k in ("OWA_PUSH_VPS", "OWA_PUSH_CF_URL", "OWA_PUSH_CF_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    return paths


@pytest.fixture
def no_io(monkeypatch):
    """Fail the test if anything shells out or opens a connection."""

    def boom(*a, **k):
        raise AssertionError("push made a subprocess/HTTP call")

    monkeypatch.setattr(push_mod.subprocess, "run", boom)
    monkeypatch.setattr(push_mod.urllib.request, "urlopen", boom)


def test_absent_mode_is_client():
    assert (
        push_mod.parse_mode(None) == push_mod.parse_mode("") == push_mod.parse_mode("client") == ()
    )
    assert push_mod.canonical_mode("") == "client"
    assert push_mod.parse_mode("cf,vps") == ("vps", "cf")
    with pytest.raises(ValueError):
        push_mod.parse_mode("client,vps")


def test_mode_round_trip_keeps_other_settings(profiles, capsys):
    path = profiles["plain"]
    before = read_settings(path)
    assert cli_mod._dispatch(["mode", "--profile", "plain"]) == 0
    assert capsys.readouterr().out.strip() == "client"  # absent prints as client
    assert cli_mod._dispatch(["mode", "--profile", "plain", "vps,cf"]) == 0
    assert read_settings(path) == {**before, "OWA_MODE": "vps,cf"}
    capsys.readouterr()
    assert cli_mod._dispatch(["mode", "--profile", "plain"]) == 0
    assert capsys.readouterr().out.strip() == "vps,cf"


def test_push_all_skips_client_and_unset_profiles(profiles, capsys, no_io, monkeypatch):
    monkeypatch.setenv("OWA_PUSH_VPS", "owa-push:")
    monkeypatch.setenv("OWA_PUSH_CF_URL", "https://krok.example.com")
    monkeypatch.setenv("OWA_PUSH_CF_TOKEN", "fake-ingest-token")
    assert cli_mod._dispatch(["push", "--all", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "[remote] vps:" in out and "[remote] cf:" in out
    assert "[plain]" not in out and "[local]" not in out


@pytest.mark.parametrize("name", ["plain", "local"])
def test_push_named_client_profile_says_why_and_exits_zero(profiles, capsys, no_io, name):
    assert cli_mod._dispatch(["push", "--profile", name]) == 0
    assert "never pushed" in capsys.readouterr().out


def test_vps_push_runs_rsync_with_only_config_json(profiles, capsys, monkeypatch):
    monkeypatch.setenv("OWA_PUSH_VPS", "owa-push:")
    calls = []

    def fake_run(cmd, **kw):
        src = cmd[-2]  # staged <profile> dir; gone once push returns, so inspect now
        with open(os.path.join(src, "config.json")) as f:
            calls.append((cmd, sorted(os.listdir(src)), f.read()))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(push_mod.subprocess, "run", fake_run)
    assert cli_mod._dispatch(["push", "--profile", "remote"]) == 1  # cf target has no env
    out = capsys.readouterr().out
    assert "[remote] vps: sent config.json" in out
    assert "OWA_PUSH_CF_URL" in out
    ((cmd, files, body),) = calls
    assert cmd[0] == "rsync" and cmd[-1] == "owa-push:"
    assert cmd[-2].endswith("/remote")
    assert files == ["config.json"]
    assert json.loads(body)["settings"]["OWA_REFRESH_TOKEN"] == RT
    assert RT not in out


def test_vps_push_failure_and_missing_dest_exit_nonzero(profiles, capsys, monkeypatch):
    assert cli_mod._dispatch(["push", "--profile", "remote"]) == 1
    assert "OWA_PUSH_VPS is not set" in capsys.readouterr().out
    monkeypatch.setenv("OWA_PUSH_VPS", "owa-push:")
    monkeypatch.setattr(
        push_mod.subprocess,
        "run",
        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 23, "", "denied"),
    )
    assert cli_mod._dispatch(["push", "--profile", "remote"]) == 1
    assert "rsync exit 23: denied" in capsys.readouterr().out


def test_cf_payload_matches_krok_shape(profiles, capsys, monkeypatch):
    monkeypatch.setenv("OWA_PUSH_CF_URL", "https://krok.example.com/")
    monkeypatch.setenv("OWA_PUSH_CF_TOKEN", "fake-ingest-token")
    monkeypatch.setenv("OWA_PUSH_VPS", "owa-push:")
    sent = []

    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout=None):
        sent.append(req)
        return Resp()

    monkeypatch.setattr(push_mod.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(
        push_mod.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "", "")
    )
    assert cli_mod._dispatch(["push", "--profile", "remote"]) == 0
    (req,) = sent
    assert req.full_url == "https://krok.example.com/ingest/accounts"
    assert req.get_method() == "POST"
    assert req.get_header("Authorization") == "Bearer fake-ingest-token"
    assert req.get_header("Content-encoding") == "gzip"
    assert json.loads(gzip.decompress(req.data)) == {
        "alias": "remote",
        "provider": "msal",
        "client_id": "9199bf20-a13f-4107-85dc-02114787ef48",
        "refresh_token": RT,
        "email": "a@example.com",
        "tenant_id": "contoso-tid",
        "rt_issued_at": "2026-12-07T10:00:00Z",
    }
    out = capsys.readouterr()
    text = out.out + out.err
    assert RT not in text and "fake-ingest-token" not in text


def test_cf_payload_google_alias_and_skips():
    g = push_mod.cf_payload(
        "g",
        {
            "OWA_PROVIDER": "google",
            "OWA_REFRESH_TOKEN": RT,
            "OWA_CLIENT_ID": "cid",
            "OWA_CLIENT_SECRET": "sec",
            "OWA_PUSH_CF_ALIAS": "gmail",
        },
    )
    assert g == {
        "alias": "gmail",
        "provider": "google",
        "client_id": "cid",
        "refresh_token": RT,
        "client_secret": "sec",
    }
    assert push_mod.cf_payload("h", {"OWA_PROVIDER": "halo", "OWA_REFRESH_TOKEN": RT}) is None
    assert push_mod.cf_payload("e", {}) is None


def test_dry_run_makes_no_calls_and_prints_no_tokens(profiles, capsys, no_io, monkeypatch):
    monkeypatch.setenv("OWA_PUSH_VPS", "owa-push:")
    monkeypatch.setenv("OWA_PUSH_CF_URL", "https://krok.example.com")
    monkeypatch.setenv("OWA_PUSH_CF_TOKEN", "fake-ingest-token")
    assert cli_mod._dispatch(["push", "--profile", "remote", "--dry-run"]) == 0
    out = capsys.readouterr()
    text = out.out + out.err
    assert "would send config.json" in text and "would POST account 'remote'" in text
    assert RT not in text and "fake-ingest-token" not in text


def test_push_all_and_profile_conflict(profiles, capsys):
    assert cli_mod._dispatch(["push", "--all", "--profile", "remote"]) == 1


def test_setup_mode_is_set_only_after_success(profiles, monkeypatch):
    path = profiles["plain"]
    monkeypatch.setattr(cli_mod, "create_profile", lambda alias, **kw: 1)
    cli_mod._dispatch(["setup", "--profile", "plain", "--mode", "cf"])
    assert "OWA_MODE" not in read_settings(path)
    monkeypatch.setattr(cli_mod, "create_profile", lambda alias, **kw: 0)
    monkeypatch.setattr(cli_mod, "offer_companions", lambda **kw: None)
    cli_mod._dispatch(["setup", "--profile", "plain", "--mode", "cf"])
    assert read_settings(path)["OWA_MODE"] == "cf"
