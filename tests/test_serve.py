"""`serve` (the tailnet hub) and remote mode (`OWA_REMOTE`), end to end.

A real hub on 127.0.0.1 with the child-process mint stubbed; the CLI talks
to it over HTTP. No AAD call, no real profile tree, fake tokens only.
"""

import json
import threading
import urllib.error
import urllib.request

import pytest

from owa_piggy import cli as cli_mod
from owa_piggy import config as config_mod
from owa_piggy import serve as serve_mod
from tests.conftest import write_doc

SECRET = "fake-hub-secret-for-tests-0123456789"
AT = "fake-access-token"


@pytest.fixture
def hub(tmp_config, monkeypatch, clean_env):
    """Hub serving `work` and `ptr` (folded into unserved `parent`); `home`
    exists but is not served. Returns (url, calls) where calls collects the
    stubbed mint's arguments."""
    root = tmp_config.parent.parent
    base = {"OWA_REFRESH_TOKEN": "fake-rt-for-tests", "OWA_TENANT_ID": "contoso-tid"}
    for alias in ("work", "home", "parent"):
        write_doc(root / alias / "config.json", base)
    write_doc(root / "ptr" / "config.json", {"OWA_FOLDED_INTO": "parent"})
    config_mod.save_profiles_conf(
        {"OWA_DEFAULT_PROFILE": "home", "OWA_PROFILES": ["work", "home", "parent", "ptr"]}
    )
    calls = []

    def fake_run_token(alias, audience, scope):
        calls.append((alias, audience, scope))
        if audience == "broken":
            return 3, "", "ERROR: AADSTS700084: sign in again\n"
        body = {"access_token": AT, "refresh_token": "fake-rt-rotated", "id_token": "x"}
        return 0, json.dumps({**body, "scope": scope or "graph", "expires_in": 3600}), ""

    monkeypatch.setattr(serve_mod, "run_token", fake_run_token)
    server = serve_mod.make_server("127.0.0.1", 0, SECRET, ["work", "ptr"])
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", calls
    server.shutdown()
    server.server_close()


def get(url, secret=SECRET):
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {secret}"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


def run_cli(monkeypatch, capsys, url, *argv, secret=SECRET):
    monkeypatch.setenv("OWA_REMOTE", url)
    monkeypatch.setenv("OWA_REMOTE_TOKEN", secret)
    monkeypatch.setattr("sys.argv", ["owa-piggy", *argv])
    rc = cli_mod.main()
    out = capsys.readouterr()
    return rc, out.out, out.err


# --- hub -------------------------------------------------------------------


def test_wrong_or_missing_secret_is_401_and_mints_nothing(hub):
    url, calls = hub
    assert get(f"{url}/v1/token?profile=work", secret="wrong")[0] == 401
    assert get(f"{url}/v1/profiles", secret="")[0] == 401
    assert calls == []


def test_token_strips_refresh_token(hub):
    url, calls = hub
    status, body = get(f"{url}/v1/token?profile=work&audience=outlook")
    assert status == 200 and body["access_token"] == AT
    assert "refresh_token" not in body and "id_token" not in body
    assert calls == [("work", "outlook", "")]


@pytest.mark.parametrize(
    "query, status",
    [
        ("profile=home", 403),  # exists, not served
        ("", 403),  # hub default (home) is not served
        ("profile=ptr", 403),  # served pointer, unserved parent
        ("profile=work&audience=pim", 403),
        ("profile=work&scope=https://graph.microsoft.com/RoleManagement.ReadWrite.Directory", 403),
        ("profile=../work", 400),
        ("profile=work&audience=--no-cache%20x", 400),
        ("profile=work&scope=a;b", 400),
    ],
)
def test_refused_requests_never_mint(hub, query, status):
    url, calls = hub
    got, body = get(f"{url}/v1/token?{query}")
    assert got == status and body["stderr"].startswith("ERROR: ")
    assert calls == []


def test_profiles_lists_only_served_and_hides_unserved_default(hub):
    status, body = get(f"{hub[0]}/v1/profiles")
    assert status == 200 and body["default"] is None
    assert [(p["alias"], p["edge_dir"]) for p in body["profiles"]] == [("ptr", ""), ("work", "")]


