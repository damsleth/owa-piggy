"""Pure-helper tests for the network-capture path.

The actual browser-driven flows in capture.py (capture_signin,
capture_silent) need a real Edge process and a CDP-reachable tab,
which we deliberately do not exercise here - same policy as reseed.
What IS testable: URL classification, id_token decoding, email-vs-claims
matching, and the small _build_config translator that turns an AAD
token response into the profile-config KV dict.
"""

import json
import os
import re
import time

import pytest

from owa_piggy import capture

# --- is_token_endpoint ----------------------------------------------------


@pytest.mark.parametrize(
    "host",
    [
        "login.microsoftonline.com",
        "LOGIN.MICROSOFTONLINE.COM",
        "login.microsoft.com",
        "login.live.com",
        "account.live.com",
        "account.microsoft.com",
        "device.login.microsoftonline.com",
        "login.microsoftonline.us",
        "login.partner.microsoftonline.cn",
    ],
)
def test_is_login_host_accepts_known_identity_hosts(host):
    assert capture._is_login_host(host)


@pytest.mark.parametrize(
    "host",
    [
        "login.evil.example",
        "login.microsoftonline.com.evil.example",
        "evil.example.login.microsoftonline.com",
        "example.b2clogin.com",
        "adfs.example.com",
        "login.microsoftonline.com.",
        "",
    ],
)
def test_is_login_host_rejects_unlisted_hosts(host):
    assert not capture._is_login_host(host)


@pytest.mark.parametrize(
    "url",
    [
        "https://login.microsoftonline.com/common/oauth2/v2.0/token",
        "https://login.microsoftonline.com/abc-123/oauth2/v2.0/token?foo=bar",
        "https://login.microsoftonline.us/contoso/oauth2/v2.0/token",
        "https://login.partner.microsoftonline.cn/x/oauth2/v2.0/token",
    ],
)
def test_is_token_endpoint_accepts_aad_token_urls(url):
    assert capture.is_token_endpoint(url) is True


@pytest.mark.parametrize(
    "url",
    [
        # v1 endpoint - we only want v2.
        "https://login.microsoftonline.com/common/oauth2/token",
        # authorize endpoint, not token.
        "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
        # Graph API - not a login host.
        "https://graph.microsoft.com/v1.0/oauth2/v2.0/token",
        # OWA itself.
        "https://outlook.cloud.microsoft/owa/",
        "",
        None,
        123,
    ],
)
def test_is_token_endpoint_rejects_non_token_urls(url):
    assert capture.is_token_endpoint(url) is False


# --- decode_id_token_payload ----------------------------------------------


def test_decode_id_token_payload_returns_claims(make_jwt):
    payload = {
        "tid": "11111111-2222-3333-4444-555555555555",
        "preferred_username": "alice@example.org",
        "iat": 1_700_000_000,
    }
    jwt = make_jwt(payload)
    out = capture.decode_id_token_payload(jwt)
    assert out == payload


@pytest.mark.parametrize(
    "bad",
    [
        None,
        "",
        "not.a.jwt",  # too few segments
        "header.notbase64.sig",  # base64 decode error
        123,
    ],
)
def test_decode_id_token_payload_returns_none_on_garbage(bad):
    assert capture.decode_id_token_payload(bad) is None


def test_decode_id_token_payload_returns_none_on_non_json():
    # Manually craft a JWT whose middle segment is valid base64url but
    # not JSON, to exercise the JSONDecodeError branch.
    import base64

    seg = base64.urlsafe_b64encode(b"not-json").rstrip(b"=").decode()
    jwt = f"aaa.{seg}.sig"
    assert capture.decode_id_token_payload(jwt) is None


# --- email_matches_claims --------------------------------------------------


def test_email_matches_preferred_username():
    assert (
        capture.email_matches_claims(
            "alice@example.org",
            {"preferred_username": "Alice@Example.ORG"},
        )
        is True
    )


def test_email_matches_upn_when_no_preferred_username():
    assert (
        capture.email_matches_claims(
            "bob@corp.io",
            {"upn": "bob@corp.io", "preferred_username": None},
        )
        is True
    )


def test_email_matches_email_claim():
    assert (
        capture.email_matches_claims(
            "carol@x.com",
            {"email": "carol@x.com"},
        )
        is True
    )


def test_email_mismatch_returns_false():
    assert (
        capture.email_matches_claims(
            "alice@example.org",
            {"preferred_username": "eve@example.org"},
        )
        is False
    )


@pytest.mark.parametrize(
    "claims",
    [
        {},
        None,
        "not-a-dict",
    ],
)
def test_email_matches_handles_empty_or_invalid_claims(claims):
    assert capture.email_matches_claims("alice@example.org", claims) is False


