"""Edge-headless reseed (24h hard-cap recovery).

Two backends:

* Default (legacy MSAL cache): the heavy lifting lives in
  scripts/reseed-from-edge.sh (shipped as a data-file to
  share/owa-piggy/scripts/). This module finds the script and invokes
  it with the right per-profile environment so the sidecar Edge
  launches against the correct userdata dir and the nested
  `owa-piggy setup` writes into the right profile.

* Network capture (`OWA_AUTH_MODE=capture`): the profile config has
  this key set by `setup --email`. We dispatch to capture.capture_silent
  which drives a headless Edge entirely from Python and intercepts the
  rotated refresh token off the /oauth2/v2.0/token response. This is
  the only path that works for tenants whose MSAL.js encrypts the
  localStorage cache (modern Okta-federated SPAs).
"""

from __future__ import annotations

import os
import subprocess
import sys
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from . import config as _config
from .cache import clear_cache
from .config import (
    OPAQUE_PROVIDERS,
    iso_utc_now,
    list_profiles,
    load_config,
    load_profiles_conf,
    parse_iso_utc,
    profile_is_disabled,
    profiles_conf_path,
    save_config,
    set_active_profile,
)
from .conventions import EXIT_AUTH
from .scripts import find_reseed_script


def _profile_cdp_port(alias: str) -> int:
    """Derive a stable CDP debug port for `alias`.

    The legacy scrape backend (reseed-from-edge.sh) reads CDP_PORT from
    the environment. The per-profile launchd plists used to inject it;
    the single shared agent does not, so the scrape path derives it here
    instead. Capture mode is unaffected - it picks a free port at runtime.

    Any stable per-alias hash works; nothing outside Python recomputes
    this, so zlib.crc32 (stdlib, deterministic) replaces the former
    hand-rolled POSIX-cksum table.
    """
    return 9222 + (zlib.crc32(alias.encode()) % 10000)


# How long an auto-persisted "this profile needs a visible browser"
# preference is trusted before headless gets another chance.
_HEADLESS_PREF_TTL_HOURS = 24

# Consecutive runs in which a *pinned*-headless profile's headless capture
# failed but the non-headless fallback worked, before reseed stops paying
# for the doomed headless attempts (2 x the capture timeout) and goes
# straight to non-headless - for _HEADLESS_PREF_TTL_HOURS, then headless
# gets another try. One failure is noise (a cold Edge start, a slow /token
# round-trip); three in a row is the tenant.
_HEADLESS_FAIL_STREAK = 3

# How many consecutive unattended sign-in failures a capture profile may
# rack up before scheduled reseed stops launching Edge for it. Every
# attempt against an expired sidecar session parks on login.* - which,
# for an account with a remembered identity, fires an Authenticator
# number-match push the user cannot answer, because the window is
# offscreen. Left unbounded that is one unanswerable push per hour until
# someone notices. Three keeps the self-healing retries (a session that
# comes back on its own) and cuts the nagging.
_MAX_REAUTH_FAILS = 3


def _reauth_fails(config: dict[str, str]) -> int:
    """Consecutive unattended 'reauth' failures recorded for this profile.

    The count is tied to the refresh token it was observed against:
    OWA_REAUTH_FAILS_AT holds the OWA_RT_ISSUED_AT that was current when
    it was last bumped. Every path that persists a fresh RT restamps
    OWA_RT_ISSUED_AT (a successful reseed, every `setup` variant), which
    orphans the counter and resets it to zero - so none of those call
    sites needs to know this counter exists.
    """
    at = (config.get("OWA_REAUTH_FAILS_AT") or "").strip()
    if at != (config.get("OWA_RT_ISSUED_AT") or "").strip():
        return 0
    try:
        return int((config.get("OWA_REAUTH_FAILS") or "0").strip() or 0)
    except ValueError:
        return 0


