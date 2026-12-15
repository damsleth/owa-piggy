"""Opt-in tailnet hub: hand access tokens to the user's other devices.

`owa-piggy serve` runs on one always-on host that holds the profiles (sent
there by `push`). A client device sets `OWA_REMOTE` and its `owa-piggy
token` asks this hub instead of holding a refresh token (see `remote.py`).

What a caller can get: an access token for a served profile, and the list
of served profiles. Never a refresh token. What keeps others out: the
shared secret in `OWA_SERVE_TOKEN`. Being on the tailnet is not enough.

Each token request runs `owa-piggy token --json` as a child process rather
than minting in this process: `config.set_active_profile` rebinds module
globals, so two threads minting for different profiles would cross. The
child also passes every existing gate (disabled profiles, audience
validation, the cache, locked rotation persist) with no second copy here.
The child runs with `OWA_AUTO_RESEED=0`: a remote request never opens a
browser.

Served profiles are named on this host (`OWA_SERVE_PROFILES`), not in the
profile's config.json, because `push` replaces that file: a revocation made
here would be undone by the next push.
"""

from __future__ import annotations

import hmac
import json
import os
import re
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, cast
from urllib.parse import parse_qs, urlsplit

from .config import load_config, load_profiles_conf, profile_config_path, validate_alias
from .scopes import PIM_PERMISSION

DEFAULT_PORT = 8377
MIN_SECRET = 32
# Under owa-tools' own 60 s cap on `owa-piggy token`, and under the client's
# 55 s (remote.TOKEN_TIMEOUT), so the caller sees our error, not a kill.
CHILD_TIMEOUT = 45

_AUDIENCE_RE = re.compile(r"[A-Za-z0-9._-]{1,64}")
_SCOPE_RE = re.compile(r"[A-Za-z0-9._:/ -]{1,512}")
# PIM tokens activate directory roles; they stay on the machine that signed in.
_PIM_MARK = PIM_PERMISSION.rsplit("/", 1)[1].lower()
# ponytail: fixed cap of 4 concurrent mints; make it a setting if a fan-out queues.
_children = threading.BoundedSemaphore(4)

Reply = tuple[int, dict[str, Any]]


def _err(status: int, message: str, exit_code: int = 1) -> Reply:
    """Error body the client replays: stderr verbatim, then the exit code."""
    return status, {"exit_code": exit_code, "stderr": f"ERROR: {message}\n"}


def run_token(alias: str, audience: str, scope: str) -> tuple[int, str, str]:
    """Mint in a child process. Values travel as `--flag=value` list items:
    no shell, and a value starting with `-` cannot become a flag."""
    argv = [sys.executable, "-m", "owa_piggy", "token", "--json", f"--profile={alias}"]
    if audience:
        argv.append(f"--audience={audience}")
    if scope:
        argv.append(f"--scope={scope}")
    # No OWA_* from the hub's environment reaches the child: not the secret,
    # not OWA_REMOTE (the child would call back into a hub), not an
    # OWA_REFRESH_TOKEN / OWA_TENANT_ID override meant for another profile.
    env = {k: v for k, v in os.environ.items() if not k.startswith("OWA_")}
    env["OWA_AUTO_RESEED"] = "0"
    with _children:
        try:
            proc = subprocess.run(
                argv, capture_output=True, text=True, timeout=CHILD_TIMEOUT, env=env
            )
        except subprocess.TimeoutExpired:
            return 2, "", "ERROR: token mint timed out on the hub\n"
    return proc.returncode, proc.stdout, proc.stderr