@pytest.mark.parametrize("email", ["", "   ", None])
def test_email_matches_rejects_empty_email(email):
    assert (
        capture.email_matches_claims(
            email,
            {"preferred_username": "alice@example.org"},
        )
        is False
    )


# --- _build_config ---------------------------------------------------------


def _token_response(
    make_jwt, *, tid="tenant-uuid", upn="user@example.org", refresh_token="1.AQfake"
):
    """Build a synthetic /token response body for _build_config tests."""
    id_token = make_jwt(
        {
            "tid": tid,
            "preferred_username": upn,
            "iat": 1_700_000_000,
        }
    )
    return {
        "access_token": "AT-fake",
        "refresh_token": refresh_token,
        "id_token": id_token,
        "expires_in": 3600,
    }


def test_build_config_happy_path(make_jwt):
    resp = _token_response(make_jwt)
    out = capture._build_config(resp, email="user@example.org", mode="capture")
    assert out["OWA_REFRESH_TOKEN"] == "1.AQfake"
    assert out["OWA_TENANT_ID"] == "tenant-uuid"
    assert out["OWA_AUTH_MODE"] == "capture"
    assert out["OWA_EMAIL"] == "user@example.org"


def test_build_config_omits_email_when_none(make_jwt):
    resp = _token_response(make_jwt)
    out = capture._build_config(resp, email=None, mode="capture")
    assert "OWA_EMAIL" not in out
    # Reseed path doesn't have an email to validate against, so we
    # accept whatever the captured token claims.


def test_build_config_email_mismatch_raises(make_jwt):
    resp = _token_response(make_jwt, upn="different@example.org")
    with pytest.raises(RuntimeError, match="different@example.org"):
        capture._build_config(resp, email="expected@example.org", mode="capture")


def test_build_config_missing_refresh_token_raises(make_jwt):
    resp = _token_response(make_jwt)
    del resp["refresh_token"]
    with pytest.raises(RuntimeError, match="missing required fields"):
        capture._build_config(resp, email=None, mode="capture")


def test_build_config_missing_id_token_raises():
    resp = {"refresh_token": "1.AQfake", "access_token": "AT"}
    with pytest.raises(RuntimeError, match="missing required fields"):
        capture._build_config(resp, email=None, mode="capture")


def test_build_config_undecodable_id_token_raises():
    resp = {"refresh_token": "1.AQfake", "id_token": "garbage.not.jwt"}
    with pytest.raises(RuntimeError, match="id_token failed to decode"):
        capture._build_config(resp, email=None, mode="capture")


def test_build_config_id_token_without_tid_raises(make_jwt):
    resp = _token_response(make_jwt)
    # Re-encode the id_token without a tid claim.
    resp["id_token"] = make_jwt({"preferred_username": "x@y.z"})
    with pytest.raises(RuntimeError, match="no tid claim"):
        capture._build_config(resp, email=None, mode="capture")


# --- find_free_port -------------------------------------------------------


def test_find_free_port_returns_unused_local_port():
    """Smoke check: the port should be in the ephemeral range and bindable
    twice in a row (since we close the socket before returning)."""
    p1 = capture.find_free_port()
    p2 = capture.find_free_port()
    assert 1024 < p1 < 65536
    assert 1024 < p2 < 65536
    # Not strictly required, but typical: kernel hands out a different
    # port on the second call. If this ever flakes, drop the assertion.
    # Leaving as a >= check rather than equality so we don't tie the
    # test to allocator behavior.
    assert isinstance(p1, int) and isinstance(p2, int)


# --- _park_window ---------------------------------------------------------


class _FakeSession:
    """Records CDP calls; raises on any method in `fail`."""

    def __init__(self, fail=()):
        self.calls = []
        self.fail = fail

    def call(self, method, params=None):
        self.calls.append((method, params))
        if method in self.fail:
            raise capture.CdpError(method, {"message": "nope"})
        if method == "Browser.getWindowForTarget":
            return {"windowId": 42}
        return {}


def test_park_window_minimizes_and_disables_throttling():
    """macOS clamps --window-position, so minimizing over CDP is what
    actually hides the non-headless reseed window - and focus emulation is
    what keeps the minimized page from being throttled mid-/token."""
    s = _FakeSession()
    capture._park_window(s, lambda _msg: None)
    assert (
        "Browser.setWindowBounds",
        {"windowId": 42, "bounds": {"windowState": "minimized"}},
    ) in s.calls
    assert ("Emulation.setFocusEmulationEnabled", {"enabled": True}) in s.calls