def _record_reauth_fail(config: dict[str, str]) -> int:
    """Bump the counter and persist it. Returns the new total."""
    total = _reauth_fails(config) + 1
    config["OWA_REAUTH_FAILS"] = str(total)
    config["OWA_REAUTH_FAILS_AT"] = (config.get("OWA_RT_ISSUED_AT") or "").strip()
    # OWA_REAUTH_FAILS_AT is the RT stamp, not a clock time; this is the
    # wall-clock time of the attempt, so `status` can say when it last failed.
    config["OWA_REAUTH_LAST_AT"] = iso_utc_now()
    # Persist only the counter: `config` was loaded before the capture ran,
    # and saving all of it would put back a refresh token that a concurrent
    # `token` call rotated in the meantime.
    keys = ("OWA_REAUTH_FAILS", "OWA_REAUTH_FAILS_AT", "OWA_REAUTH_LAST_AT")
    save_config({k: config[k] for k in keys})
    return total


def reseed_health(config: dict[str, str]) -> dict[str, object]:
    """Reseed health of one profile, read from the counter reseed keeps.

    Token expiry is not reseed health: a profile whose sidecar session died
    still holds a valid RT for up to 24h after its last good reseed, so
    `status` alone reports it healthy while the hourly agent is already
    failing. This is the other half, for scripts (JSON `reseed` object).

    state: "ok" (capture profile, no failure recorded against the current
    RT), "needs_signin" (1..max-1 consecutive unattended failures; retries
    continue), "backed_off" (>= max: scheduled reseed no longer tries, only
    an interactive `setup` clears it), "unknown" (not a capture profile, so
    there is no counter to read). last_attempt_at is only the last
    *failed* attempt (null for counts recorded before it was stamped);
    last_success_at is the RT issue time, which every successful reseed
    restamps.
    """
    fails = _reauth_fails(config)
    if (config.get("OWA_AUTH_MODE") or "").strip() != "capture":
        state = "unknown"
    elif fails >= _MAX_REAUTH_FAILS:
        state = "backed_off"
    elif fails:
        state = "needs_signin"
    else:
        state = "ok"
    last = (config.get("OWA_REAUTH_LAST_AT") or "").strip() if fails else ""
    return {
        "state": state,
        "fails": fails,
        "max_fails": _MAX_REAUTH_FAILS,
        "last_attempt_at": last or None,
        "last_success_at": (config.get("OWA_RT_ISSUED_AT") or "").strip() or None,
    }


def reseed_health_line(health: dict[str, object]) -> str:
    """Stable one-line form of reseed_health for the human `status` output."""
    state, fails, cap = health["state"], health["fails"], health["max_fails"]
    text = {
        "ok": "ok",
        "needs_signin": f"needs sign-in ({fails}/{cap})",
        "backed_off": f"backed off ({fails}/{cap}, interactive sign-in needed)",
        "unknown": "unknown",
    }[str(state)]
    if health["last_attempt_at"]:
        text += f" last failed {health['last_attempt_at']}"
    return text


def _headless_pinned(config: dict[str, str]) -> bool:
    """Was this profile's capture mode chosen deliberately (dashboard 'h')
    rather than learned by the fallback below?

    A deliberate choice writes the value with an *empty*
    OWA_CAPTURE_HEADLESS_AT; the auto-preference always stamps a real
    time. So an empty stamp means "pinned, never expires", a missing one
    means the pre-stamp legacy write (treated as expired, as before).
    """
    at = config.get("OWA_CAPTURE_HEADLESS_AT")
    if not (config.get("OWA_CAPTURE_HEADLESS") or "").strip():
        return False
    return at is not None and not at.strip()


def _headless_fails(config: dict[str, str]) -> int:
    try:
        return int((config.get("OWA_HEADLESS_FAILS") or "0").strip())
    except ValueError:
        return 0


def _headless_streak_active(config: dict[str, str]) -> bool:
    """Has pinned headless failed often enough, recently enough, that this
    run should skip it? The streak outlives the TTL: once it expires the
    next run tries headless, and a single further failure re-arms it for
    another day, while a success clears it (see _do_reseed_capture)."""
    if _headless_fails(config) < _HEADLESS_FAIL_STREAK:
        return False
    stamp = parse_iso_utc((config.get("OWA_HEADLESS_FAILS_AT") or "").strip())
    if stamp is None:
        return False
    age_hours = (datetime.now(timezone.utc) - stamp).total_seconds() / 3600
    return age_hours <= _HEADLESS_PREF_TTL_HOURS


