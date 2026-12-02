import argparse
import json
from unittest.mock import Mock

import pytest

from owa_piggy import cli
from owa_piggy import storage_state as ss


def cookie(domain, **extra):
    return {
        "name": "fake",
        "value": "fake-value",
        "domain": domain,
        "path": "/",
        "expires": 12345,
        "httpOnly": True,
        "secure": True,
        **extra,
    }


def test_filter_and_mapping():
    cookies = [
        cookie("contoso.sharepoint.com", session=True),
        cookie(".SHAREPOINT.COM", sameSite="None"),
        cookie(".login.microsoftonline.com", sameSite="Strict"),
        cookie("login.microsoftonline.com", sameSite="Lax"),
        cookie("fabrikam.sharepoint.com"),
        cookie("sharepoint.com"),
        cookie("login.microsoftonline.com.evil.example"),
    ]
    result = ss.playwright_cookies(cookies, {"Contoso.SharePoint.Com"})
    assert [c["domain"] for c in result] == [c["domain"] for c in cookies[:4]]
    assert [c["sameSite"] for c in result] == ["Lax", "None", "Strict", "Lax"]
    assert result[0]["expires"] == -1
    assert result[1]["expires"] == 12345
    assert set(result[0]) == {
        "name",
        "value",
        "domain",
        "path",
        "expires",
        "httpOnly",
        "secure",
        "sameSite",
    }


def test_login_exception_does_not_include_parent_domains():
    cookies = [cookie(".microsoftonline.com"), cookie(".com"), cookie(".LOGIN.MICROSOFTONLINE.COM")]
    assert [c["domain"] for c in ss.playwright_cookies(cookies, {"app.example.org"})] == [
        ".LOGIN.MICROSOFTONLINE.COM"
    ]


@pytest.mark.parametrize(
    "url",
    [
        "http://contoso.example",
        "/relative",
        "https://",
        "https://user:pass@contoso.example",
        "https://contoso.example:99999",
        "https://bad host/",
    ],
)
def test_bad_url(url):
    with pytest.raises(argparse.ArgumentTypeError):
        ss.https_url(url)


def test_good_url():
    assert ss.https_url("https://contoso.example/a?q=1") == "https://contoso.example/a?q=1"


def test_cli_parsing_and_dispatch(monkeypatch, capsys):
    with pytest.raises(SystemExit) as exc:
        cli._dispatch(["storage-state", "--help"])
    assert exc.value.code == 0
    assert "--url" in capsys.readouterr().out
    for args in (["storage-state"], ["storage-state", "--url", "http://example.com"]):
        with pytest.raises(SystemExit):
            cli._dispatch(args)
    monkeypatch.setattr(cli, "offer_companions", lambda **kwargs: None)
    monkeypatch.setattr(cli, "_resolve_and_activate", lambda args: ("work", 0))
    monkeypatch.setattr(ss, "storage_state", lambda alias, urls: {"cookies": [], "origins": []})
    argv = ["storage-state", "--profile", "work", "--url", "https://example.com"]
    assert cli._dispatch(argv) == 0
    assert json.loads(capsys.readouterr().out) == {"cookies": [], "origins": []}


def test_disabled_profile_never_launches(monkeypatch):
    monkeypatch.setattr(ss.config, "profile_is_disabled", lambda alias: True)
    launch = Mock()
    monkeypatch.setattr(ss.capture, "launch_edge", launch)
    with pytest.raises(RuntimeError, match="disabled"):
        ss.storage_state("work", ["https://example.com"])
    launch.assert_not_called()


