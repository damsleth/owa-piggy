"""Argument parsing and dispatch for the `owa-piggy` command.

Subcommand-based: `owa-piggy <command> [options]`. Bare `owa-piggy`
(or `owa-piggy --profile <alias>`, `owa-piggy --audience teams`, etc.)
dispatches to the implicit `token` subcommand so the most common
invocation stays terse.

argparse's subparsers would normally require the subcommand to come
first, but we want top-level options to flow into the `token` command
for the bareform case. We handle that by detecting whether argv begins
with a known subcommand and injecting `token` explicitly when it does
not. The subsequent argparse pass sees a consistent shape either way.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from typing import Any

from . import __version__, clients, remote
from . import schema as schema_mod
from .cache import (
    clear_cache,
    get_cached_exp,
    get_cached_token,
    store_token,
)
from .config import (
    OPAQUE_PROVIDERS,
    classify_profile_type,
    list_profiles,
    load_config,
    load_profiles_conf,
    profile_config_path,
    profile_edge_dir,
    profile_is_disabled,
    resolve_profile,
    save_config,
    set_active_profile,
    validate_alias,
)
from .conventions import EXIT_AUTH, EXIT_TRANSIENT, EXIT_USER_ERROR, action_envelope, emit_action
from .jwt import decode_jwt, decode_jwt_segment, token_minutes_remaining
from .oauth import CLIENT_ID
from .profiles import create_profile, delete_profile, set_default_profile
from .push import MODES, canonical_mode, push_profiles
from .reseed import do_reseed, do_reseed_all, do_reseed_scheduled
from .scopes import (
    KNOWN_AUDIENCE_TEMPLATES,
    KNOWN_AUDIENCES,
    _resolve_sharepoint_tenant,
    resolve_audience,
    templated_audience_name,
)
from .setup import companion_install_cmd, offer_companions
from .sharepoint import derive_sharepoint_tenant
from .signin import PASSWORD_KEY, TOTP_KEY, credentials, parse_otpauth
from .status import do_debug, do_status, do_status_all, status_all_report, status_report
from .token_flow import exchange_fresh

_EPILOG = """\
one-time setup (two paths):

  A. Network-capture (required for Okta-federated / encrypted-MSAL tenants):
       owa-piggy setup --profile <alias> --email <addr>
     Edge opens, you sign in normally (password, Okta Verify push, MFA -
     whatever the tenant requires). owa-piggy captures the refresh token
     off the /oauth2/v2.0/token response and closes the browser.

  B. Manual paste (legacy MSAL cache, plaintext localStorage):
     1. Open https://outlook.cloud.microsoft in Microsoft Edge
        (plain Chromium stores a session-bound token AAD rejects)
     2. Open DevTools (F12) > Console
     3. Paste this snippet:
          const find = s => Object.keys(localStorage).find(k => k.includes(s))
          const parse = s => JSON.parse(localStorage[find(s)])
          const rt = parse('|refreshtoken|'), it = parse('|idtoken|')
          if (!rt.secret) console.warn('WARN: non-MSAL shape.')
          const tid = it.realm || find('|idtoken|').split('|')[5]
          console.log(`OWA_REFRESH_TOKEN=${rt.secret || rt.data}\\nOWA_TENANT_ID=${tid}`)
     4. Run: owa-piggy setup --profile <alias>
        (or: pbpaste | owa-piggy setup --profile <alias>)
     If the snippet warns "non-MSAL shape" the tenant has encrypted cache;
     use path A instead.

examples:
  owa-piggy                                        # raw access token to stdout
  owa-piggy --profile work                         # token for the 'work' profile
  OWA_PROFILE=work owa-piggy                       # same, via env
  owa-piggy --audience teams                       # Teams audience
  owa-piggy --scope 'https://graph.microsoft.com/.default'
  owa-piggy token --json | jq .scope               # full response
  eval $(owa-piggy token --env)                    # export into shell
  owa-piggy decode                                 # JWT header + payload
  owa-piggy remaining                              # 73min
  owa-piggy status                                 # all profiles, ISO8601 health
  owa-piggy status --profile work                  # one profile
  owa-piggy debug                                  # full diagnostics
  owa-piggy reseed --profile work                  # recover from 24h hard-expiry
  owa-piggy reseed --profile work --visual         # same, in a visible Edge window
  owa-piggy creds --profile work --op-item "work m365"  # store password+TOTP for unattended sign-in
  owa-piggy mode --profile work vps                # let this profile's token be pushed to the VPS
  owa-piggy push --all --dry-run                   # preview the copy to remote runners
  owa-piggy reseed --all                           # reseed every configured profile, in parallel
  owa-piggy reseed --all --visual                  # same, one visible Edge window per profile
  owa-piggy reseed --scheduled                      # reseed only OWA_SCHEDULED (launchd uses this)
  owa-piggy edge --profile work                    # open Edge with the profile's sidecar session
  owa-piggy setup --profile new                    # paste-flow setup
  owa-piggy setup --profile new --email me@x.org   # network-capture setup (Okta etc.)
  pbpaste | owa-piggy setup --profile new          # pipe token from clipboard
  owa-piggy profiles                               # TTY: interactive dashboard (same as `tui`)
  owa-piggy profiles list                          # non-interactive list (alias of bare)
  owa-piggy profiles list --json                   # machine-readable list
  owa-piggy profiles new work                      # alias of `setup --profile work`
  owa-piggy profiles new work --email me@x.org     # network-capture setup (Okta etc.)
  owa-piggy profiles set-default work              # change the default pointer
  owa-piggy profiles delete personal               # remove a profile
  owa-piggy audiences                              # list all audiences

machine surface (uniform across the owa suite):
  owa-piggy schema [<command>]                     # JSON command schema
  owa-piggy --help --json                          # the same schema
  owa-piggy --agent <cmd>                          # wrap JSON stdout in an envelope
  owa-piggy --err-json <cmd>                       # structured JSON errors on stderr
  owa-piggy --doctor [--json] [--fix]              # health doctor; --fix repairs config permissions

notes:
  - Default audience is Microsoft Graph (superset of Outlook REST plus
    OneDrive, Teams, SharePoint, directory). Set OWA_DEFAULT_AUDIENCE to
    change it persistently; --audience still wins per call.
  - Refresh tokens have TWO expiry rules:
      * 24h sliding window (rotates on every use)
      * 24h absolute hard-cap from original sign-in (AADSTS700084)
    The launchd agent handles the first; `owa-piggy reseed` handles the second.
  - Rotated refresh token is saved automatically after each exchange.
  - OWA is a FOCI client, so the token works across Microsoft first-party APIs.

config:
  ~/.config/owa-piggy/
    profiles.conf                 OWA_DEFAULT_PROFILE + OWA_PROFILES
    profiles/<alias>/config       per-profile KV (OWA_REFRESH_TOKEN, ...)

  Env vars take precedence over the config file. OWA_PROFILE selects
  which profile to load.