def _headless_pref(config: dict[str, str]) -> bool:
    """Should this profile's capture run headless?

    Precedence: OWA_CAPTURE_HEADLESS in the environment (ad-hoc override),
    then a pinned per-profile value, then the auto-learned one, then
    headless.

    A pinned headless value is not absolute: a run where headless fails
    still falls back to non-headless (once, and the next run is headless
    again), and _HEADLESS_FAIL_STREAK such runs in a row switch the
    profile to non-headless for a day without touching the pin.

    The dashboard's 'h' key writes a pinned value; this module writes the
    auto-learned one, whenever the non-headless fallback is what succeeded -
    including when headless failed for reasons that have nothing to do with
    the tenant (a cold Edge start that blew the navigation budget, a slow
    /token round-trip).
    Left permanent, one bad hour taxes every future reseed with a browser
    window on the user's screen - which is exactly what happened. So it
    expires: OWA_CAPTURE_HEADLESS_AT stamps when it was written, and once
    that is a day old (or missing, as in configs written before the stamp
    existed) headless gets another try and the key is cleared if it works.
    OWA_CAPTURE_HEADLESS in the environment is the permanent override.
    """
    env = os.environ.get("OWA_CAPTURE_HEADLESS", "").strip()
    if env:
        return env != "0"
    if _headless_pinned(config):
        if (config.get("OWA_CAPTURE_HEADLESS") or "").strip() == "0":
            return False
        return not _headless_streak_active(config)
    if (config.get("OWA_CAPTURE_HEADLESS") or "").strip() != "0":
        return True
    stamp = parse_iso_utc((config.get("OWA_CAPTURE_HEADLESS_AT") or "").strip())
    if stamp is None:
        return True
    age_hours = (datetime.now(timezone.utc) - stamp).total_seconds() / 3600
    return age_hours > _HEADLESS_PREF_TTL_HOURS


def do_reseed(alias: str, *, visual: bool = False) -> int:
    """Run the headless reseed flow for profile <alias>.

    `visual=True` (`reseed --visual`) skips the silent capture and signs
    in through a visible Edge window instead: a live session completes on
    its own, a dead one waits for the user (MFA, a passkey prompt) -
    the attended way out of a back-off.

    Two backends, picked by the profile's OWA_AUTH_MODE:

      * 'capture' - drive Edge headless from Python and intercept the
        /oauth2/v2.0/token response. Used by profiles set up via
        `setup --email` (encrypted MSAL cache, e.g. Okta-federated).

      * (anything else / unset) - shell out to reseed-from-edge.sh
        which scrapes the legacy localStorage MSAL cache. This is
        what every profile that worked before this change still uses.

    Returns 0 on success, non-zero on failure (script exit code or 1).
    EXIT_AUTH (3) means a capture profile's sidecar session is dead and
    only an interactive `setup` will fix it - retrying is pointless.

    A disabled profile (on disk, absent from OWA_PROFILES) is refused here
    rather than only in `resolve_profile`, because the TUI's reseed action
    calls this directly - and a reseed is exactly what pops an Edge sidecar
    window for a profile the user thought was switched off.
    """
    if profile_is_disabled(alias):
        print(
            f"[{alias}] profile is disabled; not reseeding. Enable it in "
            f"`owa-piggy profiles` (space toggles the highlighted profile).",
            file=sys.stderr,
        )
        return 1
    set_active_profile(alias)
    config, _ = load_config()
    provider = (config.get("OWA_PROVIDER", "") or "msal").strip() or "msal"
    if provider in OPAQUE_PROVIDERS:
        # Google/Halo refresh tokens don't expire on Entra's sliding-window/
        # hard-cap schedule, and have no Edge sidecar capture to replay.
        # `token`/`status` already refresh on demand via exchange_fresh.
        print(f"[{alias}] provider={provider}: reseed not applicable, skipping", file=sys.stderr)
        return 0
    auth_mode = (config.get("OWA_AUTH_MODE") or "").strip()
    if auth_mode == "capture":
        return _do_reseed_capture(alias, config, visual=visual)
    if visual:
        # ponytail: the legacy scrape script has no visible mode
        # (OWA_RESEED_HEADLESS=0 is offscreen); add one if a scrape profile needs it.
        print(
            f"[{alias}] --visual applies to capture profiles only; reseeding as usual",
            file=sys.stderr,
        )
    return _do_reseed_scrape(alias)


