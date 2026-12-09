"""Opt-in copy of a profile's refresh token to remote runners.

A profile's `OWA_MODE` setting says where its token may live besides this
machine: `client` (default; absent means the same), `vps`, `cf`, or `vps,cf`.
Only this machine reseeds (Entra's 24h window needs a browser). A remote
runner uses the pushed copy with `OWA_AUTO_RESEED=0`, so it never opens a
browser: when the token expires it fails and waits for the next push.

`push` only reads profile files; it never refreshes, reseeds or rewrites a
token. `client` profiles are never sent. Tokens never reach stdout or stderr:
output is profile, target and sizes or field names only.

Targets:
  vps  `rsync` of one file, `<OWA_PUSH_VPS>/<profile>/config.json`. The
       destination is an rsync destination such as `owa-push:` that the
       user's ssh config resolves (it can pin a restricted key). rsync writes
       a temp file and renames, so a remote reader never sees half a file.
  cf   POST to krok's `/ingest/accounts` (`OWA_PUSH_CF_URL`, bearer
       `OWA_PUSH_CF_TOKEN`), one account per profile. The payload is the one
       krok_sync.py sent before it moved here.
"""

from __future__ import annotations

import gzip
import json
import os
import subprocess
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from .config import ConfigCorruptError, profile_config_path, read_doc

MODES = ("client", "vps", "cf", "vps,cf")
TARGETS = ("vps", "cf")
TIMEOUT = 30

# The OWA SPA client ID: what krok assumes when a payload leaves client_id out.
OWA_CLIENT_ID = "9199bf20-a13f-4107-85dc-02114787ef48"


def parse_mode(value: str | None) -> tuple[str, ...]:
    """Targets named by an OWA_MODE value. Absent, empty and `client` are
    the same: no targets. Raises ValueError on anything else."""
    parts = [p.strip() for p in (value or "").split(",") if p.strip()]
    if not parts or parts == ["client"]:
        return ()
    bad = [p for p in parts if p not in TARGETS]
    if bad:
        raise ValueError(f"invalid OWA_MODE {value!r}: use one of {', '.join(MODES)}")
    return tuple(t for t in TARGETS if t in parts)


def canonical_mode(value: str) -> str:
    """Normalize a user-supplied mode ('cf,vps' -> 'vps,cf', '' -> 'client')."""
    return ",".join(parse_mode(value)) or "client"


def cf_payload(profile: str, s: dict[str, str]) -> dict[str, Any] | None:
    """The `/ingest/accounts` body for a profile's settings, or None when the
    profile cannot be a krok mailbox (no refresh token, provider not msal or
    google). Field names and the msal/google mapping are krok's AccountIn."""
    provider = (s.get("OWA_PROVIDER") or "msal").strip() or "msal"
    rt = s.get("OWA_REFRESH_TOKEN", "").strip()
    if provider not in ("msal", "google") or not rt:
        return None
    out: dict[str, Any] = {
        "alias": (s.get("OWA_PUSH_CF_ALIAS") or profile).strip(),
        "provider": provider,
        "client_id": (s.get("OWA_CLIENT_ID") or OWA_CLIENT_ID).strip(),
        "refresh_token": rt,
    }
    for src, dst in (
        ("OWA_EMAIL", "email"),
        ("OWA_TENANT_ID", "tenant_id"),
        ("OWA_ORIGIN", "origin"),
        ("OWA_CLIENT_SECRET", "client_secret"),
        ("OWA_RT_ISSUED_AT", "rt_issued_at"),
    ):
        v = (s.get(src) or "").strip()
        if v:
            out[dst] = v
    return out


def _push_vps(profile: str, doc: dict[str, Any], dry_run: bool) -> str:
    dest = os.environ.get("OWA_PUSH_VPS", "").strip()
    if not dest:
        raise RuntimeError("OWA_PUSH_VPS is not set (an rsync destination, e.g. owa-push:)")
    body = json.dumps(doc, indent=2) + "\n"
    if dry_run:
        return f"would send config.json ({len(body)} bytes) to {dest}"
    # A staging tree holding exactly <profile>/config.json: `rsync -r` of the
    # profile dir creates the remote profile dir and nothing else travels.
    with tempfile.TemporaryDirectory(prefix="owa-push.") as tmp:
        src = Path(tmp) / profile
        src.mkdir(mode=0o700)
        f = src / "config.json"
        fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(body)
        try:
            r = subprocess.run(
                ["rsync", "-r", str(src), dest],
                capture_output=True,
                text=True,
                timeout=120,
            )
        except (OSError, subprocess.TimeoutExpired) as e:
            raise RuntimeError(f"rsync: {type(e).__name__}") from None
    if r.returncode:
        detail = (r.stderr or "").strip().splitlines()[-1:] or [""]
        raise RuntimeError(f"rsync exit {r.returncode}: {detail[0]}")
    return f"sent config.json ({len(body)} bytes)"


def _push_cf(profile: str, doc: dict[str, Any], dry_run: bool) -> str:
    url = os.environ.get("OWA_PUSH_CF_URL", "").strip().rstrip("/")
    token = os.environ.get("OWA_PUSH_CF_TOKEN", "").strip()
    if not url or not token:
        raise RuntimeError("OWA_PUSH_CF_URL and OWA_PUSH_CF_TOKEN must both be set")
    payload = cf_payload(profile, doc["settings"])
    if payload is None:
        return "skipped: no refresh token or provider not msal/google"
    fields = ", ".join(sorted(k for k in payload if k != "refresh_token"))
    if dry_run:
        return f"would POST account {payload['alias']!r} (fields: {fields}, refresh_token)"
    req = urllib.request.Request(
        url + "/ingest/accounts",
        data=gzip.compress(json.dumps(payload, separators=(",", ":")).encode()),
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "User-Agent": "owa-piggy",
            "Content-Type": "application/json",
            "Content-Encoding": "gzip",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT):
            pass
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}") from None
    except (urllib.error.URLError, TimeoutError) as e:
        raise RuntimeError(f"request failed: {type(e).__name__}") from None
    return f"posted account {payload['alias']!r}"


_SENDERS = {"vps": _push_vps, "cf": _push_cf}


def push_profiles(profiles: list[str], *, dry_run: bool = False, explicit: bool = False) -> int:
    """Send each profile to the targets its OWA_MODE names; one line per
    profile/target. `explicit` (a named --profile) reports a client profile
    instead of skipping it silently. Returns 1 if any target failed."""
    failed = False
    for profile in profiles:
        try:
            doc = read_doc(profile_config_path(profile), strict=True)
            targets = parse_mode(doc["settings"].get("OWA_MODE"))
        except (ConfigCorruptError, ValueError) as e:
            print(f"[{profile}] FAILED: {e}")
            failed = True
            continue
        if not targets:
            if explicit:
                print(f"[{profile}] skipped: mode is client, never pushed (owa-piggy mode)")
            continue
        for target in targets:
            try:
                print(f"[{profile}] {target}: {_SENDERS[target](profile, doc, dry_run)}")
            except RuntimeError as e:
                print(f"[{profile}] {target}: FAILED: {e}")
                failed = True
    return 1 if failed else 0
