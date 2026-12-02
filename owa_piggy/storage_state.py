"""Export the sidecar's relevant cookies in Playwright storageState format."""

from __future__ import annotations

import argparse
import json
import os
import time
from urllib.parse import urlsplit

from . import capture, config
from .cdp import CdpError


class SignInRequired(RuntimeError):
    """The requested page did not complete its sign-in."""


def https_url(value: str) -> str:
    """Reject relative and non-HTTPS URLs before starting the browser."""
    try:
        parsed = urlsplit(value)
        if (
            parsed.scheme.lower() != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.port is not None
            and not 0 < parsed.port < 65536
            or any(c.isspace() or ord(c) < 32 for c in value)
        ):
            raise ValueError
    except ValueError:
        raise argparse.ArgumentTypeError("URL must be an absolute HTTPS URL") from None
    return value


def matches_cookie(domain: str, hosts: set[str]) -> bool:
    """Chromium prefixes domain cookies with a dot; bare domains are host-only."""
    domain = domain.lower()
    bare = domain.lstrip(".")
    return bool(bare) and any(
        host == bare or (domain.startswith(".") and host.endswith("." + bare)) for host in hosts
    )


def playwright_cookies(cookies: list[dict], hosts: set[str]) -> list[dict]:
    """Convert CDP cookies; Playwright defaults an unspecified SameSite to Lax."""
    hosts = {host.lower() for host in hosts}
    return [
        {
            "name": c["name"],
            "value": c["value"],
            "domain": c["domain"],
            "path": c["path"],
            "expires": -1 if c.get("session") else c["expires"],
            "httpOnly": c["httpOnly"],
            "secure": c["secure"],
            "sameSite": c.get("sameSite") or "Lax",
        }
        for c in cookies
        if matches_cookie(c["domain"], hosts)
        or c["domain"].lower() in {"login.microsoftonline.com", ".login.microsoftonline.com"}
    ]


def storage_state(alias: str, urls: list[str]) -> dict:
    """Visit each destination under the same lock and teardown as silent capture."""
    if config.profile_is_disabled(alias):
        raise RuntimeError(
            f"profile {alias!r} is disabled; enable it in `owa-piggy profiles` first"
        )
    edge_dir = config.profile_edge_dir(alias)
    if not edge_dir.is_dir():
        raise RuntimeError(
            f"[{alias}] no Edge sidecar; run `owa-piggy reseed --profile {alias} --visual`"
        )
    port = capture.find_free_port()
    profile, _ = config.load_config(config.profile_config_path(alias))
    user_agent = os.environ.get("OWA_USER_AGENT") or profile.get("OWA_USER_AGENT") or None
    proc = capture.launch_edge(
        edge_dir, port, headless=True, url=urls[0], offscreen=True, user_agent=user_agent
    )
    session = None
    log = capture._logger(f"storage-state/{alias}")
    try:
        session = capture._open_session(port)
        session.call("Page.enable", {})
        session.call("Network.enable", {})
        for url in urls:
            host = (urlsplit(url).hostname or "").lower()
            session.call("Page.navigate", {"url": url})
            deadline = time.monotonic() + 60
            settled = None
            while time.monotonic() < deadline:
                try:
                    result = session.call(
                        "Runtime.evaluate",
                        {
                            "expression": (
                                "JSON.stringify({url: location.href, ready: document.readyState})"
                            ),
                            "returnByValue": True,
                        },
                        timeout=min(5, max(0.1, deadline - time.monotonic())),
                    )
                    state = json.loads(result.get("result", {}).get("value", "{}"))
                    current = urlsplit(state.get("url", ""))
                    current_host = (current.hostname or "").lower()
                    good = (
                        current_host == host
                        and not capture._is_login_host(current_host)
                        and not current_host.startswith("login.")
                        and "/authorize" not in current.path.lower()
                        and state.get("ready") == "complete"
                    )
                # A busy renderer (a heavy page still loading) can miss the 5 s reply
                # window: not ready yet, poll on.
                except (CdpError, TimeoutError):
                    good = False
                now = time.monotonic()
                if good:
                    if settled is not None and now - settled >= 2:
                        break
                    if settled is None:
                        settled = now
                else:
                    settled = None
                time.sleep(0.3)
            else:
                raise SignInRequired(
                    f"[{alias}] sign-in did not return to the requested host; "
                    f"run `owa-piggy reseed --profile {alias} --visual`"
                )
        cookies = session.call("Network.getAllCookies", {}).get("cookies", [])
        hosts = {urlsplit(url).hostname or "" for url in urls}
        return {"cookies": playwright_cookies(cookies, hosts), "origins": []}
    finally:
        if session is not None:
            capture._pin_before_exit(session, log)
            session.close()
        capture._terminate(proc)