def _do_reseed_capture(alias: str, config: dict[str, str], *, visual: bool = False) -> int:
    """Network-capture reseed: headless Edge, intercept /token, persist
    the rotated refresh token. No window appears under any condition;
    if the sidecar session has expired we exit non-zero and ask the
    user to re-run `setup --email` interactively."""
    # --visual is an explicit "a human is watching", same as a TTY.
    is_tty = visual or sys.stdin.isatty()
    fails = _reauth_fails(config)
    if not is_tty and fails >= _MAX_REAUTH_FAILS:
        # Backing off before Edge starts: launching it is what fires the
        # push. A TTY run is exempt - there a human can answer it, and
        # the reauth branch below signs in interactively instead.
        email = config.get("OWA_EMAIL", "")
        hint = f" --email {email}" if email else " --email <addr>"
        print(
            f"ERROR: [{alias}] skipped: {fails} consecutive sign-in failures; "
            f"not prompting again unattended.",
            file=sys.stderr,
        )
        print(f"       Run: owa-piggy setup --profile {alias}{hint}", file=sys.stderr)
        return EXIT_AUTH

    # Capture-mode reseed can be reached either through the single-profile
    # CLI path (which already cleared the cache) or via do_reseed_all(),
    # which calls us directly per profile. Clear again here so both call
    # paths guarantee the pre-reseed AT cannot survive the identity change.
    clear_cache()

    # Local import: keeps the CDP/capture machinery off the import path
    # for the legacy reseed users that don't need it.
    from . import capture, signin
    from . import clients as clients_mod

    print(f"[{alias}] reseed via network capture (OWA_AUTH_MODE=capture)", file=sys.stderr)
    # Env override wins so an operator can experiment with a UA without
    # rewriting the profile config; otherwise the persisted per-profile
    # UA (set at `setup --user-agent ...`) is what keeps silent reseed
    # consistent with the original sign-in.
    user_agent = os.environ.get("OWA_USER_AGENT") or config.get("OWA_USER_AGENT") or None
    # A non-FOCI profile (e.g. the Azure DevOps broker) persisted the SPA it
    # was captured against as OWA_CAPTURE_URL. Read it back so the headless
    # reseed navigates to the same client's app and refreshes *its* RT, not
    # OWA's. Env override wins for ad-hoc experimentation; None lets capture
    # fall back to the OWA default for ordinary FOCI profiles.
    capture_url = (
        os.environ.get("OWA_CAPTURE_URL", "").strip()
        or config.get("OWA_CAPTURE_URL", "").strip()
        or None
    )
    headless = _headless_pref(config)
    fell_back = False
    interactive_done: set[str] = set()
    # Filter the capture to the profile's own client: the SPA's start-up
    # burst can carry other clients' tokens, and a DevOps/Teams profile
    # must not end up persisting one of those as its refresh token.
    client_id = (config.get("OWA_CLIENT_ID") or "").strip() or None
    # Opt-in stored password + TOTP (`owa-piggy creds`): a dead session
    # gets signed back in inside the silent capture instead of 'reauth'.
    creds = signin.credentials(config)
    if visual and not (config.get("OWA_EMAIL") or "").strip():
        # Without an email the reauth branch below records an unattended
        # failure - wrong for a run the user is sitting in front of.
        print(
            f"ERROR: [{alias}] --visual needs OWA_EMAIL; run setup --email first", file=sys.stderr
        )
        return 1
    if visual:
        # Straight to the visible sign-in below; nothing silent to try.
        status, captured = "reauth", None
    else:
        status, captured = capture.capture_silent(
            alias,
            headless=headless,
            user_agent=user_agent,
            capture_url=capture_url,
            expected_client_id=client_id,
            credentials=creds,
        )
    # Transient 'error' on the first attempt (CDP hiccup, slow /token
    # round-trip past the timeout, etc.) is the most common cause of
    # hourly cron failures in the refresh.log. One retry recovers nearly
    # all of them. Skip the retry for 'reauth' (user action required) and
    # 'headless_blocked' (handled by the headless->offscreen fallback
    # below) since neither benefits from re-running the same path. A
    # timeout where AAD visibly refused the silent sign-in is one of those
    # two, never 'error': retrying it only fires more MFA pushes.
    if status == "error":
        print(f"[{alias}] capture returned transient error; retrying once...", file=sys.stderr)
        status, captured = capture.capture_silent(
            alias,
            headless=headless,
            user_agent=user_agent,
            capture_url=capture_url,
            expected_client_id=client_id,
            credentials=creds,
        )
    # Whether *headless* is what produced the token, decided here and not at
    # the bottom: everything below can reach 'ok' by another route (offscreen
    # fallback, interactive sign-in), and crediting headless for those is how
    # a profile ends up flapping between the two modes every 24h.
    headless_ok = headless and status == "ok"
    if status == "error" and headless:
        # Two headless attempts timed out - some tenants' Conditional
        # Access never completes the /token round-trip truly headless yet
        # doesn't redirect to login.* either, so we see a timeout instead
        # of 'headless_blocked'. Same cure: offscreen non-headless. Known
        # trade: on a TTY this can leave stale in-flight auth state that
        # trips AAD 500121 if the run then goes interactive (see the
        # headless_blocked-on-TTY comment below); worst case is one
        # failed interactive attempt with a clear error.
        print(
            f"[{alias}] headless capture failed twice; falling back to non-headless (offscreen)...",
            file=sys.stderr,
        )
        status, captured = capture.capture_silent(
            alias,
            headless=False,
            user_agent=user_agent,
            capture_url=capture_url,
            expected_client_id=client_id,
            credentials=creds,
        )
        fell_back = True
    if status == "headless_blocked" and not is_tty:
        # No human present (launchd) - try the offscreen-non-headless
        # silent path before giving up, since we can't fall back to
        # interactive sign-in unattended. capture_silent minimizes that
        # window as soon as CDP is up, so the display stays clean.
        print(
            f"[{alias}] headless Edge never reached the app; retrying non-headless (offscreen)...",
            file=sys.stderr,
        )
        status, captured = capture.capture_silent(
            alias,
            headless=False,
            user_agent=user_agent,
            capture_url=capture_url,
            expected_client_id=client_id,
            credentials=creds,
        )
        fell_back = True
    if status == "reauth" or (status == "headless_blocked" and is_tty):
        # 'headless_blocked' on a TTY skips straight here - the
        # offscreen-silent retry leaves stale in-flight auth state in
        # the user-data-dir which then trips AAD error 500121 when
        # capture_signin reuses the same profile dir.
        email = config.get("OWA_EMAIL", "")
        if email and is_tty:
            why = "--visual" if visual else "sidecar cookies expired"
            print(
                f"[{alias}] {why} - opening Edge for "
                f"interactive sign-in (complete MFA in the window)...",
                file=sys.stderr,
            )
            try:
                captured = capture.capture_signin(
                    alias,
                    email,
                    timeout=300,
                    user_agent=user_agent,
                    capture_url=capture_url,
                    expected_client_id=client_id,
                    on_session=lambda session: interactive_done.update(
                        capture.capture_bound_clients_in_session(alias, session)
                    ),
                )
                status = "ok"
            except (RuntimeError, TimeoutError, ConnectionError, KeyboardInterrupt) as e:
                kind = "cancelled" if isinstance(e, KeyboardInterrupt) else "failed"
                print(f"ERROR: [{alias}] interactive sign-in {kind}: {e}", file=sys.stderr)
                return 1
        else:
            hint = f" --email {email}" if email else " --email <addr>"
            total = _record_reauth_fail(config)
            print(
                f"ERROR: [{alias}] sidecar session expired; interactive sign-in needed. "
                f"({total}/{_MAX_REAUTH_FAILS} before unattended reseed backs off)",
                file=sys.stderr,
            )
            print(f"       Run: owa-piggy setup --profile {alias}{hint}", file=sys.stderr)
            return EXIT_AUTH
    if status != "ok" or not captured:
        if os.environ.get("OWA_CAPTURE_DEBUG"):
            print(f"ERROR: [{alias}] capture-based reseed failed.", file=sys.stderr)
        else:
            print(
                f"ERROR: [{alias}] capture-based reseed failed. "
                f"Set OWA_CAPTURE_DEBUG=1 and re-run for diagnostics.",
                file=sys.stderr,
            )
        return 1

    # Merge captured fields into the existing config (preserves OWA_EMAIL,
    # OWA_CLIENT_ID overrides, etc.) and stamp issuance time so `status`
    # can compute the 24h SPA hard-cap remaining.
    config.update(captured)
    if _headless_pinned(config) and not os.environ.get("OWA_CAPTURE_HEADLESS", "").strip():
        # The pin itself never changes; the streak is what decides whether
        # the next run bothers with headless. Tried and failed where the
        # fallback worked: one more strike. Headless worked: clean slate.
        if fell_back:
            config["OWA_HEADLESS_FAILS"] = str(_headless_fails(config) + 1)
            config["OWA_HEADLESS_FAILS_AT"] = iso_utc_now()
        elif headless_ok and _headless_fails(config):
            config["OWA_HEADLESS_FAILS"] = ""
            config["OWA_HEADLESS_FAILS_AT"] = ""
    if fell_back and not _headless_pinned(config):
        # The non-headless fallback is what worked - remember that per
        # profile so the next reseeds go straight to offscreen mode, but
        # stamp it so the preference expires (see _headless_pref).
        config["OWA_CAPTURE_HEADLESS"] = "0"
        config["OWA_CAPTURE_HEADLESS_AT"] = iso_utc_now()
    elif (
        headless_ok
        and not os.environ.get("OWA_CAPTURE_HEADLESS", "").strip()
        and (config.get("OWA_CAPTURE_HEADLESS") or "").strip() == "0"
    ):
        # An expired preference just proved itself wrong: headless works
        # again. Clear it rather than waiting out another 24h window. Only
        # when the profile's own preference is what we were second-guessing -
        # an OWA_CAPTURE_HEADLESS=1 experiment in the environment must not
        # rewrite the state the next launchd run depends on.
        config["OWA_CAPTURE_HEADLESS"] = "1"
        config["OWA_CAPTURE_HEADLESS_AT"] = ""
    config["OWA_RT_ISSUED_AT"] = iso_utc_now()
    save_config(config)
    print(f"[{alias}] reseeded; new RT persisted to {_config.CONFIG_PATH}", file=sys.stderr)
    # Same identity, other sign-ins: rotate each extra client the profile
    # declares (Teams, an ADO org, ...). Failures there don't fail the
    # reseed - the FOCI token above is what most audiences use.
    # Bound clients already taken in the interactive window are not retried
    # headless: a fresh sidecar cannot finish their sign-in and would only
    # wait out the timeout twice.
    remaining = [
        cid for cid, _ in clients_mod.capture_targets(alias) if cid not in interactive_done
    ]
    if remaining:
        capture.capture_bound_clients(
            alias, user_agent=user_agent, headless=_headless_pref(config), only=remaining
        )
    # Once per profile, after every Edge of this reseed is down - pruning
    # between the main capture and the bound clients would make Teams
    # re-download what the prune just threw away. Never fails the reseed.
    try:
        freed = capture.prune_storage(_config.profile_edge_dir(alias))
    except (OSError, RuntimeError) as e:
        print(f"[{alias}] storage prune skipped: {e}", file=sys.stderr)
    else:
        if freed >= 32 << 20:  # the hourly few-MB junk sweep is not news
            print(f"[{alias}] pruned {freed >> 20} MB of browser storage", file=sys.stderr)
    return 0