"""


def _add_common_options(p: argparse.ArgumentParser, *, audience_scope: bool = True) -> None:
    """Attach the shared options a command accepts.

    Every command that touches a profile gets --profile. Commands that
    mint or probe a token additionally get --audience and --scope.
    --audience is validated by resolve_audience() at resolve time (not
    argparse `choices=`) so typos still error loudly for MSAL profiles,
    while a google-provider profile - which has no audience concept,
    scope is fixed at consent time - can pass any string here and have
    it ignored rather than rejected before we even know the provider.
    """
    p.add_argument(
        "--profile",
        metavar="<alias>",
        default=None,
        help="target a specific profile (also honored via OWA_PROFILE)",
    )
    if audience_scope:
        p.add_argument("--no-cache", action="store_true", help="force a fresh token exchange")
        p.add_argument(
            "--audience",
            metavar="<name>",
            default=None,
            help="named FOCI audience (see `owa-piggy audiences`); "
            "ignored for google-provider profiles",
        )
        p.add_argument(
            "--scope",
            metavar="<scope>",
            default=None,
            help="override scope explicitly (takes precedence)",
        )
        p.add_argument(
            "--sharepoint-tenant",
            metavar="<name>",
            default=None,
            dest="sharepoint_tenant",
            help="SharePoint tenant name (e.g. contoso365) for "
            "the templated `sharepoint` audience; overrides "
            "OWA_SHAREPOINT_TENANT",
        )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="owa-piggy",
        description=f"owa-piggy {__version__} - exchange OWA's browser-stored "
        f"refresh token for an Outlook/Graph access token, no "
        f"Azure AD app registration required.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=_EPILOG,
    )
    parser.add_argument("--version", "-v", action="version", version=f"owa-piggy {__version__}")

    sub = parser.add_subparsers(dest="command", metavar="<command>")

    p_token = sub.add_parser("token", help="print access token (default when no command given)")
    _add_common_options(p_token)
    p_token.add_argument("--json", action="store_true", help="print full token response as JSON")
    p_token.add_argument(
        "--env", action="store_true", help="print ACCESS_TOKEN= and EXPIRES_IN= lines"
    )

    p_status = sub.add_parser(
        "status", help="compact ISO8601 health summary (all profiles if --profile omitted)"
    )
    _add_common_options(p_status)
    p_status.add_argument(
        "--json", action="store_true", help="print token health as JSON without token values"
    )
    p_status.add_argument(
        "--verbose", "-v", action="store_true", help="include audience and scopes lines"
    )

    p_debug = sub.add_parser("debug", help="dump full setup diagnostics for one profile")
    _add_common_options(p_debug)

    p_decode = sub.add_parser(
        "decode", help="print the JWT header and payload of the current access token"
    )
    _add_common_options(p_decode)

    p_remaining = sub.add_parser(
        "remaining", help="print minutes remaining on the current access token"
    )
    _add_common_options(p_remaining)

    p_setup = sub.add_parser(
        "setup", help="interactive first-time setup; creates the profile if new"
    )
    _add_common_options(p_setup, audience_scope=False)
    # --email switches setup to the network-capture path: launches Edge
    # visibly, lets the user sign in, and intercepts the /token response.
    # Required for tenants whose MSAL.js encrypts the localStorage cache
    # (Okta-federated, recent-MSAL SPAs) - the legacy paste flow returns
    # an AES-GCM envelope rather than a usable refresh token there.
    p_setup.add_argument(
        "--email",
        metavar="<addr>",
        default=None,
        help="use Edge network-capture flow (required for "
        "encrypted-MSAL/Okta tenants); validates "
        "captured token belongs to this account",
    )
    p_setup.add_argument(
        "--mode",
        choices=MODES,
        default=None,
        help="after a successful setup, also set the profile's OWA_MODE (see `mode`)",
    )
    p_setup.add_argument(
        "--from-trau",
        metavar="<url>",
        default=None,
        dest="from_trau",
        help="seed from a tailnet-side trau appliance "
        "(e.g. http://100.x.y.z:8765). Pulls the "
        "freshest FOCI RT from its store. Honors "
        "OWA_TRAU_URL as a default. Mutually "
        "exclusive with --email.",
    )
    p_setup.add_argument(
        "--trau-tenant",
        metavar="<tid>",
        default=None,
        dest="trau_tenant",
        help="filter trau RTs by AAD tenant id GUID; "
        "use when multiple tenants are present in "
        "the trau store",
    )
    p_setup.add_argument(
        "--trau-sub",
        metavar="<oid>",
        default=None,
        dest="trau_sub",
        help="filter trau RTs by AAD user object id; "
        "narrower than --trau-tenant for shared "
        "tenants",
    )
    p_setup.add_argument(
        "--user-agent",
        metavar="<ua>",
        default=None,
        dest="user_agent",
        help="spoof the Edge sidecar User-Agent at sign-in "
        "(e.g. iOS Teams UA to bypass tenant CA that "
        "gates on platform). Persisted as "
        "OWA_USER_AGENT and reused on every reseed.",
    )
    p_setup.add_argument(
        "--sharepoint-tenant",
        metavar="<name>",
        default=None,
        dest="sharepoint_tenant",
        help="SharePoint tenant name (e.g. contoso365) to "
        "persist as OWA_SHAREPOINT_TENANT, enabling "
        "`--audience sharepoint` on this profile",
    )
    p_setup.add_argument(
        "--with-client",
        metavar="<name[=url]>",
        default=None,
        dest="with_client",
        action="append",
        help="also sign in to another SPA under this same "
        "identity and keep its client-bound refresh "
        "token alongside the OWA one: `teams` (default "
        "URL) or `devops=https://dev.azure.com/<org>/"
        "<proj>/_workitems`. Repeatable. Recorded on the "
        "profile, so every later reseed rotates it too.",
    )
    p_setup.add_argument(
        "--google",
        action="store_true",
        help="seed this profile via Google OAuth consent "
        "(a real app registration you own, not a "
        "piggybacked client - opens a browser once). "
        "Mutually exclusive with --email/--from-trau.",
    )
    p_setup.add_argument(
        "--google-client-id",
        metavar="<id>",
        default=None,
        dest="google_client_id",
        help="Google OAuth client id (Desktop app type). "
        "Honors GOOGLE_OAUTH_CLIENT_ID as a default.",
    )
    p_setup.add_argument(
        "--google-client-secret",
        metavar="<secret>",
        default=None,
        dest="google_client_secret",
        help="Google OAuth client secret. Honors GOOGLE_OAUTH_CLIENT_SECRET as a default.",
    )
    p_setup.add_argument(
        "--json",
        action="store_true",
        help="(rejected) setup is interactive; use status --json instead",
    )

    p_reseed = sub.add_parser(
        "reseed", help="fetch a fresh refresh token headlessly from the Edge sidecar"
    )
    _add_common_options(p_reseed, audience_scope=False)
    p_reseed.add_argument(
        "--all",
        action="store_true",
        dest="all_profiles",
        help="reseed every configured profile sequentially",
    )
    p_reseed.add_argument(
        "--scheduled",
        action="store_true",
        dest="scheduled_profiles",
        help="reseed only profiles in OWA_SCHEDULED (the set "
        "the shared launchd agent rotates); used by the "
        "launchd agent itself",
    )
    p_reseed.add_argument(
        "--visual",
        action="store_true",
        help="reseed in a visible Edge window (sign in / approve MFA or a "
        "passkey there) instead of headlessly; with --all, one window per profile",
    )
    p_reseed.add_argument("--json", action="store_true", help="emit action envelope on stdout")

    from .storage_state import https_url

    p_storage = sub.add_parser(
        "storage-state", help="export sidecar cookies as Playwright storageState JSON"
    )
    _add_common_options(p_storage, audience_scope=False)
    p_storage.add_argument(
        "--url",
        action="append",
        required=True,
        type=https_url,
        metavar="<https-url>",
        help="visit an HTTPS URL before exporting cookies (repeatable)",
    )

    p_creds = sub.add_parser(
        "creds",
        help="store (or clear) a password + TOTP secret so unattended reseed "
        "can sign in when the sidecar session dies",
    )
    _add_common_options(p_creds, audience_scope=False)
    p_creds.add_argument(
        "--op-item",
        metavar="ITEM",
        help="1Password item (name or id) to copy the password and "
        "one-time password from, via the `op` CLI",
    )
    p_creds.add_argument("--clear", action="store_true", help="forget the stored credentials")

    p_mode = sub.add_parser(
        "mode",
        help="show or set where a profile's token may be copied: client (default), vps, cf, vps,cf",
    )
    _add_common_options(p_mode, audience_scope=False)
    p_mode.add_argument(
        "value", nargs="?", choices=MODES, default=None, help="new mode; omit to print it"
    )

    p_push = sub.add_parser(
        "push",
        help="copy refresh tokens of non-client profiles to their remote runners (vps, cf)",
    )
    _add_common_options(p_push, audience_scope=False)
    p_push.add_argument(
        "--all",
        action="store_true",
        dest="all_profiles",
        help="every profile with a non-client mode",
    )
    p_push.add_argument(
        "--dry-run", action="store_true", help="show profile, target and sizes; send nothing"
    )

    p_serve = sub.add_parser(
        "serve",
        help="run the tailnet hub: hand access tokens to devices that set OWA_REMOTE",
    )
    p_serve.add_argument(
        "--bind",
        metavar="<address>",
        default=None,
        help="address to listen on, e.g. this host's tailnet address "
        "(default: OWA_SERVE_BIND, else 127.0.0.1)",
    )
    p_serve.add_argument(
        "--port",
        metavar="<port>",
        type=int,
        default=None,
        help="port to listen on (default: OWA_SERVE_PORT, else 8377)",
    )
    p_serve.add_argument(
        "--profiles",
        metavar="<alias,alias>",
        default=None,
        help="profiles to serve (default: OWA_SERVE_PROFILES); nothing is served unless named",
    )

    p_edge = sub.add_parser(
        "edge", help="open a normal Edge window using a profile's sidecar session"
    )
    _add_common_options(p_edge, audience_scope=False)

    p_tui = sub.add_parser("tui", help="interactive token-health dashboard (profiles + freshness)")
    _add_common_options(p_tui)

    sub.add_parser("audiences", help="list all audiences")

    sub.add_parser(
        "install-owa-tools", help="install the companion owa-tools suite (brew, pipx or uv)"
    )

    p_version = sub.add_parser("version", help="print version information")
    p_version.add_argument("--json", action="store_true", help="print version information as JSON")

    p_clients = sub.add_parser(
        "clients",
        help="list / add / remove the other services a profile signs in to",
    )
    p_clients.add_argument(
        "--profile", metavar="<alias>", default=None, help="target a specific profile"
    )
    p_clients.add_argument("--json", action="store_true", help="print clients as JSON")
    clients_sub = p_clients.add_subparsers(dest="clients_command", metavar="<subcommand>")
    # The subcommands accept --profile too, on either side of the verb. A
    # child default of None would overwrite the parent's value (argparse
    # merges subparser defaults last), so `clients --profile work remove
    # teams` hit the default profile; SUPPRESS leaves the parent's alone.
    child_profile: dict[str, Any] = {
        "metavar": "<alias>",
        "default": argparse.SUPPRESS,
        "help": "target a specific profile",
    }

    p_cl_add = clients_sub.add_parser("add", help="sign in to another service under this identity")
    p_cl_add.add_argument(
        "name",
        metavar="<name[=org-or-url]>",
        help="pim, teams, or devops=<org name or full URL>",
    )
    p_cl_add.add_argument("--profile", **child_profile)
    p_cl_add.add_argument(
        "--browser", action="store_true", help="PIM: interactive browser sign-in with PKCE"
    )

    for verb, what in (("enable", "use"), ("disable", "stop using (keeps its token)")):
        p_cl_tg = clients_sub.add_parser(verb, help=f"{what} a service on this profile")
        p_cl_tg.add_argument(
            "name", metavar="<name>", help="teams, devops, halo, ... or a client id"
        )
        p_cl_tg.add_argument("--profile", **child_profile)

    p_cl_rm = clients_sub.add_parser("remove", help="forget a service and its token")
    p_cl_rm.add_argument("name", metavar="<name>", help="teams, devops, or a client id")
    p_cl_rm.add_argument("--profile", **child_profile)

    p_profiles = sub.add_parser("profiles", help="list / manage profiles")
    p_profiles.add_argument("--json", action="store_true", help="print profiles as JSON")
    profiles_sub = p_profiles.add_subparsers(dest="profiles_command", metavar="<subcommand>")

    p_list = profiles_sub.add_parser(
        "list", help="list profiles (non-interactive alias of bare `profiles`)"
    )
    # Distinct dest so the subparser flag doesn't clobber the parent
    # `profiles --json` (argparse default-merge behavior). _cmd_profiles
    # ORs the two so both spellings yield JSON.
    p_list.add_argument(
        "--json", action="store_true", dest="profiles_list_json", help="print profiles as JSON"
    )

    p_sd = profiles_sub.add_parser("set-default", help="make <alias> the default profile")
    p_sd.add_argument("alias", metavar="<alias>")
    p_sd.add_argument("--json", action="store_true", help="emit action envelope on stdout")

    p_new = profiles_sub.add_parser(
        "new", help="create a new profile (alias of `setup --profile <alias>`)"
    )
    p_new.add_argument("alias", metavar="<alias>")
    p_new.add_argument(
        "--email",
        metavar="<addr>",
        default=None,
        help="use Edge network-capture flow (required for "
        "encrypted-MSAL/Okta tenants); validates "
        "captured token belongs to this account",
    )
    p_new.add_argument(
        "--sharepoint-tenant",
        metavar="<name>",
        default=None,
        dest="sharepoint_tenant",
        help="SharePoint tenant name (e.g. contoso365) to "
        "persist as OWA_SHAREPOINT_TENANT, enabling "
        "`--audience sharepoint` on this profile",
    )

    p_del = profiles_sub.add_parser("delete", help="remove a profile config + Edge sidecar dir")
    p_del.add_argument("alias", metavar="<alias>")
    p_del.add_argument(
        "--force", action="store_true", help="allow deleting the profile currently marked default"
    )
    p_del.add_argument(
        "--yes",
        action="store_true",
        help="skip TTY confirmation (required when stdin is not a TTY)",
    )
    p_del.add_argument("--json", action="store_true", help="emit action envelope on stdout")

    p_sched = profiles_sub.add_parser(
        "schedule", help="add <alias> to the shared launchd reseed schedule"
    )
    p_sched.add_argument("alias", metavar="<alias>")
    p_sched.add_argument("--json", action="store_true", help="emit action envelope on stdout")

    p_unsched = profiles_sub.add_parser(
        "unschedule", help="remove <alias> from the shared launchd reseed schedule"
    )
    p_unsched.add_argument("alias", metavar="<alias>")
    p_unsched.add_argument("--json", action="store_true", help="emit action envelope on stdout")

    return parser


def _inject_default_command(argv: list[str]) -> list[str]:
    """Prepend `token` to argv when the user invoked owa-piggy without
    naming a subcommand - either bare (`owa-piggy`) or with only
    options (`owa-piggy --profile work`). `--help` and `--version` are
    passed through untouched so argparse handles them at the root. A
    bare `help` word is rewritten to `--help` so it reads as a verb
    (mirrors the `version` subcommand / `--version` flag pairing);
    `help <cmd>` becomes `<cmd> --help` (git-style routing) so the
    per-subcommand help is reachable without remembering the flag
    spelling. An unknown help topic falls back to root `--help`.
    """
    if not argv:
        return ["token"]
    head = argv[0]
    if head == "help":
        rest = list(argv[1:])
        if rest and rest[0] in _DISPATCH:
            return rest + ["--help"]
        return ["--help"]
    # _DISPATCH is defined further down; it is looked up at call time.
    if head in _DISPATCH:
        return list(argv)
    if head in ("-h", "--help", "--version", "-v"):
        return list(argv)
    return ["token"] + list(argv)


def _resolve_and_activate(
    args: argparse.Namespace, *, allow_missing: bool = False, allow_disabled: bool = False
) -> tuple[str, int]:
    """Resolve args.profile into a concrete alias and activate it.

    Returns (alias, exit_code). exit_code is 0 on success, non-zero on
    failure (the caller should return it; the error is already printed).
    """
    alias, err = resolve_profile(
        args.profile, allow_missing=allow_missing, allow_disabled=allow_disabled
    )
    if err:
        print(f"ERROR: {err}", file=sys.stderr)
        return "", 1
    set_active_profile(alias)
    # A folded alias is a pointer, not a profile: its token now lives in the
    # parent's clients.json (profiles folded by an earlier release), so
    # `--profile nc-ado` has to land on `nc` and let audience routing pick
    # the ADO client from there.
    config, _ = load_config()
    parent = (config.get("OWA_FOLDED_INTO", "") or "").strip()
    if parent and parent != alias:
        # Gate the parent too: the pointer must not reach a profile the
        # user switched off (see "Disabled profiles are inert").
        alias, err = resolve_profile(parent, allow_disabled=allow_disabled)
        if err:
            print(f"ERROR: {err}", file=sys.stderr)
            return "", 1
        set_active_profile(alias)
    return alias, 0


# --- Command handlers ------------------------------------------------------


def _cmd_token(args: argparse.Namespace) -> int:
    return _mint_and_emit(args, mode="raw")


def _cmd_decode(args: argparse.Namespace) -> int:
    return _mint_and_emit(args, mode="decode")


def _cmd_remaining(args: argparse.Namespace) -> int:
    return _mint_and_emit(args, mode="remaining")


def _mint_and_emit(args: argparse.Namespace, *, mode: str) -> int:
    """Shared token-mint path for token/decode/remaining.

    `mode` is one of 'raw', 'decode', 'remaining', or (token-only)
    'json'/'env'; the latter two are taken from args.json/args.env so
    the caller doesn't have to translate. Every mode goes through the
    same cache short-circuit + exchange + rotate-persist plumbing.
    """
    if mode == "raw":
        if getattr(args, "json", False):
            mode = "json"
        elif getattr(args, "env", False):
            mode = "env"

    if remote.base_url():
        # Remote mode: the hub mints. --no-cache and --sharepoint-tenant are
        # not sent; the hub's cache and its own tenant lookup apply.
        rc, result = remote.fetch(
            "/v1/token",
            {
                "audience": args.audience,
                "scope": args.scope,
                "profile": args.profile or os.environ.get("OWA_PROFILE", "").strip(),
            },
            timeout=remote.TOKEN_TIMEOUT,
        )
        if rc:
            return rc
        access = result.get("access_token") if isinstance(result, dict) else None
        if not access:
            print("ERROR: owa-piggy hub returned no access_token", file=sys.stderr)
            return 1
        return _emit(access, mode, full_response=result)

    alias, rc = _resolve_and_activate(args)
    if rc:
        return rc

    config, persist = load_config()
    provider = (config.get("OWA_PROVIDER", "") or "msal").strip() or "msal"
    token_sink: Callable[[str], None] | None = None
    if args.audience == "halo" and provider not in OPAQUE_PROVIDERS:
        # Halo as a service on an AAD profile: its refresh token lives in
        # clients.json (captured from the sidecar's cookie), and from here on
        # the exchange, cache and `host` envelope are the Halo provider's.
        halo = clients.load_clients(alias).get(clients.HALO_KEY) or {}
        if not halo.get("refresh_token"):
            print(
                f"ERROR: profile {alias!r} has no Halo sign-in. Run: "
                f"owa-piggy clients add halo=https://<tenant>.haloitsm.com --profile {alias}",
                file=sys.stderr,
            )
            return 1
        config = clients.overlay_halo(config, halo)
        provider = "halo"

        def token_sink(new_rt: str, _entry: dict[str, str] = halo) -> None:
            clients.save_client(
                alias, clients.HALO_KEY, refresh_token=new_rt, capture_url=_entry.get("capture_url")
            )

    tenant_id = config.get("OWA_TENANT_ID", "").strip()
    client_id = config.get("OWA_CLIENT_ID", CLIENT_ID).strip()

    if provider in OPAQUE_PROVIDERS:
        # Google and Halo have no audience concept - the exchange in
        # token_flow.exchange_fresh ignores scope entirely for these
        # providers, so there's nothing to resolve or validate here.
        scope, err = "", ""
    else:
        profile_default = config.get("OWA_DEFAULT_AUDIENCE", "").strip()
        sp_flag = getattr(args, "sharepoint_tenant", None)
        sp_cfg = config.get("OWA_SHAREPOINT_TENANT", "").strip()

        # Auto-derive the SharePoint tenant on first use so --sharepoint-tenant
        # is never required: if a templated audience is selected and no tenant
        # is available from flag/env/config, mint a Graph token and read it from
        # /sites/root, persisting it to the profile for next time.
        if templated_audience_name(
            args.audience, args.scope, profile_default
        ) and not _resolve_sharepoint_tenant(sp_flag, sp_cfg):
            derived, derive_err = derive_sharepoint_tenant(config, persist=persist)
            if derived:
                sp_flag = derived
                if persist:
                    print(
                        f"NOTE: derived SharePoint tenant {derived!r} via Graph; "
                        f"saved as OWA_SHAREPOINT_TENANT.",
                        file=sys.stderr,
                    )
            else:
                print(f"WARNING: {derive_err}", file=sys.stderr)
                # Fall through: resolve_audience emits the actionable
                # needs-a-tenant error below.

        scope, err = resolve_audience(
            args.audience,
            args.scope,
            profile_default=profile_default,
            sharepoint_tenant=sp_flag,
            profile_sharepoint_tenant=sp_cfg,
            client_id=client_id,
        )
    if err:
        print(f"ERROR: {err}", file=sys.stderr)
        return 1

    # Bound-client routing. Some endpoints authorize on the token's appid,
    # not its scopes (teams authsvc answers only the Teams web app; the
    # Azure DevOps app sits behind a preauth wall), so a profile can hold
    # extra client-bound refresh tokens beside its FOCI one. If this
    # audience belongs to a client the profile has, mint under that client:
    # same user, same sidecar session, different minting app.
    bound_id, bound_entry = clients.select_for_scope(alias, scope)
    if bound_id == clients.PIM_CLIENT_ID and not (bound_entry or {}).get("refresh_token"):
        print(
            f"ERROR: PIM needs its own sign-in: owa-piggy clients add pim --profile {alias}",
            file=sys.stderr,
        )
        return 1
    if bound_id and bound_entry is not None:
        entry = bound_entry
        config = clients.overlay_config(config, bound_id, entry)
        client_id = bound_id

        # Rotation belongs in clients.json, not the profile config - the
        # FOCI token there is a different token for a different client.
        # Keep the issue stamp: rotation does not extend an SPA token's 24h
        # lifetime (same rule as OWA_RT_ISSUED_AT), and the dashboard reads
        # the stamp to flag a client whose reseed has stopped working.
        def token_sink(new_rt: str, _bound_id: str = bound_id) -> None:
            clients.save_client(
                alias,
                _bound_id,
                refresh_token=new_rt,
                origin=entry.get("origin"),
                capture_url=entry.get("capture_url"),
                rt_issued_at=entry.get("rt_issued_at"),
            )

    # Access-token cache short-circuit. Modes that only need the AT (or
    # something derivable from it locally) can be served from the
    # per-profile cache without round-tripping AAD - this matters when
    # callers shell out to `owa-piggy` in tight loops and would otherwise
    # risk 429s.
    #
    # json is served from cache too: a cache hit synthesizes the envelope
    # from the cached AT + exp and therefore carries no refresh_token.
    # That was the old reason for bypassing the cache here, but no
    # consumer wants that field - owa-tools strips it on arrival and
    # teaminal's notes call it a leak - and paying an AAD round-trip per
    # call to emit it made every `owa-teams`-style fan-out ~10x slower
    # (0.03s -> 0.31s a call) while burning quota the cache exists to save.
    # Other bypass paths (status, debug, reseed) return earlier in main()
    # and never reach here.
    #
    # Cache key is (tenant, client, scope) AND scoped per-profile via
    # a separate cache.json under each profile dir, so switching profiles
    # or tenants naturally misses the old entries.
    # A Halo token is only usable against its own tenant, so tell the
    # consumer where: OWA_TENANT_ID holds the Halo host for that provider.
    emit_extra = {"host": tenant_id} if provider == "halo" else None
    # An exported OWA_REFRESH_TOKEN may belong to another account than the
    # one this profile's cache holds tokens for: keep it out of the cache
    # both ways. A bound-client overlay is a plain dict (no env_keys), so
    # its disk-sourced token still caches.
    env_rt = "OWA_REFRESH_TOKEN" in getattr(config, "env_keys", ())
    # Google profiles have no tenant; their tokens are stored under the
    # empty-tenant key, so look them up there too.
    if (tenant_id or provider == "google") and not env_rt and not getattr(args, "no_cache", False):
        cached_at = get_cached_token(tenant_id, client_id, scope)
        if cached_at:
            return _emit(
                cached_at,
                mode,
                cache_hit_exp=get_cached_exp(tenant_id, client_id, scope),
                scope=scope,
                extra=emit_extra,
            )

    # exchange_fresh handles config-field extraction, FOCI shape check,
    # stderr capture, AAD-error detection, and rotated-RT persistence.
    # We replay the captured stderr immediately so the user-facing
    # 'ERROR: AADSTS...' line still reaches the terminal verbatim.
    result, info = exchange_fresh(
        config, scope, persist=persist, capture_stderr=True, token_sink=token_sink
    )
    if info["stderr_text"]:
        sys.stderr.write(info["stderr_text"])
        sys.stderr.flush()

    if not info["rt_present"]:
        print(
            f"ERROR: OWA_REFRESH_TOKEN not set for profile {alias!r}. "
            f"Run: owa-piggy setup --profile {alias}",
            file=sys.stderr,
        )
        return 1
    if info["rt_present"] and not info["rt_shape_ok"]:
        # Real FOCI refresh tokens are "{version}.{base64url payload}"
        # with version 0 or 1. Plain Chromium browsers store a session-
        # bound opaque token at MSAL's cache location that AAD rejects
        # as malformed; fail fast with an actionable message instead of
        # letting AADSTS9002313 confuse the user.
        print(
            "ERROR: OWA_REFRESH_TOKEN does not look like an AAD FOCI refresh "
            'token (expected "1.AQ..." or "0.AQ..."). Plain Chromium browsers '
            "store a session-bound token that AAD will not accept. Reseed "
            "from Microsoft Edge via `owa-piggy setup`.",
            file=sys.stderr,
        )
        return 1
    if not info["tid_present"]:
        print(
            f"ERROR: OWA_TENANT_ID not set for profile {alias!r}. "
            f"Run: owa-piggy setup --profile {alias}",
            file=sys.stderr,
        )
        return 1

    # AADSTS70043 (7-day Conditional Access sign-in-frequency cap) and
    # AADSTS700084 (24h SPA hard-cap) are both unrecoverable without a
    # fresh RT off the wire - but we can fetch one ourselves via
    # do_reseed without surfacing the AAD error to the consumer (owa-cal,
    # owa-mail, ...). One auto-reseed + retry per call. If reseed itself
    # fails (sidecar session also dead, capture timeout, etc.) we fall
    # through to the original error so the user still sees the underlying
    # cause instead of a generic 'reseed failed'.
    #
    # Set OWA_AUTO_RESEED=0 to disable - useful for scripts that want the
    # raw AAD error and the original ~instant failure path, or for
    # debugging the reseed plumbing itself.
    auto_reseed = os.environ.get("OWA_AUTO_RESEED", "1").strip() != "0"
    if not result and bound_id == clients.PIM_CLIENT_ID:
        print(f"hint: sign in again: owa-piggy clients add pim --profile {alias}", file=sys.stderr)
    if not result and info["aad_error"] and auto_reseed and bound_id != clients.PIM_CLIENT_ID:
        print(
            f"[{alias}] {info['aad_error']}: refresh token expired; auto-reseeding...",
            file=sys.stderr,
        )
        rc = do_reseed(alias)
        if rc == EXIT_AUTH:
            # Only a human signing in fixes this. A distinct code lets a
            # caller (yaams) drop the profile for the run instead of
            # retrying every endpoint into another Edge launch each.
            return EXIT_AUTH
        if rc == 0:
            config, persist = load_config()
            # Reload dropped the bound-client overlay; reapply it (reseed
            # rotated that client's token too, so re-read the entry; the
            # sink's closure reads `entry`, so it keeps the new stamp).
            if bound_id and bound_entry is not None:
                entry = clients.load_clients(alias).get(bound_id, bound_entry)
                config = clients.overlay_config(config, bound_id, entry)
            result, info = exchange_fresh(
                config, scope, persist=persist, capture_stderr=True, token_sink=token_sink
            )
            if info["stderr_text"]:
                sys.stderr.write(info["stderr_text"])
                sys.stderr.flush()
    if not result:
        return 1

    access_token = result.get("access_token")
    if not access_token:
        print(f"ERROR: no access_token in response: {list(result.keys())}", file=sys.stderr)
        return 1

    # Cache the fresh AT keyed by (tenant, client, scope). Failures here
    # (disk full, permission weirdness) must not fail the exchange - we
    # already have the token in hand; caching is an optimisation.
    try:
        if provider in OPAQUE_PROVIDERS:
            # Opaque bearer, no JWT exp: expires_in is all there is.
            exp: object = time.time() + int(result.get("expires_in") or 0)
        else:
            exp = decode_jwt_segment(access_token.split(".")[1]).get("exp")
        if isinstance(exp, (int, float)) and not env_rt:
            store_token(info["tid"], info["cid"], scope, access_token, exp)
    except Exception:
        pass

    # exchange_fresh persisted the rotated RT when persist=True. The
    # env-only case still rotated the in-memory config dict but did not
    # write to disk - surface that to the user so they know to update
    # their environment (the NOTE writes go to stderr to keep stdout
    # script-clean).
    if info["rotated"] and not persist and token_sink is None:
        print(
            "NOTE: refresh token rotated; OWA_REFRESH_TOKEN was env-only so "
            "the new token was not written to disk. Update your environment "
            "or run `owa-piggy setup` to persist.",
            file=sys.stderr,
        )

    return _emit(access_token, mode, full_response=result, extra=emit_extra)


def _emit(
    access_token: str,
    mode: str,
    *,
    full_response: dict[str, Any] | None = None,
    cache_hit_exp: float | None = None,
    scope: str | None = None,
    extra: dict[str, Any] | None = None,
) -> int:
    """Print access token in the requested mode. Returns 0.

    `extra` fields are merged into the json envelope only (Halo's `host`)."""
    if mode == "json":
        # On a cache hit there is no AAD response to echo, so synthesize
        # the envelope from the cached AT + exp. No refresh_token: the
        # cache never holds one, and consumers strip it anyway.
        if full_response is None:
            exp = int(cache_hit_exp or 0)
            full_response = {
                "access_token": access_token,
                "token_type": "Bearer",
                "expires_in": max(0, exp - int(time.time())),
                "expires_at": exp,
                "scope": scope or "",
            }
        print(json.dumps({**full_response, **(extra or {})}, indent=2))
    elif mode == "env":
        print(f"ACCESS_TOKEN={access_token}")
        if full_response is not None:
            print(f"EXPIRES_IN={full_response.get('expires_in', '')}")
        else:
            print(f"EXPIRES_IN={max(0, int((cache_hit_exp or 0) - time.time()))}")
    elif mode == "decode":
        print(decode_jwt(access_token))
    elif mode == "remaining":
        remaining = token_minutes_remaining(access_token)
        print(f"{remaining}min" if remaining is not None else "unknown")
    else:
        print(access_token)
    return 0


def _cmd_setup(args: argparse.Namespace) -> int:
    # setup is an interactive-class command - --json is
    # rejected with a clear pointer to a machine-friendly alternative.
    if getattr(args, "json", False):
        print(
            "owa-piggy setup is an interactive command; --json is rejected. "
            "Use `owa-piggy status --json` for machine-readable profile state.",
            file=sys.stderr,
        )
        return 1
    email = getattr(args, "email", None)
    trau_url = getattr(args, "from_trau", None) or os.environ.get("OWA_TRAU_URL") or None
    google = getattr(args, "google", False)
    if sum(bool(x) for x in (email, trau_url, google)) > 1:
        print(
            "ERROR: --email, --from-trau and --google are mutually "
            "exclusive (pick one capture source).",
            file=sys.stderr,
        )
        return 1
    alias, rc = _resolve_and_activate(args, allow_missing=True)
    if rc:
        return rc
    setup_rc: int = create_profile(
        alias,
        email=email,
        audience=None,
        full_banner=True,
        trau_url=trau_url,
        trau_tenant=getattr(args, "trau_tenant", None),
        trau_sub=getattr(args, "trau_sub", None),
        user_agent=(getattr(args, "user_agent", None) or os.environ.get("OWA_USER_AGENT") or None),
        sharepoint_tenant=getattr(args, "sharepoint_tenant", None),
        with_client=getattr(args, "with_client", None),
        google=google,
        google_client_id=(
            getattr(args, "google_client_id", None)
            or os.environ.get("GOOGLE_OAUTH_CLIENT_ID")
            or None
        ),
        google_client_secret=(
            getattr(args, "google_client_secret", None)
            or os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET")
            or None
        ),
    )
    if setup_rc == 0 and getattr(args, "mode", None):
        save_config({"OWA_MODE": args.mode}, profile_config_path(alias))
    if setup_rc == 0:
        offer_companions()
    return setup_rc


def _cmd_mode(args: argparse.Namespace) -> int:
    alias, rc = _resolve_and_activate(args)
    if rc:
        return rc
    if args.value is None:
        try:
            print(canonical_mode(load_config()[0].get("OWA_MODE", "")))
        except ValueError as e:
            print(f"ERROR: [{alias}] {e}", file=sys.stderr)
            return 1
        return 0
    save_config({"OWA_MODE": args.value}, profile_config_path(alias))
    print(f"[{alias}] mode: {args.value}")
    return 0


def _cmd_push(args: argparse.Namespace) -> int:
    if args.all_profiles:
        if args.profile:
            print("ERROR: --all and --profile are mutually exclusive.", file=sys.stderr)
            return 1
        profiles = [a for a in list_profiles() if not profile_is_disabled(a)]
    else:
        alias, rc = _resolve_and_activate(args)
        if rc:
            return rc
        profiles = [alias]
    return push_profiles(profiles, dry_run=args.dry_run, explicit=not args.all_profiles)


def _cmd_serve(args: argparse.Namespace) -> int:
    # Imported here: http.server is not worth loading on every `token` call.
    from .serve import DEFAULT_PORT, serve

    env = os.environ
    names = args.profiles if args.profiles is not None else env.get("OWA_SERVE_PROFILES", "")
    try:
        port = (
            args.port if args.port is not None else int(env.get("OWA_SERVE_PORT") or DEFAULT_PORT)
        )
    except ValueError:
        print("ERROR: OWA_SERVE_PORT is not a number", file=sys.stderr)
        return 1
    return serve(
        args.bind or env.get("OWA_SERVE_BIND", "").strip() or "127.0.0.1",
        port,
        env.get("OWA_SERVE_TOKEN", "").strip(),
        [a.strip() for a in names.split(",") if a.strip()],
    )


def _act(t0: float, **fields: Any) -> None:
    """Emit one --json action envelope (reseed, profiles), timed from t0."""
    emit_action(action_envelope(duration_ms=(time.monotonic() - t0) * 1000.0, **fields))


def _cmd_reseed(args: argparse.Namespace) -> int:
    as_json = bool(getattr(args, "json", False))
    t0 = time.monotonic()
    all_profiles = bool(getattr(args, "all_profiles", False))
    scheduled = bool(getattr(args, "scheduled_profiles", False))

    def _usage_error(message: str) -> int:
        if as_json:
            _act(
                t0,
                command="reseed",
                ok=False,
                error={"code": "usage", "message": message},
            )
            return EXIT_USER_ERROR
        print(f"ERROR: {message}", file=sys.stderr)
        return 1

    # --all, --scheduled and --profile are mutually exclusive selectors.
    if all_profiles and scheduled:
        return _usage_error("--all and --scheduled are mutually exclusive")
    if (all_profiles or scheduled) and args.profile:
        flag = "--all" if all_profiles else "--scheduled"
        return _usage_error(f"{flag} and --profile are mutually exclusive")

    if all_profiles or scheduled:
        # Per-profile cache clearing happens inside the reseed loop via
        # set_active_profile + the nested `owa-piggy setup` call's own
        # clear_cache, so we do not pre-clear here.
        scope = "all" if all_profiles else "scheduled"
        visual = bool(getattr(args, "visual", False))
        rc = do_reseed_all(visual=visual) if all_profiles else do_reseed_scheduled(visual=visual)
        if as_json:
            _act(
                t0,
                command="reseed",
                ok=(rc == 0),
                stats={"scope": scope, "exit_code": int(rc or 0)},
                error=None
                if rc == 0
                else {
                    "code": "reseed_failed",
                    "message": f"reseed --{scope} returned nonzero",
                },
            )
        return rc

    alias, rc = _resolve_and_activate(args)
    if rc:
        if as_json:
            _act(
                t0,
                command="reseed",
                ok=False,
                error={
                    "code": "profile_resolve_failed",
                    "message": "could not resolve profile",
                },
            )
        return rc
    # Clear the AT cache first so we never serve a token minted for the
    # pre-reseed identity/session after the user has explicitly asked
    # for a fresh credential.
    clear_cache()
    rc = do_reseed(alias, visual=bool(getattr(args, "visual", False)))
    if as_json:
        _act(
            t0,
            command="reseed",
            ok=(rc == 0),
            stats={"profile": alias, "exit_code": int(rc or 0)},
            error=None
            if rc == 0
            else {
                "code": "reseed_failed",
                "message": f"do_reseed({alias!r}) returned nonzero",
            },
        )
    return rc


def _cmd_creds(args: argparse.Namespace) -> int:
    """Store a password + TOTP secret in the profile config (0600) so a
    dead sidecar session is signed back in unattended (signin.py).

    The only source is 1Password's `op` CLI: the password field and the
    base32 seed behind the one-time password field. Values are never
    echoed; `creds` without flags only says whether they are set.
    """
    alias, rc = _resolve_and_activate(args)
    if rc:
        return rc
    config, _ = load_config()
    if args.clear:
        save_config({PASSWORD_KEY: "", TOTP_KEY: ""})
        print(f"[{alias}] stored credentials cleared")
        return 0
    if not args.op_item:
        state = "set" if credentials(config) else "not set"
        print(f"[{alias}] credentials: {state}")
        return 0
    if not (config.get("OWA_EMAIL") or "").strip():
        print(f"ERROR: [{alias}] no OWA_EMAIL; run setup --email first", file=sys.stderr)
        return 1
    cmd = [
        "op",
        "item",
        "get",
        args.op_item,
        "--fields",
        "label=password,label=one-time password",
        "--format",
        "json",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    except OSError as e:
        print(f"ERROR: could not run op: {e}", file=sys.stderr)
        return 1
    if proc.returncode:
        print(f"ERROR: op failed: {proc.stderr.strip()}", file=sys.stderr)
        return 1
    fields = {f.get("label"): f.get("value") or "" for f in json.loads(proc.stdout or "[]")}
    password = fields.get("password") or ""
    secret = parse_otpauth(fields.get("one-time password") or "")
    if not password or not secret:
        print(
            f"ERROR: item {args.op_item!r} needs both a password and a one-time password field",
            file=sys.stderr,
        )
        return 1
    save_config({PASSWORD_KEY: password, TOTP_KEY: secret})
    print(
        f"[{alias}] stored password + TOTP secret in {profile_config_path(alias)} (0600); "
        f"unattended reseed signs in with them. `creds --clear` forgets them."
    )
    return 0


def _cmd_storage_state(args: argparse.Namespace) -> int:
    from .cdp import CdpError
    from .storage_state import SignInRequired, storage_state

    alias, rc = _resolve_and_activate(args)
    if rc:
        return rc
    try:
        state = storage_state(alias, args.url)
    except SignInRequired as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return EXIT_AUTH
    except (RuntimeError, CdpError, OSError, TimeoutError) as e:
        print(f"ERROR: [{alias}] storage-state failed: {type(e).__name__}", file=sys.stderr)
        if isinstance(e, RuntimeError) and not isinstance(e, CdpError):
            print(str(e), file=sys.stderr)
        busy = str(e).startswith("another process is using the Edge profile")
        if isinstance(e, RuntimeError) and busy:
            return EXIT_TRANSIENT
        return EXIT_USER_ERROR
    print(json.dumps(state))
    return 0


def _cmd_edge(args: argparse.Namespace) -> int:
    """Open a normal, interactive Edge window against the profile's sidecar
    userdata dir, then return - leaving the browser running.

    Unlike `setup --email` (which drives Edge via CDP and closes it the
    moment it captures a token), this just hands you the browser. Sign in
    however the tenant wants; the session cookies land in the per-profile
    edge-profile dir, so a later `owa-piggy reseed` reseeds from that fresh
    session instead of a stale scraped token.
    """
    alias, rc = _resolve_and_activate(args)
    if rc:
        return rc
    from .capture import open_edge

    try:
        _proc, edge_dir = open_edge(alias)
    except RuntimeError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    # Collapse $HOME to ~ so the path is readable without leaking the
    # username into a wide terminal dump.
    shown = str(edge_dir)
    home = os.path.expanduser("~")
    if shown.startswith(home):
        shown = "~" + shown[len(home) :]
    print(f"[{alias}] launched Edge with profile sidecar")
    print(f"  userdata: {shown}")
    print("  Sign in normally; close Edge when done.")
    print(f"  Then run: owa-piggy reseed --profile {alias}")
    return 0


def _cmd_tui(args: argparse.Namespace) -> int:
    """Interactive token-health dashboard: the profile registry plus a live
    per-profile freshness probe, with reseed/edge/setup actions on one
    screen. Deliberately not a machine command (excluded from
    MACHINE_COMMANDS) - it owns the terminal, so --agent/--err-json don't
    apply. Drops to a plain status table when stdin/stdout isn't a TTY.
    """
    from . import profile_tui

    if not list_profiles():
        return profile_tui.empty_state_setup_flow()
    rc: int = profile_tui.run_dashboard(
        audience=args.audience,
        scope=args.scope,
        sharepoint_tenant=getattr(args, "sharepoint_tenant", None),
    )
    return rc


def _cmd_status(args: argparse.Namespace) -> int:
    # No explicit profile + no OWA_PROFILE env: iterate every profile.
    # This bypasses resolve_profile()'s ambiguity error (multiple
    # profiles / no default) which would otherwise make the informational
    # path unusable on the very installs where it is most useful.
    sp_tenant = getattr(args, "sharepoint_tenant", None)
    if not args.profile and not os.environ.get("OWA_PROFILE", "").strip():
        if getattr(args, "json", False):
            all_report = status_all_report(
                audience=args.audience, scope=args.scope, sharepoint_tenant=sp_tenant
            )
            print(json.dumps(all_report, indent=2))
            # Same contract as the text form and single-profile --json: any
            # failing profile makes the exit code non-zero.
            return 1 if all_report["summary"].get("fail") else 0
        all_rc: int = do_status_all(
            audience=args.audience,
            scope=args.scope,
            sharepoint_tenant=sp_tenant,
            verbose=getattr(args, "verbose", False),
        )
        return all_rc

    # status is the command that *reports* a profile is disabled, so it is
    # the one path allowed to resolve one.
    alias, rc = _resolve_and_activate(args, allow_disabled=True)
    if rc:
        return rc
    if getattr(args, "json", False):
        report = status_report(
            alias, audience=args.audience, scope=args.scope, sharepoint_tenant=sp_tenant
        )
        print(json.dumps(report, indent=2))
        return 0 if report.get("state") in ("ok", "warn", "disabled") else 1
    status_rc: int = do_status(
        alias,
        audience=args.audience,
        scope=args.scope,
        sharepoint_tenant=sp_tenant,
        verbose=getattr(args, "verbose", False),
    )
    return status_rc


def _cmd_debug(args: argparse.Namespace) -> int:
    alias, rc = _resolve_and_activate(args)
    if rc:
        return rc
    debug_rc: int = do_debug(
        alias,
        audience=args.audience,
        scope=args.scope,
        sharepoint_tenant=getattr(args, "sharepoint_tenant", None),
    )
    return debug_rc


def _cmd_audiences(_args: argparse.Namespace) -> int:
    # Underscore-prefixed because the dispatcher contract passes args to
    # every handler but this one has nothing to read off it.
    all_items = list(KNOWN_AUDIENCES.items()) + list(KNOWN_AUDIENCE_TEMPLATES.items())
    max_name = max(len(n) for n, _ in all_items)
    max_aud = max(len(aud) for _, (aud, _) in all_items)
    for name, (aud, desc) in KNOWN_AUDIENCES.items():
        print(f"  {name:<{max_name + 2}}{aud:<{max_aud + 2}}{desc}")
    print("\n  tenant-templated (tenant auto-resolved on first use):")
    for name, (aud, desc) in KNOWN_AUDIENCE_TEMPLATES.items():
        print(f"  {name:<{max_name + 2}}{aud:<{max_aud + 2}}{desc}")
    return 0


def _cmd_install_owa_tools(args: argparse.Namespace) -> int:
    """Install the companion owa-tools suite the way owa-piggy itself was
    installed (brew, pipx or uv), so `brew upgrade` or `uv tool upgrade`
    keeps the two in step."""
    cmd = companion_install_cmd("owa-tools")
    if not cmd:
        print(
            "ERROR: none of uv, pipx or brew is on PATH. Install one, or run "
            "`curl -fsSL https://owa-piggy.dv.ms/install.sh | bash`.",
            file=sys.stderr,
        )
        return 1
    print(f"$ {' '.join(cmd)}", file=sys.stderr)
    return subprocess.call(cmd)


def _cmd_version(args: argparse.Namespace) -> int:
    if getattr(args, "json", False):
        print(json.dumps({"tool": "owa-piggy", "version": __version__}, indent=2))
    else:
        print(f"owa-piggy {__version__}")
    return 0


def add_client(alias: str, client_id: str, url: str | None, *, browser: bool = False) -> int:
    """Declare `client_id` on `alias` and sign in to it through the sidecar.

    Shared by `clients add` and the dashboard's add/edit keys so the two
    can't drift. Re-enables a client the user disabled earlier.
    """
    # The dashboard calls this directly, past _resolve_and_activate's gate,
    # and the PIM and session-service paths open a sign-in of their own.
    if profile_is_disabled(alias):
        print(f"ERROR: profile {alias!r} is disabled; enable it first", file=sys.stderr)
        return 1
    if client_id == clients.PIM_CLIENT_ID:
        if browser:
            from .pim_browser import sign_in
        else:
            from .pim_setup import sign_in

        config, _ = load_config(profile_config_path(alias))
        rc = sign_in(alias, config)
        if rc == 0:
            clients.set_client_enabled(alias, client_id, True)
        return rc
    if browser:
        print("ERROR: --browser applies only to clients add pim", file=sys.stderr)
        return 1
    if client_id in clients.DECLARED_SERVICES:
        clients.declare_service(alias, client_id)
        clients.set_client_enabled(alias, client_id, True)
        print(f"[{alias}] {client_id}: declared", file=sys.stderr)
        return 0
    entry, derr = clients.declare_client(alias, client_id, capture_url=url)
    if derr or entry is None:
        print(f"ERROR: {derr}", file=sys.stderr)
        return 1
    # Adding a service the user disabled earlier means they want it back.
    clients.set_client_enabled(alias, client_id, True)
    name = clients.client_name(client_id)
    print(f"[{alias}] {name}: {entry.get('capture_url')}", file=sys.stderr)
    print(f"[{alias}] signing in to {name}...", file=sys.stderr)
    from . import capture

    ok, failed = capture.capture_bound_clients(alias, only=[client_id])
    if not ok and client_id in clients.SESSION_SERVICES and sys.stdin.isatty():
        # Nothing to capture silently yet: sign in once in a visible
        # window, under CDP so the session cookies get pinned.
        print(
            f"[{alias}] opening Edge - sign in to {name}; it closes when done...",
            file=sys.stderr,
        )
        status, _ = capture.capture_session(alias, str(entry.get("capture_url")), visible=True)
        if status == "ok":
            clients.save_client(
                alias, client_id, refresh_token="", capture_url=entry.get("capture_url")
            )
            print(f"[{alias}] {name}: signed in", file=sys.stderr)
            return 0
    if not ok:
        # The declaration stays: the sign-in is retried by the next
        # reseed, and the user may just need to authenticate once in
        # the sidecar (capture_bound_clients prints how).
        print(
            f"ERROR: [{alias}] could not capture {name} yet; "
            f"it stays on the profile and reseed will retry.",
            file=sys.stderr,
        )
        return 1
    return 0


def _cmd_clients(args: argparse.Namespace) -> int:
    """`clients` - show or change the other services a profile signs in to.

    The counterpart to setup's prompts: adding a service later must not mean
    re-running setup or editing config.json by hand.
    """
    alias, rc = _resolve_and_activate(args)
    if rc:
        return rc
    sub = getattr(args, "clients_command", None)

    if sub == "add":
        client_id, url, err = clients.parse_spec(args.name)
        if err or client_id is None:
            print(f"ERROR: {err}", file=sys.stderr)
            return 1
        return add_client(alias, client_id, url, browser=getattr(args, "browser", False))

    if sub in ("enable", "disable"):
        client_id = clients.client_id_for_name(args.name) or args.name
        if clients.set_client_enabled(alias, client_id, sub == "enable"):
            print(f"[{alias}] {clients.client_name(client_id)} {sub}d", file=sys.stderr)
            return 0
        print(f"ERROR: [{alias}] no such client {args.name!r}", file=sys.stderr)
        return 1

    if sub == "remove":
        client_id = clients.client_id_for_name(args.name) or args.name
        if clients.forget_client(alias, client_id):
            print(f"[{alias}] removed {clients.client_name(client_id)}", file=sys.stderr)
            return 0
        print(f"ERROR: [{alias}] no such client {args.name!r}", file=sys.stderr)
        return 1

    # Bare `clients`: list what this profile can mint, disabled ones included.
    records = {clients.record_key(r): r for r in clients.load_records(alias)}
    bound = clients.load_clients(alias, include_disabled=True)
    if getattr(args, "json", False):
        print(
            json.dumps(
                {
                    "profile": alias,
                    "clients": [
                        {
                            "name": clients.client_name(cid),
                            "client_id": cid,
                            "capture_url": entry.get("capture_url", ""),
                            "enabled": records[cid].get("enabled", True) is not False,
                            "has_token": bool(entry.get("refresh_token")),
                            "rt_issued_at": entry.get("rt_issued_at", ""),
                        }
                        for cid, entry in bound.items()
                    ],
                },
                indent=2,
            )
        )
        return 0
    print(f"profile: {alias}")
    print("  outlook/m365   (the profile's own token)")
    if not bound:
        print("  no other services. Add one: owa-piggy clients add teams")
        return 0
    for cid, entry in bound.items():
        if records[cid].get("enabled", True) is False:
            state = "disabled"
        elif cid in clients.DECLARED_SERVICES:
            state = "declared"
        elif cid in clients.SESSION_SERVICES:
            state = "ok" if entry.get("rt_issued_at") else "not signed in yet"
        else:
            state = "ok" if entry.get("refresh_token") else "not signed in yet"
        url = "-" if cid in clients.DECLARED_SERVICES else entry.get("capture_url", "?")
        print(f"  {clients.client_name(cid):<14} {url}  [{state}]")
    return 0


def _cmd_profiles(args: argparse.Namespace) -> int:
    sub = getattr(args, "profiles_command", None)
    # `list` uses a distinct dest (profiles_list_json) so the subparser
    # flag doesn't clobber the parent `--json`; OR them here so both
    # spellings work: `profiles --json list` and `profiles list --json`.
    as_json = bool(getattr(args, "json", False) or getattr(args, "profiles_list_json", False))
    if remote.base_url():
        if sub not in (None, "list"):
            print(
                f"ERROR: `profiles {sub}` changes local profiles; this device is in "
                "remote mode (OWA_REMOTE). Manage profiles on the hub.",
                file=sys.stderr,
            )
            return 1
        rc, report = remote.fetch("/v1/profiles", {}, timeout=remote.PROFILES_TIMEOUT)
        if rc:
            return rc
        if as_json:
            print(json.dumps(report, indent=2))
        else:
            for row in report.get("profiles", []):
                print(row.get("alias", ""))
        return 0
    if sub == "new":
        # Thin alias for `setup --profile <alias>`. We synthesize the
        # shape `_cmd_setup` expects (args.profile, args.email, args.json)
        # rather than duplicate the create_profile call, so the two paths
        # cannot drift.
        args.profile = args.alias
        args.json = False
        return _cmd_setup(args)
    if sub == "set-default":
        return _do_profiles_set_default(args.alias, as_json=as_json)
    if sub == "delete":
        return _do_profiles_delete(
            args.alias,
            force=args.force,
            yes=bool(getattr(args, "yes", False)),
            as_json=as_json,
        )
    if sub == "schedule":
        return _do_profiles_schedule(args.alias, schedule=True, as_json=as_json)
    if sub == "unschedule":
        return _do_profiles_schedule(args.alias, schedule=False, as_json=as_json)
    if as_json:
        # Data class: raw doc on stdout. No top-level `ok` per the
        # reserved-key contract. Shared by bare `profiles --json` and
        # the explicit `profiles list` subcommand.
        print(json.dumps(_profiles_report(), indent=2))
        return 0
    if sub == "list":
        # Non-interactive alias of bare `profiles`. Skips the TTY picker
        # so scripts get predictable output regardless
        # of where they run.
        from . import profile_tui

        if not list_profiles():
            print("no profiles configured. Run: owa-piggy setup --profile <alias>")
            return 0
        return profile_tui.print_plain_list()
    # Bare `owa-piggy profiles` - list (with interactive dashboard on TTY).
    return _do_profiles_list()


def _profiles_report() -> dict[str, Any]:
    reg = load_profiles_conf()
    enabled = set(reg["OWA_PROFILES"])
    scheduled = set(reg.get("OWA_SCHEDULED", []))
    default = reg["OWA_DEFAULT_PROFILE"]
    out = []
    for alias in list_profiles():
        cfg_path = profile_config_path(alias)
        config, _ = load_config(cfg_path)
        has_config = cfg_path.is_file()
        ptype = "m365"
        services: list[str] = []
        profile_clients: list[dict[str, Any]] = []
        if has_config:
            ptype = classify_profile_type(config)
            services = clients.profile_services(alias, config)
            profile_clients = [
                {"name": r["name"], "enabled": r.get("enabled", True) is not False}
                for r in clients.load_records(alias) + clients.app_credentials(config)
            ]
        out.append(
            {
                "alias": alias,
                "type": ptype,
                "services": services,
                "clients": profile_clients,
                # The profile's Edge sidecar. Consumers that drive it
                # themselves (owa-swodp) must hold `<edge_dir>/.owa-lock`
                # (exclusive flock, waited for) from launch to exit, the same
                # lock capture._acquire_edge_lock takes, or a concurrent
                # reseed and the consumer singleton-forward into each other.
                "edge_dir": str(profile_edge_dir(alias)),
                "default": alias == default,
                "registered": alias in enabled,
                "scheduled": alias in scheduled,
                "has_config": has_config,
            }
        )
    return {"default": default or None, "profiles": out}


def _do_profiles_list() -> int:
    """Print configured profiles, marking the default with '*'.

    On an interactive stdout+stdin we hand off to the dashboard in
    `profile_tui.run_dashboard` (the same screen as `owa-piggy tui`): a
    superset of the old picker that adds a live token-freshness column to
    the profile-management actions, so the user can manage profiles and
    see their health without memorising the subcommand surface. Non-TTY
    invocations (pipes, redirects, CI) fall through to
    `profile_tui.print_plain_list` so scripts get a stable, offline list.

    Empty-state: on a TTY, offer to walk through creating the first
    profile interactively. Non-TTY just prints the hint and exits 0.
    """
    from . import profile_tui

    is_tty = sys.stdin.isatty() and sys.stdout.isatty()

    if not list_profiles():
        if not is_tty:
            print("no profiles configured. Run: owa-piggy setup --profile <alias>")
            return 0
        return profile_tui.empty_state_setup_flow()

    if is_tty:
        return profile_tui.run_dashboard()

    return profile_tui.print_plain_list()


def _do_profiles_set_default(alias: str, as_json: bool = False) -> int:
    """Mark `alias` as the default profile. Profile must exist on disk."""
    t0 = time.monotonic()
    ok, err = set_default_profile(alias)
    if as_json:
        _act(
            t0,
            command="profiles set-default",
            ok=ok,
            stats={"alias": alias} if ok else {},
            error=None if ok else {"code": "set_default_failed", "message": err},
        )
        return 0 if ok else 1
    if not ok:
        print(f"ERROR: {err}", file=sys.stderr)
        return 1
    print(f"default profile set to {alias!r}")
    return 0


def _do_profiles_delete(
    alias: str, force: bool = False, yes: bool = False, as_json: bool = False
) -> int:
    """Remove profile <alias> from disk and from profiles.conf.

    Destructive. Refuses to delete the currently marked default without
    --force. Also requires --yes when not on a TTY so an accidental
    machine invocation can't wipe a profile silently.
    """
    t0 = time.monotonic()

    def _fail(code: str, message: str, exit_code: int = 1) -> int:
        if as_json:
            _act(
                t0,
                command="profiles delete",
                ok=False,
                error={"code": code, "message": message},
            )
        else:
            print(f"ERROR: {message}", file=sys.stderr)
        return exit_code

    # Validate first so bad-input cases keep emitting the same error
    # as before (the destructive gate is for valid-looking deletes).
    ok, verr = validate_alias(alias)
    if not ok:
        return _fail("invalid_alias", str(verr))
    if alias not in list_profiles():
        return _fail("profile_not_found", f"profile {alias!r} not found")
    reg = load_profiles_conf()
    if reg["OWA_DEFAULT_PROFILE"] == alias and not force:
        return _fail(
            "default_profile_protected",
            f"{alias!r} is the default profile. Set another default first "
            f"or pass --force to override.",
        )

    # Destructive gating: alias is valid and exists. Require explicit
    # consent when not on a TTY so a machine invocation can't wipe
    # a profile without saying so.
    # --json (which --agent implies) is machine output too: a prompt would
    # land in the JSON on stdout, so it needs --yes like a non-TTY does.
    if not yes and (as_json or not sys.stdin.isatty()):
        return _fail(
            "confirmation_required",
            "profiles delete is destructive; pass --yes to confirm "
            "(and --force if deleting the default profile)",
        )
    if not yes:
        # On a TTY, ask: the config and the Edge sidecar (its signed-in
        # session) are gone for good once this returns.
        try:
            answer = input(f"delete profile {alias!r} and its Edge sidecar? [y/N] ")
        except (EOFError, KeyboardInterrupt):
            answer = ""
        if answer.strip().lower() not in ("y", "yes"):
            return _fail("cancelled", "delete cancelled")
    ok, err = delete_profile(
        alias,
        uninstall_launchd=True,
        promote_default=True,
    )
    if not ok:
        return _fail("delete_failed", f"profile {alias!r}: {err}")
    if as_json:
        _act(
            t0,
            command="profiles delete",
            ok=True,
            stats={"alias": alias, "removed": True},
            warnings=[
                "Refresh tokens cached in keychain are not auto-purged; "
                "remove them manually if needed."
            ],
        )
        return 0
    print(f"removed profile {alias!r}.")
    return 0


def _do_profiles_schedule(alias: str, schedule: bool, as_json: bool = False) -> int:
    """Add or remove `alias` from the shared launchd reseed schedule.

    `schedule=True` ensures the shared agent exists and adds `alias` to
    OWA_SCHEDULED; `schedule=False` removes it (and removes the shared
    agent if the schedule empties). Both are pure config edits except for
    the one-time install/uninstall of the single shared plist.
    """
    from .launchd import schedule as launchd_schedule
    from .launchd import unschedule as launchd_unschedule

    t0 = time.monotonic()
    verb = "profiles schedule" if schedule else "profiles unschedule"

    def _fail(code: str, message: str) -> int:
        if as_json:
            _act(
                t0,
                command=verb,
                ok=False,
                error={"code": code, "message": message},
            )
        else:
            print(f"ERROR: {message}", file=sys.stderr)
        return 1

    ok, verr = validate_alias(alias)
    if not ok:
        return _fail("invalid_alias", str(verr))
    if alias not in list_profiles():
        return _fail("profile_not_found", f"profile {alias!r} not found")

    rc = launchd_schedule(alias) if schedule else launchd_unschedule(alias)
    if rc != 0:
        return _fail("launchd_failed", f"{verb} for {alias!r} failed (launchd error)")
    if as_json:
        _act(
            t0,
            command=verb,
            ok=True,
            stats={"alias": alias, "scheduled": schedule},
        )
        return 0
    if schedule:
        print(f"{alias!r} added to the launchd reseed schedule.")
    else:
        print(f"{alias!r} removed from the launchd reseed schedule.")
    return 0


# Annotated so the dispatch's return type is int rather than Any - handlers
# that are still untyped are compatible, and the one typed handler no longer
# makes `return handler(args)` an untyped-return error.
_DISPATCH: dict[str, Callable[[argparse.Namespace], int]] = {
    "token": _cmd_token,
    "status": _cmd_status,
    "debug": _cmd_debug,
    "setup": _cmd_setup,
    "reseed": _cmd_reseed,
    "storage-state": _cmd_storage_state,
    "decode": _cmd_decode,
    "remaining": _cmd_remaining,
    "creds": _cmd_creds,
    "mode": _cmd_mode,
    "push": _cmd_push,
    "serve": _cmd_serve,
    "edge": _cmd_edge,
    "tui": _cmd_tui,
    "audiences": _cmd_audiences,
    "version": _cmd_version,
    "profiles": _cmd_profiles,
    "clients": _cmd_clients,
    "install-owa-tools": _cmd_install_owa_tools,
}


_REMOTE_REFUSAL = (
    "ERROR: {what} needs local profiles, but this device is in remote mode (OWA_REMOTE): "
    "it gets tokens from the hub. Unset OWA_REMOTE to use local profiles."
)


def _dispatch(raw: list[str]) -> int:
    """Inject the default command, parse, and run a handler."""
    argv = _inject_default_command(raw)
    parser = _build_parser()
    args = parser.parse_args(argv)

    command = args.command or "token"
    handler = _DISPATCH.get(command)
    if handler is None:
        parser.print_help()
        return 1
    if remote.base_url() and command not in remote.COMMANDS:
        print(_REMOTE_REFUSAL.format(what=f"`{command}`"), file=sys.stderr)
        return 1
    if command != "setup":  # setup offers once it has signed in
        offer_companions(once=True)
    return handler(args)


def _run_with_modes(raw: list[str], agent: bool, err_json: bool) -> int:
    """Run a non-interactive command under --agent / --err-json.

    Mirrors owa_core.modes.run_with_output_modes: captures stdout and (for
    machine commands only) stderr, then wraps success output in the agent
    envelope or renders a structured error. Interactive / UI-launching
    commands are run unwrapped - capturing their stdin prompts or browser
    handoff would break them - so the mode flags are a no-op there.
    """
    import contextlib
    import io

    command = schema_mod.command_name(_inject_default_command(raw))
    if command not in schema_mod.MACHINE_COMMANDS:
        return _dispatch(raw)

    dispatch_raw = _agent_json_default(raw, command) if agent else raw

    out_buf, err_buf = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
            rc = _dispatch(dispatch_raw)
    except SystemExit as exc:
        rc = int(exc.code or 0)
    out, err = out_buf.getvalue(), err_buf.getvalue()

    if err_json and rc != 0:
        payload = {
            "error": {
                "code": "ERROR",
                "message": (err.strip() or f"{command} failed"),
                "exit_code": rc,
                "tool": "owa-piggy",
                "command": command,
            }
        }
        json.dump(payload, sys.stderr, ensure_ascii=False, separators=(",", ":"))
        sys.stderr.write("\n")
        return rc

    if err:
        sys.stderr.write(err)
    if rc != 0 or not agent:
        if out:
            sys.stdout.write(out)
        return rc

    text = out.strip()
    if text:
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            # Don't replay the raw stdout - it may be a secret (access token,
            # JWT) and the agent contract is "envelope or nothing on stdout".
            print(
                "--agent requires JSON stdout; this command did not emit JSON "
                "(try the command's --json flag)",
                file=sys.stderr,
            )
            return 2
    else:
        data = None
    json.dump(schema_mod.envelope(command, data), sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0


def _agent_json_default(raw: list[str], command: str) -> list[str]:
    """Make `--agent <machine-command>` self-sufficient.

    The normal CLI stays text-first. Agent mode is schema-first, so commands
    with a JSON flag should opt into it unless the caller explicitly chose a
    different output form such as `token --env`.
    """
    argv = _inject_default_command(raw)
    if "--json" in argv:
        return argv
    if command == "token" and "--env" in argv:
        return argv
    if command in {"token", "status", "version", "profiles"}:
        return argv + ["--json"]
    return argv


def main() -> int:
    # Callers cap us with SIGTERM (yaams' ingest timeout kills the process
    # group, then SIGKILLs 2s later). Python's default SIGTERM dies without
    # unwinding, so capture's `finally: _terminate(proc)` never ran and the
    # sidecar Edge - its own session, out of the caller's group - was left
    # holding the profile lock. As SystemExit it unwinds and Edge gets its
    # SIGTERM first.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(128 + signal.SIGTERM))
    raw = list(sys.argv[1:])
    # Top-level --doctor per owa-piggy's CLI conventions. Handle before
    # argparse so it composes with --json without touching the
    # subcommand surface.
    if "--doctor" in raw:
        if remote.base_url():
            print(_REMOTE_REFUSAL.format(what="`--doctor`"), file=sys.stderr)
            return 1
        from owa_piggy.doctor import emit_doctor

        as_json = "--json" in raw
        fix = "--fix" in raw
        return emit_doctor(as_json, fix=fix)

    # Machine surface: `schema [<cmd>]` and `--help --json`, handled before
    # argparse so they compose without touching the subcommand grammar.
    handled = schema_mod.maybe_emit_schema(raw)
    if handled is not None:
        return handled

    # --agent / --err-json wrap JSON output for automation consumers.
    agent, err_json, raw = schema_mod.split_mode_flags(raw)
    if agent or err_json:
        return _run_with_modes(raw, agent, err_json)
    return _dispatch(raw)