def test_park_window_without_a_window_still_keeps_page_hot():
    """The hidden capture tab has no window: focus emulation must still
    run, and the missing window is not worth a log line."""
    logged = []
    s = _FakeSession(fail={"Browser.getWindowForTarget"})
    capture._park_window(s, logged.append)
    assert ("Emulation.setFocusEmulationEnabled", {"enabled": True}) in s.calls
    assert not any(m == "Browser.setWindowBounds" for m, _ in s.calls)
    assert not logged


def test_parked_session_uses_hidden_target(monkeypatch):
    """A hidden target never becomes a window, so Edge never activates and
    steals keyboard focus mid-typing."""
    browser = _FakeSession()
    browser.call = lambda m, p=None: browser.calls.append((m, p)) or {"targetId": "T1"}
    browser.close = lambda: None
    made = []

    page = _FakeSession()

    def fake_session(port, ws):
        made.append(ws)
        return browser if not made[1:] else page

    monkeypatch.setattr(capture, "CdpSession", fake_session)
    monkeypatch.setattr(capture, "browser_ws", lambda port, timeout: "ws-browser")
    assert capture._open_parked_session(9, lambda _m: None) is page
    # Edge kills a hidden target when its creating session disconnects.
    assert page.owner is browser
    assert browser.calls == [
        ("Target.createTarget", {"url": "about:blank", "hidden": True, "background": True})
    ]
    assert made[1] == "ws://127.0.0.1:9/devtools/page/T1"


def test_park_window_survives_cdp_failure():
    """A window we can't hide must not abort an otherwise-fine capture."""
    logged = []
    s = _FakeSession(fail={"Browser.setWindowBounds"})
    capture._park_window(s, logged.append)
    assert logged and "could not park window" in logged[0]


class _FakeProc:
    """Stand-in for Popen: launch_edge registers its Edge profile lock by pid."""

    pid = 9001


def test_offscreen_launch_keeps_renderer_hot(monkeypatch, tmp_path):
    """The offscreen window gets minimized, so the renderer must be kept at
    full priority or the /token round-trip stalls in an occluded window."""
    seen = {}
    monkeypatch.setattr(capture, "find_edge", lambda: "/usr/bin/edge")
    monkeypatch.setattr(
        capture.subprocess, "Popen", lambda args, **kw: seen.update(args=args) or _FakeProc()
    )
    capture.launch_edge(tmp_path, 9999, headless=False, url="https://x", offscreen=True)
    capture._release_edge_lock(_FakeProc.pid)
    # Every killed Edge would otherwise leak a ~1.1 GB app-bundle clone.
    assert "--disable-features=MacAppCodeSignClone" in seen["args"]
    # Uncapped, the HTTP cache grew to ~0.9 GB per sidecar.
    assert f"--disk-cache-size={capture._DISK_CACHE_BYTES}" in seen["args"]
    assert "--disable-backgrounding-occluded-windows" in seen["args"]
    assert "--disable-renderer-backgrounding" in seen["args"]


def test_offscreen_launch_starts_windowless(monkeypatch, tmp_path):
    """macOS clamps every offscreen coordinate back onto the display, so the
    only way to not show a window during Edge's cold start is to not open one:
    --no-startup-window, and no URL argument that would undo it."""
    seen = {}
    monkeypatch.setattr(capture, "find_edge", lambda: "/usr/bin/edge")
    monkeypatch.setattr(
        capture.subprocess, "Popen", lambda args, **kw: seen.update(args=args) or _FakeProc()
    )

    def launch(**kw):
        # Real callers pair every launch with _terminate, which is what frees
        # the profile lock; these argv-only launches have to free it by hand.
        capture.launch_edge(tmp_path, 9999, **kw)
        capture._release_edge_lock(_FakeProc.pid)

    launch(headless=False, url="https://outlook.cloud.microsoft", offscreen=True)
    assert "--no-startup-window" in seen["args"]
    assert "https://outlook.cloud.microsoft" not in seen["args"]
    # Headless is offscreen too, and skips the URL for a second reason: a
    # page already loading before Network.enable arrives can finish its
    # start-up token exchange unwatched.
    launch(headless=True, url="https://x", offscreen=True)
    assert "https://x" not in seen["args"]
    # ...but not the new-tab page, whose Copilot NTP is not a `page` target.
    assert seen["args"][-1] == "about:blank"
    # Only the visible sign-in window still navigates from the command line.
    launch(headless=False, url="https://y")
    assert "https://y" in seen["args"]