def _do_reseed_scrape(alias: str) -> int:
    """Legacy reseed: shell out to scripts/reseed-from-edge.sh.

    The shell script handles its own Edge lifecycle (headless attempt,
    visible-signin fallback for cookie expiry, post-scrape verify). We
    just hand it the per-profile env vars and surface its exit code.
    """
    script = find_reseed_script()
    if not script:
        print(
            "ERROR: reseed-from-edge.sh not found. Searched:\n"
            "    $OWA_RESEED_SCRIPT\n"
            "    <module_dir>/scripts/ (repo checkout)\n"
            "    <sys.prefix>/share/owa-piggy/scripts/ (pipx/pip)\n"
            "    /usr/local/share/owa-piggy/scripts/ (brew intel)\n"
            "    /opt/homebrew/share/owa-piggy/scripts/ (brew apple silicon)\n"
            "  Reinstall, or set OWA_RESEED_SCRIPT=/path/to/reseed-from-edge.sh",
            file=sys.stderr,
        )
        return 1

    env = os.environ.copy()
    env["OWA_PIGGY_PROFILE"] = alias
    env["OWA_PIGGY_EDGE_PROFILE_DIR"] = str(_config.profile_edge_dir(alias))
    # The single shared launchd agent no longer injects a per-profile
    # CDP_PORT (the old per-profile plists did). Derive it here so the
    # sidecar's debug port stays stable and collision-free per profile.
    # An explicit CDP_PORT already in the environment wins (manual runs,
    # debugging).
    env.setdefault("CDP_PORT", str(_profile_cdp_port(alias)))

    try:
        return subprocess.call([str(script)], env=env)
    except OSError as e:
        print(f"ERROR: failed to run {script}: {e}", file=sys.stderr)
        return 1