def test_child_gets_no_owa_env_and_flag_equals_value(monkeypatch):
    seen = {}

    def fake_run(argv, **kwargs):
        seen.update(argv=argv, env=kwargs["env"])
        return serve_mod.subprocess.CompletedProcess(argv, 0, "{}", "")

    monkeypatch.setenv("OWA_SERVE_TOKEN", SECRET)
    monkeypatch.setenv("OWA_REMOTE", "http://hub.example.com")
    monkeypatch.setenv("OWA_AUTO_RESEED", "1")
    monkeypatch.setattr(serve_mod.subprocess, "run", fake_run)
    assert serve_mod.run_token("work", "graph", "-x") == (0, "{}", "")
    assert seen["argv"][-3:] == ["--profile=work", "--audience=graph", "--scope=-x"]
    assert {k: v for k, v in seen["env"].items() if k.startswith("OWA_")} == {
        "OWA_AUTO_RESEED": "0"
    }


@pytest.mark.parametrize(
    "bind, secret, served",
    [
        ("127.0.0.1", "short", ["work"]),
        ("0.0.0.0", SECRET, ["work"]),
        ("127.0.0.1", SECRET, []),
        ("127.0.0.1", SECRET, ["../x"]),
    ],
)
def test_hub_refuses_to_start(bind, secret, served):
    with pytest.raises(ValueError):
        serve_mod.make_server(bind, 0, secret, served)


def test_serve_command_fails_without_secret(tmp_config, clean_env, monkeypatch, capsys):
    monkeypatch.delenv("OWA_SERVE_TOKEN", raising=False)
    monkeypatch.setattr("sys.argv", ["owa-piggy", "serve", "--profiles", "work"])
    assert cli_mod.main() == 1
    assert "OWA_SERVE_TOKEN" in capsys.readouterr().err


# --- remote mode -----------------------------------------------------------


def test_remote_token_json_matches_consumer_contract(hub, monkeypatch, capsys):
    url, calls = hub
    monkeypatch.setenv("OWA_PROFILE", "work")
    rc, out, _ = run_cli(monkeypatch, capsys, url, "token", "--audience", "outlook", "--json")
    payload = json.loads(out)
    assert rc == 0 and payload["access_token"] == AT and "refresh_token" not in payload
    assert calls == [("work", "outlook", "")]


def test_remote_raw_and_env_modes(hub, monkeypatch, capsys):
    url, _ = hub
    # The hub is reached directly even when a proxy is configured.
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.delenv("NO_PROXY", raising=False)
    assert run_cli(monkeypatch, capsys, url, "--profile", "work")[1] == AT + "\n"
    out = run_cli(monkeypatch, capsys, url, "token", "--profile", "work", "--env")[1]
    assert out == f"ACCESS_TOKEN={AT}\nEXPIRES_IN=3600\n"


def test_remote_replays_hub_exit_code_and_error_line(hub, monkeypatch, capsys):
    url, _ = hub
    rc, out, err = run_cli(
        monkeypatch, capsys, url, "token", "--profile", "work", "--audience", "broken", "--json"
    )
    assert (rc, out) == (3, "") and err.endswith("ERROR: AADSTS700084: sign in again\n")
    rc, out, err = run_cli(monkeypatch, capsys, url, "token", "--profile", "work", secret="wrong")
    assert (rc, out) == (1, "") and "ERROR: hub rejected" in err


def test_remote_unreachable_hub_is_transient(hub, monkeypatch, capsys):
    rc, out, err = run_cli(monkeypatch, capsys, "http://127.0.0.1:1", "token", "--json")
    assert (rc, out) == (2, "") and err.startswith("ERROR: owa-piggy hub unreachable")
    rc, _, err = run_cli(monkeypatch, capsys, "file:///etc/passwd", "token")
    assert rc == 1 and "http://" in err


def test_remote_profiles(hub, monkeypatch, capsys):
    url, _ = hub
    rc, out, _ = run_cli(monkeypatch, capsys, url, "profiles", "--json")
    assert rc == 0 and [p["alias"] for p in json.loads(out)["profiles"]] == ["ptr", "work"]
    assert run_cli(monkeypatch, capsys, url, "profiles", "list")[1] == "ptr\nwork\n"


@pytest.mark.parametrize(
    "argv",
    [["status"], ["reseed"], ["serve"], ["--doctor"], ["profiles", "delete", "work", "--yes"]],
)
def test_remote_refuses_commands_that_need_local_profiles(hub, monkeypatch, capsys, argv):
    rc, out, err = run_cli(monkeypatch, capsys, hub[0], *argv)
    assert (rc, out) == (1, "") and "remote mode" in err