def test_capture_teardown_and_export(monkeypatch, tmp_path):
    monkeypatch.setattr(ss.config, "profile_is_disabled", lambda alias: False)
    monkeypatch.setattr(ss.config, "load_config", lambda path: ({}, True))
    monkeypatch.setattr(ss.config, "profile_edge_dir", lambda alias: tmp_path)
    monkeypatch.setattr(ss.capture, "find_free_port", lambda: 1234)
    proc = object()
    monkeypatch.setattr(ss.capture, "launch_edge", lambda *args, **kwargs: proc)
    session = Mock()

    def call(method, *args, **kwargs):
        if method == "Runtime.evaluate":
            page = {"url": "https://contoso.example/", "ready": "complete"}
            return {"result": {"value": json.dumps(page)}}
        if method == "Network.getAllCookies":
            return {"cookies": [cookie("contoso.example"), cookie("other.example")]}
        return {}

    session.call.side_effect = call
    monkeypatch.setattr(ss.capture, "_open_session", lambda port: session)
    pin = Mock()
    terminate = Mock()
    monkeypatch.setattr(ss.capture, "_pin_before_exit", pin)
    monkeypatch.setattr(ss.capture, "_terminate", terminate)
    clock = iter([0, 0, 0, 0, 3, 3, 3])
    monkeypatch.setattr(ss.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(ss.time, "sleep", lambda _: None)
    result = ss.storage_state("work", ["https://contoso.example/"])
    assert len(result["cookies"]) == 1
    pin.assert_called_once()
    session.close.assert_called_once()
    terminate.assert_called_once_with(proc)


def test_slow_renderer_reply_keeps_polling(monkeypatch, tmp_path):
    monkeypatch.setattr(ss.config, "profile_is_disabled", lambda alias: False)
    monkeypatch.setattr(ss.config, "load_config", lambda path: ({}, True))
    monkeypatch.setattr(ss.config, "profile_edge_dir", lambda alias: tmp_path)
    monkeypatch.setattr(ss.capture, "find_free_port", lambda: 1234)
    monkeypatch.setattr(ss.capture, "launch_edge", lambda *args, **kwargs: object())
    replies = iter([TimeoutError("no reply to Runtime.evaluate within 5s"), None, None])
    session = Mock()

    def call(method, *args, **kwargs):
        if method == "Runtime.evaluate":
            reply = next(replies)
            if reply is not None:
                raise reply
            page = {"url": "https://contoso.example/", "ready": "complete"}
            return {"result": {"value": json.dumps(page)}}
        if method == "Network.getAllCookies":
            return {"cookies": [cookie("contoso.example")]}
        return {}

    session.call.side_effect = call
    monkeypatch.setattr(ss.capture, "_open_session", lambda port: session)
    monkeypatch.setattr(ss.capture, "_pin_before_exit", Mock())
    monkeypatch.setattr(ss.capture, "_terminate", Mock())
    clock = iter(range(1000))
    monkeypatch.setattr(ss.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(ss.time, "sleep", lambda _: None)
    result = ss.storage_state("work", ["https://contoso.example/"])
    assert len(result["cookies"]) == 1


@pytest.mark.parametrize(("env", "expected"), [(None, "profile-agent"), ("env-agent", "env-agent")])
def test_user_agent_precedence(monkeypatch, tmp_path, env, expected):
    monkeypatch.setattr(ss.config, "profile_is_disabled", lambda alias: False)
    monkeypatch.setattr(ss.config, "profile_edge_dir", lambda alias: tmp_path)
    monkeypatch.setattr(
        ss.config, "load_config", lambda path: ({"OWA_USER_AGENT": "profile-agent"}, True)
    )
    if env is None:
        monkeypatch.delenv("OWA_USER_AGENT", raising=False)
    else:
        monkeypatch.setenv("OWA_USER_AGENT", env)
    launch = Mock(side_effect=RuntimeError("stop"))
    monkeypatch.setattr(ss.capture, "launch_edge", launch)
    with pytest.raises(RuntimeError, match="stop"):
        ss.storage_state("work", ["https://example.com"])
    assert launch.call_args.kwargs["user_agent"] == expected


@pytest.mark.parametrize(
    "url",
    [
        "https://login.microsoftonline.com/common/login",
        "https://login.microsoft.com/",
        "https://login.live.com/",
        "https://contoso.example/oauth2/v2.0/authorize",
    ],
)
def test_login_page_is_not_success(monkeypatch, tmp_path, capsys, url):
    monkeypatch.setattr(cli, "offer_companions", lambda **kwargs: None)
    monkeypatch.setattr(cli, "_resolve_and_activate", lambda args: ("work", 0))
    monkeypatch.setattr(ss.config, "profile_is_disabled", lambda alias: False)
    monkeypatch.setattr(ss.config, "profile_edge_dir", lambda alias: tmp_path)
    monkeypatch.setattr(ss.config, "load_config", lambda path: ({}, True))
    monkeypatch.setattr(ss.capture, "find_free_port", lambda: 1234)
    proc = object()
    monkeypatch.setattr(ss.capture, "launch_edge", lambda *args, **kwargs: proc)
    session = Mock()
    session.call.side_effect = lambda method, *args, **kwargs: (
        {"result": {"value": json.dumps({"url": url, "ready": "complete"})}}
        if method == "Runtime.evaluate"
        else {}
    )
    monkeypatch.setattr(ss.capture, "_open_session", lambda port: session)
    pin, terminate = Mock(), Mock()
    monkeypatch.setattr(ss.capture, "_pin_before_exit", pin)
    monkeypatch.setattr(ss.capture, "_terminate", terminate)
    clock = iter([0, 0, 0, 0, 61])
    monkeypatch.setattr(ss.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(ss.time, "sleep", lambda _: None)
    assert cli._dispatch(["storage-state", "--profile", "work", "--url", url]) == cli.EXIT_AUTH
    output = capsys.readouterr()
    assert output.out == ""
    assert "reseed --profile work --visual" in output.err
    pin.assert_called_once()
    session.close.assert_called_once()
    terminate.assert_called_once_with(proc)


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (RuntimeError("Microsoft Edge not found"), cli.EXIT_USER_ERROR),
        (RuntimeError("another process is using the Edge profile at fake"), cli.EXIT_TRANSIENT),
        (ss.SignInRequired("reseed --profile work --visual"), cli.EXIT_AUTH),
    ],
)
def test_dispatch_failure_codes(monkeypatch, capsys, error, code):
    monkeypatch.setattr(cli, "offer_companions", lambda **kwargs: None)
    monkeypatch.setattr(cli, "_resolve_and_activate", lambda args: ("work", 0))
    monkeypatch.setattr(ss, "storage_state", Mock(side_effect=error))
    assert cli._dispatch(["storage-state", "--url", "https://example.com"]) == code
    assert capsys.readouterr().out == ""