def do_reseed_all(*, visual: bool = False) -> int:
    """Run the reseed flow for every configured profile, in parallel (see
    `_reseed_parallel`). `visual=True` (`reseed --all --visual`) opens one
    visible Edge window per profile at once.

    Returns the max exit code across profiles so a partial failure is
    still surfaced to scripts (`if owa-piggy reseed --all; then ...`).
    """
    on_disk = list_profiles()
    if not on_disk:
        print("no profiles configured. Run: owa-piggy setup --profile <alias>", file=sys.stderr)
        return 1
    # Honor the registry: if profiles.conf has an OWA_PROFILES list, that's
    # the set of *active* profiles - anything on disk but absent from the
    # list is disabled (no launchd agent, no auto-token-rotation) and
    # should not be reseeded automatically. A missing registry means a
    # legacy install that predates profiles.conf, in which case treat
    # everything on disk as active (matches status's behavior). A present
    # but empty registry means every profile is disabled.
    profiles_conf_exists = profiles_conf_path().exists()
    registered = load_profiles_conf().get("OWA_PROFILES", [])
    if profiles_conf_exists:
        active = [a for a in on_disk if a in registered]
        skipped = [a for a in on_disk if a not in registered]
        for alias in skipped:
            print(f"skipping disabled profile: {alias}", file=sys.stderr)
    else:
        active = on_disk
    if not active:
        print("no active profiles to reseed (registry has no enabled profiles).", file=sys.stderr)
        return 1
    return _reseed_parallel(active, visual=visual)


