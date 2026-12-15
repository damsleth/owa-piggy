"""Remote mode: get tokens from an `owa-piggy serve` hub (see `serve.py`).

On when `OWA_REMOTE` is set (`http://<hub>:8377`), with the hub's secret in
`OWA_REMOTE_TOKEN`. This device then holds no refresh token; `token`,
`decode`, `remaining` and a read-only `profiles` ask the hub, and commands
that need local profiles are refused.

Consumers (owa-tools) read our exit code, stdout JSON and `ERROR:` stderr
lines, so a hub error is replayed as the hub's own stderr and exit code.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import urlencode

from .conventions import EXIT_TRANSIENT

# Commands that work without local profiles.
COMMANDS = frozenset({"token", "decode", "remaining", "profiles", "audiences", "version"})
# owa-tools kills `owa-piggy token` after 60 s and `profiles` after 5 s;
# stay under both so the caller gets our error line, not a timeout.
TOKEN_TIMEOUT = 55
PROFILES_TIMEOUT = 4
# ponytail: no access-token cache here, the hub's cache answers repeats.
# Add one if the round trip per call is measured as slow.

# The hub is reached directly, never through http_proxy or the system proxy:
# a proxy would see the secret and the tokens in clear, and cannot route to a
# tailnet address anyway.
_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def base_url() -> str:
    return os.environ.get("OWA_REMOTE", "").strip().rstrip("/")


def fetch(path: str, params: dict[str, str | None], *, timeout: float) -> tuple[int, Any]:
    """GET a hub endpoint. Returns (0, parsed JSON), or (exit code, None)
    with the reason already on stderr."""
    url = base_url()
    if not url.startswith(("http://", "https://")):
        print("ERROR: OWA_REMOTE must be an http:// or https:// URL", file=sys.stderr)
        return 1, None
    query = urlencode({k: v for k, v in params.items() if v})
    req = urllib.request.Request(
        f"{url}{path}?{query}" if query else f"{url}{path}",
        headers={
            "Authorization": f"Bearer {os.environ.get('OWA_REMOTE_TOKEN', '').strip()}",
            "User-Agent": "owa-piggy",
        },
    )
    try:
        with _DIRECT.open(req, timeout=timeout) as resp:
            return 0, json.load(resp)
    except urllib.error.HTTPError as e:
        try:
            body = json.load(e)
            stderr, rc = str(body["stderr"]), int(body["exit_code"])
        except (ValueError, KeyError, TypeError):
            print(f"ERROR: owa-piggy hub at {url} answered HTTP {e.code}", file=sys.stderr)
            return 1, None
        sys.stderr.write(stderr)
        return rc or 1, None
    except (OSError, ValueError) as e:  # URLError and timeouts are OSError
        reason = getattr(e, "reason", None) or type(e).__name__
        print(f"ERROR: owa-piggy hub unreachable at {url}: {reason}", file=sys.stderr)
        return EXIT_TRANSIENT, None