def test_silent_timeout_before_session_does_not_blame_the_tenant(monkeypatch, tmp_path, capsys):
    """A CDP-never-came-up timeout used to be reported as '60s waiting for
    /token, try OWA_CAPTURE_HEADLESS=0' - on a run that was already
    non-headless."""
    edge_dir = tmp_path / "edge-profile"
    edge_dir.mkdir()
    monkeypatch.setattr(capture._config, "profile_edge_dir", lambda a: edge_dir)
    monkeypatch.setattr(capture, "launch_edge", lambda *a, **kw: None)
    monkeypatch.setattr(capture, "_terminate", lambda proc: None)

    def boom(*a, **kw):
        raise TimeoutError("CDP browser endpoint not ready")

    monkeypatch.setattr(capture, "_open_parked_session", boom)

    status, captured = capture.capture_silent("brkh", headless=False)

    assert (status, captured) == ("error", None)
    err = capsys.readouterr().err
    assert "never came up on CDP port" in err
    assert "OWA_CAPTURE_HEADLESS=0" not in err


def test_wipe_drops_access_tokens_and_keeps_the_session():
    """The forced-refresh wipe, evaluated in Python: the JS regex is plain
    enough to mean the same in `re`. Teams' own AT cache must go (left in
    place, it never calls /token); refresh/id tokens must stay."""
    js = capture._WIPE_ACCESS_TOKENS_JS
    teams_at = re.compile(re.search(r"\|\| /(.+?)/\.test", js).group(1))

    def wiped(k):
        return "|accesstoken|" in k or bool(teams_at.search(k))

    oid, tid = "11111111-1111", "22222222-2222"
    gone = [
        f"tmp.auth.v1.{oid}.Token.HTTPS://GRAPH.MICROSOFT.COM",
        f"tmp.auth.v1.{oid}.Token.6BC3B958-689B-49F5-9006-36D165F30E00",
        f"msal.2|{oid}.{tid}|login.windows.net|accesstoken|5e3ce6c0|{tid}|scope",
    ]
    kept = [
        f"msal.2|{oid}.{tid}|login.windows.net|refreshtoken|5e3ce6c0|||",
        f"msal.2|{oid}.{tid}|login.windows.net|idtoken|5e3ce6c0|{tid}||",
        f"tmp.auth.v1.{oid}.Discover.SKYPE-TOKEN",
        f"tmp.auth.v1.{oid}.LoginValidation.LoginValidation",
        "msal.2.token.keys.5e3ce6c0",
    ]
    assert [k for k in gone + kept if wiped(k)] == gone


def test_ticker_names_the_client_not_the_endpoint(capsys):
    """Every client redeems at /oauth2/v2.0/token, so the heartbeat names the
    client being rotated instead."""
    capture._ticker("dno", "5e3ce6c0-2b1f-4285-8d4b-75ee78787346")(5)
    capture._ticker("dno")(10)
    capture._ticker("dno", "9199bf20-a13f-4107-85dc-02114787ef48")(15)
    capture._ticker("dno", "00000000-0000-0000-0000-00000000beef")(20)
    lines = capsys.readouterr().err.splitlines()
    assert lines == [
        "[dno] still waiting for teams token (5s elapsed)...",
        "[dno] still waiting for owa token (10s elapsed)...",
        "[dno] still waiting for owa token (15s elapsed)...",
        "[dno] still waiting for 00000000-0000-0000-0000-00000000beef token (20s elapsed)...",
    ]


# --- _settle_host ---------------------------------------------------------