def do_reseed_scheduled(*, visual: bool = False) -> int:
    """Reseed only the profiles in OWA_SCHEDULED - the set the single
    shared launchd agent rotates hourly (`reseed --scheduled`).

    This is the launchd entry point. It is deliberately narrower than
    do_reseed_all(): a profile can be enabled (reseeded by `--all`,
    visible in `status`) without being scheduled for unattended hourly
    rotation. The on-disk profile set is intersected with OWA_SCHEDULED;
    any scheduled alias whose profile dir has gone missing is skipped
    with a warning rather than aborting the whole run.

    An empty schedule is a valid state (no profile opted in), so this
    returns 0 - the agent fires hourly and a no-op run is not a failure.
    """
    on_disk = set(list_profiles())
    reg = load_profiles_conf()
    scheduled = reg.get("OWA_SCHEDULED", [])
    # Belt and braces: OWA_SCHEDULED is meant to be a subset of OWA_PROFILES,
    # but a registry edited by hand (or written by an older build that left a
    # disabled profile scheduled) must not make the agent wake a disabled
    # profile's Edge sidecar every hour.
    if profiles_conf_path().exists():
        registered = set(reg.get("OWA_PROFILES", []))
        for alias in [a for a in scheduled if a not in registered]:
            print(f"skipping disabled profile: {alias}", file=sys.stderr)
        scheduled = [a for a in scheduled if a in registered]
    aliases = []
    for alias in scheduled:
        if alias in on_disk:
            aliases.append(alias)
        else:
            print(f"skipping scheduled profile with no config on disk: {alias}", file=sys.stderr)
    if not aliases:
        print("no scheduled profiles to reseed (OWA_SCHEDULED is empty).", file=sys.stderr)
        return 0
    return _reseed_sequential(aliases, visual=visual)