def token_reply(query: dict[str, str], served: tuple[str, ...]) -> Reply:
    alias = query.get("profile") or load_profiles_conf()["OWA_DEFAULT_PROFILE"]
    audience, scope = query.get("audience", ""), query.get("scope", "")
    if not alias or not validate_alias(alias)[0]:
        return _err(400, "invalid or missing profile")
    if audience and not _AUDIENCE_RE.fullmatch(audience):
        return _err(400, "invalid audience")
    if scope and not _SCOPE_RE.fullmatch(scope):
        return _err(400, "invalid scope")
    if audience.lower() == "pim" or _PIM_MARK in scope.lower():
        return _err(403, "PIM tokens are not served by the hub")
    refused = _err(403, f"profile {alias!r} is not served by this hub")
    if alias not in served:
        return refused
    # A folded alias mints from its parent: the parent must be served too.
    parent = load_config(profile_config_path(alias))[0].get("OWA_FOLDED_INTO", "").strip()
    if parent and parent not in served:
        return refused

    rc, out, err = run_token(alias, audience, scope)
    if rc:
        return 502, {"exit_code": rc, "stderr": err}
    try:
        body = json.loads(out)
    except ValueError:
        body = None
    if not isinstance(body, dict) or not body.get("access_token"):
        return _err(502, "hub minted no access token")
    # Backstop for a profile whose default audience is PIM.
    if _PIM_MARK in str(body.get("scope", "")).lower():
        return _err(403, "PIM tokens are not served by the hub")
    # A fresh exchange echoes the rotated refresh token. It never leaves the hub.
    body.pop("refresh_token", None)
    body.pop("id_token", None)
    return 200, body


def profiles_reply(served: tuple[str, ...]) -> Reply:
    from .cli import _profiles_report  # cli imports this module

    report = _profiles_report()
    rows = [
        {**row, "edge_dir": ""}  # a hub path means nothing on a client
        for row in report["profiles"]
        if row["alias"] in served
    ]
    default = report["default"] if report["default"] in served else None
    return 200, {"default": default, "profiles": rows}


class _Hub(ThreadingHTTPServer):
    daemon_threads = True
    secret = ""
    served: tuple[str, ...] = ()


class _Handler(BaseHTTPRequestHandler):
    server_version = "owa-piggy"
    sys_version = ""
    timeout = 10  # a caller that never finishes its request does not hold a thread

    def do_GET(self) -> None:
        hub = cast(_Hub, self.server)
        url = urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        given = self.headers.get("Authorization", "").encode()
        if not hmac.compare_digest(given, f"Bearer {hub.secret}".encode()):
            status, body = _err(401, "hub rejected the bearer secret (OWA_REMOTE_TOKEN)")
        elif url.path == "/v1/token":
            status, body = token_reply(query, hub.served)
        elif url.path == "/v1/profiles":
            status, body = profiles_reply(hub.served)
        else:
            status, body = _err(404, "unknown path")
        payload = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)
        # Path without the query string; never a token, never the secret.
        print(
            f"{time.strftime('%Y-%m-%dT%H:%M:%S')} {self.client_address[0]} {url.path} "
            f"profile={query.get('profile', '-')!r} audience={query.get('audience', '-')!r} "
            f"{status}",
            file=sys.stderr,
            flush=True,
        )

    def log_message(self, format: str, *args: Any) -> None:
        pass  # the default logs the full request line; do_GET logs its own


def make_server(bind: str, port: int, secret: str, served: list[str]) -> _Hub:
    """Build the hub, or raise ValueError saying why it must not start."""
    if len(secret) < MIN_SECRET:
        raise ValueError(
            f"OWA_SERVE_TOKEN must be set to at least {MIN_SECRET} characters "
            "(e.g. `openssl rand -hex 32`)"
        )
    if bind in ("", "0.0.0.0", "::"):
        raise ValueError("refusing to listen on every interface; bind the tailnet address")
    if not served:
        raise ValueError("no profiles to serve: set OWA_SERVE_PROFILES=<alias>,<alias>")
    bad = [a for a in served if not validate_alias(a)[0]]
    if bad:
        raise ValueError(f"invalid profile alias in OWA_SERVE_PROFILES: {', '.join(bad)}")
    try:
        hub = _Hub((bind, port), _Handler)
    except OSError as e:
        raise ValueError(f"cannot listen on {bind}:{port}: {e}") from None
    hub.secret, hub.served = secret, tuple(served)
    return hub


def serve(bind: str, port: int, secret: str, served: list[str]) -> int:
    try:
        hub = make_server(bind, port, secret, served)
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    print(f"owa-piggy hub on http://{bind}:{port} serving: {', '.join(served)}", file=sys.stderr)
    try:
        hub.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        hub.server_close()
    return 0