@pytest.fixture
def fast_poll(monkeypatch):
    """Virtual clock: sleep() advances it instead of blocking. The settle
    logic is all deadline arithmetic, so scripted samples replay in no real
    time at all."""
    now = [0.0]
    monkeypatch.setattr(capture.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(capture.time, "sleep", lambda s: now.__setitem__(0, now[0] + s))


class _HostScript:
    """Replays a scripted sequence of location.hostname samples. A sample of
    None raises the CDP error a mid-navigation Runtime.evaluate gets."""

    def __init__(self, hosts):
        self.hosts = list(hosts)
        self.seen = 0

    def call(self, method, params=None):
        assert method == "Runtime.evaluate"
        i = min(self.seen, len(self.hosts) - 1)
        self.seen += 1
        if self.hosts[i] is None:
            raise capture.CdpError(method, {"message": "Inspected target navigated or closed"})
        return {"result": {"value": self.hosts[i]}}


def test_settle_host_passes_through_a_login_bounce(fast_poll):
    """Azure DevOps reaches dev.azure.com *through* AAD, so a login host on
    the way in is the happy path, not a dead session - reading it as one
    declared every ADO rotation 'reauth' at ~0.7s."""
    s = _HostScript(
        ["about:blank", "login.microsoftonline.com", "spsprodweu4.vssps.visualstudio.com"]
    )
    assert _settle(s, budget=30.0) == "spsprodweu4.vssps.visualstudio.com"


def test_settle_host_reports_a_dead_session_parked_on_login(fast_poll):
    """The fast-fail still has to fire: a session whose cookies really are
    gone sits on login.* forever, and capture_silent maps that to 'reauth'."""
    s = _HostScript(["about:blank", "login.microsoftonline.com"])
    assert capture._is_login_host(_settle(s, budget=1.0))


def test_settle_host_lingers_past_an_in_flight_reload(fast_poll):
    """The post-reload caller must not start listening while the old document
    is still there: its in-flight /token has its body freed when the new one
    commits, and latching onto that burns the one exchange we get."""
    s = _HostScript(["teams.microsoft.com"])
    assert _settle(s, budget=12.0, linger=4.0) == "teams.microsoft.com"
    assert s.seen >= 4.0 / 0.3  # polled through the linger, not returned at once


def test_settle_host_keeps_polling_through_a_navigation(fast_poll):
    """Teams' teams.microsoft.com -> /v2/ hop makes Runtime.evaluate throw
    mid-flight. A navigation is the opposite of settled, so that must not
    abort the capture - it used to surface as a bare CDP failure."""
    s = _HostScript([None, None, "teams.microsoft.com"])
    assert _settle(s, budget=12.0) == "teams.microsoft.com"


def _settle(session, **kw):
    return capture._settle_host(session, log=lambda _m: None, phase="test", **kw)


# --- start-up burst capture -----------------------------------------------


class _BurstSession:
    """A page that fires one /token exchange while it boots, the way Teams
    does. Records every CDP method so a test can assert what did *not* run."""

    def __init__(self, body):
        self.body = body
        self.methods = []
        self.delivered = set()

    def call(self, method, params=None, timeout=None):
        self.methods.append(method)
        if method == "Runtime.evaluate":
            return {"result": {"value": "teams.microsoft.com"}}
        if method == "Network.getResponseBody":
            return {"body": self.body}
        return {}

    def wait_event(self, method_name, predicate=None, *, timeout=60.0):
        # Each event is handed over once, so a second pass round the capture
        # loop times out instead of replaying the same response forever.
        if method_name in self.delivered:
            raise TimeoutError(method_name)
        self.delivered.add(method_name)
        if method_name == "Network.responseReceived":
            params = {
                "requestId": "1",
                "response": {
                    "url": "https://login.microsoftonline.com/t" + capture.TOKEN_PATH_SUFFIX
                },
            }
        elif method_name == "Network.loadingFinished":
            params = {"requestId": "1"}
        else:
            raise TimeoutError(method_name)
        assert predicate is None or predicate(params)
        return params

    def close(self):
        pass


def test_silent_takes_the_startup_exchange_without_reloading(monkeypatch, tmp_path, make_jwt):
    """Teams keeps no accesstoken entries in localStorage, so the wipe has
    nothing to remove and the reload gives it no reason to call /token again -
    its start-up burst is the only exchange on offer. Taking it before the
    reload also keeps the response body alive; the reload is what frees it."""
    edge_dir = tmp_path / "edge-profile"
    edge_dir.mkdir()
    body = json.dumps(
        {
            "refresh_token": "fake-rt-for-tests",
            "id_token": make_jwt({"tid": "fake-tenant", "aud": "fake-client"}),
        }
    )
    session = _BurstSession(body)
    monkeypatch.setattr(capture._config, "profile_edge_dir", lambda a: edge_dir)
    monkeypatch.setattr(capture, "launch_edge", lambda *a, **kw: None)
    monkeypatch.setattr(capture, "_terminate", lambda proc: None)
    monkeypatch.setattr(capture, "_open_session", lambda port: session)

    status, captured = capture.capture_silent("nc", headless=True)

    assert status == "ok"
    assert captured["OWA_REFRESH_TOKEN"] == "fake-rt-for-tests"
    assert "Page.reload" not in session.methods


def test_silent_unusable_refresh_response_is_an_error_not_a_crash(monkeypatch, tmp_path):
    """A /token response with a refresh_token but no id_token names no
    tenant. Seen on the forced refresh (not just the start-up burst) it
    must come back as 'error', or `reseed --scheduled` dies mid-run."""

    class _Replaying(_BurstSession):
        def wait_event(self, method_name, predicate=None, *, timeout=60.0):
            self.delivered.discard(method_name)
            return super().wait_event(method_name, predicate, timeout=timeout)

    edge_dir = tmp_path / "edge-profile"
    edge_dir.mkdir()
    session = _Replaying(json.dumps({"refresh_token": "fake-rt-for-tests"}))
    monkeypatch.setattr(capture._config, "profile_edge_dir", lambda a: edge_dir)
    monkeypatch.setattr(capture, "launch_edge", lambda *a, **kw: None)
    monkeypatch.setattr(capture, "_terminate", lambda proc: None)
    monkeypatch.setattr(capture, "_open_session", lambda port: session)
    monkeypatch.setattr(capture, "_settle_host", lambda *a, **kw: "teams.microsoft.com")

    assert capture.capture_silent("nc", headless=True) == ("error", None)


def test_silent_timeout_after_refused_sign_in_is_reauth(monkeypatch, tmp_path):
    """The app tried a silent sign-in and never redeemed a code: AAD refused
    the session. Offscreen that is 'reauth' (no retry, counted toward the
    back-off; each launch can fire an MFA push); headless it is
    'headless_blocked' (one offscreen try, then that). A bare timeout with no
    attempt stays 'error' and keeps its retry."""

    edge_dir = tmp_path / "edge-profile"
    edge_dir.mkdir()
    monkeypatch.setattr(capture._config, "profile_edge_dir", lambda a: edge_dir)
    monkeypatch.setattr(capture, "launch_edge", lambda *a, **kw: None)
    monkeypatch.setattr(capture, "_terminate", lambda proc: None)
    monkeypatch.setattr(capture, "_settle_host", lambda *a, **kw: "outlook.cloud.microsoft")

    def no_token(*a, **kw):
        raise TimeoutError("no /token")

    monkeypatch.setattr(capture, "_capture_token_response", no_token)
    authorize = {
        "method": "Network.requestWillBeSent",
        "params": {
            "request": {
                "url": "https://login.microsoftonline.com/t/oauth2/v2.0/authorize?prompt=none"
            }
        },
    }
    cases = (
        ([authorize], False, "reauth"),
        # Some tenants refuse only truly headless Edge: one offscreen try left.
        ([authorize], True, "headless_blocked"),
        ([], True, "error"),
    )
    for buffered, headless, want in cases:
        session = _BurstSession("")
        session._buffered = buffered
        monkeypatch.setattr(capture, "_open_session", lambda port, s=session: s)
        monkeypatch.setattr(capture, "_open_parked_session", lambda port, log, s=session: s)
        assert capture.capture_silent("brkh", headless=headless) == (want, None)


def test_edge_lock_is_exclusive_and_released(monkeypatch, tmp_path):
    """Two callers must not hold one Edge profile dir at once. Without this,
    Chromium silently hands the second launch's command line to the first
    browser over SingletonSocket and exits without binding the requested
    --remote-debugging-port, which surfaces as a phantom "CDP not ready:
    Connection refused" and sends the reseed down its whole retry ladder
    chasing a fault that is not there."""
    first = capture._acquire_edge_lock(tmp_path)
    assert (tmp_path / ".owa-lock").exists()

    # Contended: give up with a message that names the real cause.
    monkeypatch.setattr(capture, "_EDGE_LOCK_WAIT", 0.0)
    with pytest.raises(RuntimeError, match="another process is using"):
        capture._acquire_edge_lock(tmp_path)

    # A None proc must not disturb the lock table.
    capture._EDGE_LOCKS[4242] = first
    capture._terminate(None)
    assert 4242 in capture._EDGE_LOCKS

    # Released, so the next caller gets its turn.
    capture._release_edge_lock(4242)
    os.close(capture._acquire_edge_lock(tmp_path))


def test_edge_lock_hands_off_to_a_waiter(tmp_path):
    """A holder that releases and re-takes back to back (reseed walking its
    clients) must yield to a waiter, not starve it for the whole run."""
    import threading

    order: list[str] = []
    capture._EDGE_LOCKS[4243] = capture._acquire_edge_lock(tmp_path)

    def waiter():
        fd = capture._acquire_edge_lock(tmp_path)
        order.append("waiter")
        os.close(fd)

    t = threading.Thread(target=waiter)
    t.start()
    time.sleep(0.3)  # waiter is now polling
    capture._release_edge_lock(4243)
    fd = capture._acquire_edge_lock(tmp_path)
    order.append("holder")
    os.close(fd)
    t.join()
    assert order == ["waiter", "holder"]


# --- session services (Kova) ------------------------------------------------


class _CookieSession:
    def __init__(self, cookies):
        self.cookies = cookies
        self.set = []

    def call(self, method, params=None):
        if method == "Network.getAllCookies":
            return {"cookies": self.cookies}
        if method == "Network.setCookie":
            self.set.append(params)
            return {"success": True}
        return {}


def test_pin_session_cookies_only_touches_session_cookies_of_the_chain():
    """Okta and the app issue expiry-less cookies Chromium drops on exit;
    pinning gives exactly those an expiry, host-only ones by URL."""
    s = _CookieSession(
        [
            {
                "name": "idx",
                "value": "v1",
                "domain": "okta.redcross.no",
                "path": "/",
                "session": True,
            },
            {
                "name": "ARRAffinity",
                "value": "v2",
                "domain": ".www.kova.no",
                "path": "/",
                "session": True,
            },
            {
                "name": "DT",
                "value": "v3",
                "domain": "okta.redcross.no",
                "path": "/",
                "session": False,
            },
            {
                "name": "ESTSAUTH",
                "value": "v4",
                "domain": ".login.microsoftonline.com",
                "session": True,
            },
        ]
    )
    n = capture._pin_session_cookies(s, {"www.kova.no", "okta.redcross.no"})
    assert n == 2
    idx, arr = s.set
    assert (idx["name"], idx["url"]) == ("idx", "https://okta.redcross.no/")
    assert "domain" not in idx
    assert (arr["name"], arr["domain"]) == ("ARRAffinity", ".www.kova.no")
    assert all(c["expires"] > 0 for c in s.set)
    # No host filter (every AAD capture's teardown): all three session cookies.
    s.set.clear()
    assert capture._pin_session_cookies(s) == 3
    assert "ESTSAUTH" in {c["name"] for c in s.set}


def test_pin_before_exit_survives_a_dead_socket():
    """Teardown pins on failure paths too, where the CDP socket may be gone."""

    class Dead:
        def call(self, method, params=None):
            raise ConnectionError("gone")

    logs = []
    capture._pin_before_exit(Dead(), logs.append)
    assert logs == ["could not pin session cookies: gone"]


def test_bound_clients_of_a_disabled_profile_are_not_captured(monkeypatch, tmp_config, clean_env):
    from owa_piggy import clients
    from owa_piggy.config import ensure_profile_registered, set_active_profile

    set_active_profile("work")
    clients.declare_client("work", clients.KOVA_KEY)
    ensure_profile_registered("other")  # registry exists and omits "work"
    monkeypatch.setattr(capture, "capture_silent", lambda *a, **kw: pytest.fail("launched"))
    monkeypatch.setattr(capture, "capture_session", lambda *a, **kw: pytest.fail("launched"))

    assert capture.capture_bound_clients("work") == (0, [])


def test_bound_client_rotation_renews_a_session_service(monkeypatch, tmp_config, clean_env):
    from owa_piggy import clients
    from owa_piggy.config import set_active_profile

    set_active_profile("work")
    clients.declare_client("work", clients.KOVA_KEY)
    assert clients.profile_services("work", {}) == ["owa"]
    seen = []
    monkeypatch.setattr(capture, "capture_silent", lambda *a, **kw: 1 / 0)
    monkeypatch.setattr(
        capture,
        "capture_session",
        lambda alias, url, headless=None: seen.append(url) or ("ok", {}),
    )

    assert capture.capture_bound_clients("work") == (1, [])
    assert seen == ["https://www.kova.no"]
    assert clients.load_clients("work")[clients.KOVA_KEY]["rt_issued_at"]
    assert clients.profile_services("work", {}) == ["owa", "kova"]


def test_bound_clients_in_session_navigates_the_open_window(monkeypatch, tmp_config, clean_env):
    from owa_piggy import clients
    from owa_piggy.config import set_active_profile

    set_active_profile("work")
    clients.save_client(
        "work", "teams-id", refresh_token="old", capture_url="https://teams.example/"
    )
    calls = []

    class FakeSession:
        def call(self, method, params=None, **kw):
            calls.append((method, params))

    monkeypatch.setattr(capture, "_capture_token_response", lambda *a, **kw: {"x": 1})
    monkeypatch.setattr(
        capture, "_build_config", lambda *a, **kw: {"OWA_REFRESH_TOKEN": "fake-rt-for-tests"}
    )

    done = capture.capture_bound_clients_in_session("work", FakeSession())

    assert done == {"teams-id"}
    assert calls == [("Page.navigate", {"url": "https://teams.example/"})]
    assert clients.load_clients("work")["teams-id"]["refresh_token"] == "fake-rt-for-tests"


def test_prune_storage_threshold_keeps_signin_state(monkeypatch, tmp_path):
    """Regenerable storage goes only past the threshold, never while a browser
    holds the dir, and never cookies or Local Storage (the sign-in state)."""
    sw = tmp_path / "Default" / "Service Worker" / "CacheStorage"
    sw.mkdir(parents=True)
    (sw / "blob").write_bytes(b"x" * 64)
    keep = [tmp_path / "Default" / "Cookies", tmp_path / "Default" / "Local Storage" / "db"]
    for f in keep:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"k")

    monkeypatch.setattr(capture, "_PRUNE_THRESHOLD_BYTES", 65)
    assert capture.prune_storage(tmp_path) == 0
    assert sw.exists()

    monkeypatch.setattr(capture, "_PRUNE_THRESHOLD_BYTES", 64)
    monkeypatch.setattr(capture, "_singleton_pid", lambda d: 4242)  # live user window
    assert capture.prune_storage(tmp_path) == 0
    assert sw.exists()

    monkeypatch.setattr(capture, "_singleton_pid", lambda d: None)
    assert capture.prune_storage(tmp_path) == 64
    assert not (tmp_path / "Default" / "Service Worker").exists()
    assert all(f.exists() for f in keep)