def _reseed_cmd(alias: str, visual: bool) -> list[str]:
    """argv for reseeding one profile in a child owa-piggy. A PyInstaller
    build is its own interpreter-less binary, so it re-invokes itself."""
    base = (
        [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "owa_piggy"]
    )
    return base + ["reseed", "--profile", alias] + (["--visual"] if visual else [])


def _run_child(alias: str, visual: bool) -> int:
    """Reseed `alias` in a child process, relaying its output to our stderr
    with every line tagged `[alias]` so interleaved runs stay attributable.
    stdin is inherited, so a TTY parent still gets interactive sign-in."""
    tag = f"[{alias}]"
    try:
        proc = subprocess.Popen(
            _reseed_cmd(alias, visual),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
        )
    except OSError as e:
        print(f"ERROR: {tag} failed to start reseed: {e}", file=sys.stderr)
        return 1
    assert proc.stdout is not None
    for line in proc.stdout:
        sys.stderr.write(line if line.startswith(tag) else f"{tag} {line}")
    return proc.wait()


def _reseed_sequential(aliases: list[str], *, visual: bool = False) -> int:
    """Reseed each alias in turn, in-process. Returns the max exit code so
    a partial failure is still surfaced. Used by do_reseed_scheduled: the
    unattended hourly agent has no one waiting on it, so it keeps to one
    Edge at a time rather than racing several against Keychain and AAD.
    """
    rc = 0
    for i, alias in enumerate(aliases):
        if i:
            print(file=sys.stderr)
        print(f"=== reseed [profile={alias}] ({i + 1}/{len(aliases)}) ===", file=sys.stderr)
        # do_reseed rebinds the active profile itself; re-bind here too so the
        # cache layer is coherent even before do_reseed gets that far.
        set_active_profile(alias)
        rc = max(rc, do_reseed(alias, visual=visual))
    return rc


def _reseed_parallel(aliases: list[str], *, visual: bool = False) -> int:
    """Reseed every alias at once, one child process each. Returns the max
    exit code so a partial failure is still surfaced. Used by
    do_reseed_all (`reseed --all`, hand-run, where wallclock matters).

    Child processes, not threads: the active profile is module-global
    state (`set_active_profile` rebinds CONFIG_PATH, the AT cache follows
    it), so two profiles in one process would write each other's config.
    Each profile owns its Edge user-data-dir, and two profiles that share
    one (a folded alias) queue on `capture._acquire_edge_lock`.
    """
    # ponytail: unbounded fan-out, one Edge per profile; cap the pool if a
    # machine with many profiles starts choking.
    names = ", ".join(aliases)
    print(f"=== reseeding {len(aliases)} profile(s) in parallel: {names} ===", file=sys.stderr)
    with ThreadPoolExecutor(max_workers=len(aliases)) as pool:
        rcs = list(pool.map(lambda a: _run_child(a, visual), aliases))
    print(file=sys.stderr)
    for alias, rc in zip(aliases, rcs, strict=True):
        print(f"=== [{alias}] {'ok' if rc == 0 else f'FAILED (exit {rc})'}", file=sys.stderr)
    return max(rcs)
