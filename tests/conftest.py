"""Shared fixtures for the owa-piggy test suite.

No network. No real tokens. No writes outside tmp_path.
"""

import base64
import json

import pytest


def _b64url(obj):
    """Encode a dict as unpadded base64url-JSON (how JWT segments are stored)."""
    raw = json.dumps(obj, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


@pytest.fixture
def make_jwt():
    """Build a synthetic three-segment JWT. The signature segment is a
    placeholder; owa-piggy never validates it."""

    def _make(payload, header=None, signature="sig"):
        h = header if header is not None else {"alg": "RS256", "typ": "JWT"}
        return f"{_b64url(h)}.{_b64url(payload)}.{signature}"

    return _make


@pytest.fixture(autouse=True)
def _never_touch_real_config(tmp_path, monkeypatch):
    """Hard guard: no test may read or write ~/.config/owa-piggy.

    This module's "no writes outside tmp_path" promise only held for tests
    that requested `tmp_config`; anything calling `main()` without it ran
    against the developer's real profile tree. Harmless while every
    startup step was read-only or idempotent-on-existing-layout - but the
    moment main() grew a migration that *writes* (folding client-bound
    profiles into their identity's profile), a plain `pytest` run started
    mutating live credentials. Redirect the tree for every test; tests that
    ask for `tmp_config` still get their own path, applied after this one.
    """
    # A developer machine in remote mode would send every test to its real hub.
    monkeypatch.delenv("OWA_REMOTE", raising=False)
    monkeypatch.delenv("OWA_REMOTE_TOKEN", raising=False)
    sandbox = tmp_path / "owa-piggy-guard"
    from owa_piggy import config as config_mod
    from owa_piggy import setup as setup_mod

    monkeypatch.setattr(config_mod, "ROOT_DIR", sandbox)
    guard_path = sandbox / "profiles" / "default" / "config"
    monkeypatch.setattr(config_mod, "CONFIG_PATH", guard_path)
    monkeypatch.setattr(setup_mod, "CONFIG_PATH", guard_path, raising=False)


@pytest.fixture
def tmp_config(tmp_path, monkeypatch):
    """Redirect the owa-piggy config tree to a path under tmp_path.

    Patches both `ROOT_DIR` (profiles/profiles.conf resolve through it)
    and `CONFIG_PATH` (the active profile's config). Returns the `default`
    profile's config path, so tests that call `save_config(...)` directly
    create the single on-disk profile that main() then resolves to.
    """
    fake_root = tmp_path / "owa-piggy"
    fake_path = fake_root / "profiles" / "default" / "config.json"
    from owa_piggy import config as config_mod

    monkeypatch.setattr(config_mod, "ROOT_DIR", fake_root)
    monkeypatch.setattr(config_mod, "CONFIG_PATH", fake_path)
    # setup.py re-exports CONFIG_PATH at module load time, so patch there too.
    from owa_piggy import setup as setup_mod

    monkeypatch.setattr(setup_mod, "CONFIG_PATH", fake_path, raising=False)
    return fake_path


@pytest.fixture
def clean_env(monkeypatch):
    """Strip any OWA_* env vars so tests start from a known state."""
    for key in (
        "OWA_REFRESH_TOKEN",
        "OWA_TENANT_ID",
        "OWA_CLIENT_ID",
        "OWA_DEFAULT_AUDIENCE",
        "OWA_RESEED_SCRIPT",
        "OWA_PROFILE",
    ):
        monkeypatch.delenv(key, raising=False)


@pytest.fixture
def frozen_time(monkeypatch):
    """Pin time.time() inside owa_piggy.jwt (used by token_minutes_remaining)
    so remaining-minute assertions are deterministic. Does NOT freeze the
    cache module's time - tests that care about cache-hit thresholds should
    use real-time offsets (now + 3600, etc.)."""
    fixed = 1_700_000_000.0  # 2023-11-14T22:13:20Z
    import owa_piggy.jwt as jwt_mod

    monkeypatch.setattr(jwt_mod.time, "time", lambda: fixed)
    return fixed


def write_doc(path, settings=None, clients=None):
    """Write a v2 profile config.json at `path` (fake values only)."""
    import json

    path.parent.mkdir(parents=True, exist_ok=True)
    doc = {"version": 2, "settings": settings or {}, "clients": clients or []}
    path.write_text(json.dumps(doc))
    return path


def read_settings(path):
    """The `settings` map of the config.json at `path`."""
    import json

    return json.loads(path.read_text())["settings"]