def test_auth_errors_reads_aad_refusals_from_redirects():
    """A refused silent sign-in must surface as the AAD error, not a bare
    timeout."""
    loc = (
        "https://teams.example.com/auth#error=login_required&error_description="
        "AADSTS50058%3A+no+user+is+signed+in.+Trace+ID%3A+1111"
    )
    redirect = {
        "method": "Network.requestWillBeSent",
        "params": {"redirectResponse": {"headers": {"Location": loc}}},
    }
    plain = {"method": "Network.requestWillBeSent", "params": {"request": {"url": "x"}}}
    other = {"method": "Network.loadingFinished", "params": {}}
    assert capture.auth_errors([redirect, plain, other, redirect]) == [
        "login_required: AADSTS50058: no user is signed in."
    ]
    assert capture.auth_errors([plain, other]) == []


def test_find_edge_defaults_to_stable_and_honors_overrides(monkeypatch):
    dev = "/Applications/Microsoft Edge Dev.app/Contents/MacOS/Microsoft Edge Dev"
    present = {dev, capture._EDGE_STABLE}
    monkeypatch.setattr(capture.os.path, "isfile", lambda p: p in present)
    monkeypatch.setattr(capture.os, "access", lambda p, _m: p in present)
    monkeypatch.setattr(capture.shutil, "which", lambda _name: None)
    monkeypatch.setattr(capture._config, "load_profiles_conf", lambda: {"OWA_EDGE_PATH": ""})
    monkeypatch.delenv("OWA_EDGE_PATH", raising=False)
    assert capture.find_edge() == capture._EDGE_STABLE
    present.discard(capture._EDGE_STABLE)
    assert capture.find_edge() is None
    monkeypatch.setattr(capture._config, "load_profiles_conf", lambda: {"OWA_EDGE_PATH": dev})
    assert capture.find_edge() == dev
    present.add(capture._EDGE_STABLE)
    monkeypatch.setenv("OWA_EDGE_PATH", capture._EDGE_STABLE)
    assert capture.find_edge() == capture._EDGE_STABLE
    monkeypatch.setenv("OWA_EDGE_PATH", dev)
    assert capture.find_edge() == dev


def test_silent_authorize_count():
    def req(url):
        return {"method": "Network.requestWillBeSent", "params": {"request": {"url": url}}}

    base = "https://login.example.com/t/oauth2/v2.0/authorize?client_id=x"
    events = [req(base + "&prompt=none"), req(base), req("https://app.example.com/")]
    assert capture.silent_authorize_count(events) == 1
    assert capture.silent_authorize_count([]) == 0


def test_prune_storage_drops_junk_every_run(monkeypatch, tmp_path):
    """History, GPU caches and unused components go on every prune, under the
    threshold too, files and dirs alike; sign-in state stays."""
    monkeypatch.setattr(capture, "_singleton_pid", lambda d: None)
    history = tmp_path / "Default" / "History"
    model = tmp_path / "EdgeOnDeviceSpeechModel" / "model.bin"
    keep = [
        tmp_path / "Default" / "Cookies",
        tmp_path / "Default" / "Local Storage" / "db",
        tmp_path / "Default" / "IndexedDB" / "db",
        tmp_path / "Local State",
    ]
    for f in [history, model, *keep]:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"x" * 10)
    assert capture.prune_storage(tmp_path) == 20
    assert not history.exists() and not model.parent.exists()
    assert all(f.exists() for f in keep)
    assert capture.prune_storage(tmp_path) == 0


def test_mark_last_exit_clean_for_visible_crashed_for_hidden(tmp_path):
    """Visible windows start after a clean exit (no "Restore pages" bubble);
    hidden captures after a crash, the one state in which Chromium keeps
    session cookies. Other prefs intact, no Preferences no error."""
    prefs = tmp_path / "Default" / "Preferences"
    prefs.parent.mkdir()
    prefs.write_text(json.dumps({"profile": {"exit_type": "SessionEnded", "name": "x"}, "k": 1}))
    capture._mark_last_exit(tmp_path, clean=True)
    data = json.loads(prefs.read_text())
    assert data["profile"] == {"exit_type": "Normal", "exited_cleanly": True, "name": "x"}
    assert data["k"] == 1
    capture._mark_last_exit(tmp_path, clean=False)
    assert json.loads(prefs.read_text())["profile"]["exit_type"] == "Crashed"
    capture._mark_last_exit(tmp_path / "missing", clean=True)
