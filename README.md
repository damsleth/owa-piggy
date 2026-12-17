<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/damsleth/owa-piggy/main/brand/owa-piggy-reverse.png">
    <img src="https://raw.githubusercontent.com/damsleth/owa-piggy/main/brand/owa-piggy.png" alt="owa-piggy" width="292" height="64">
  </picture>
</h1>

[![PyPI](https://img.shields.io/pypi/v/owa-piggy.svg)](https://pypi.org/project/owa-piggy/)
[![GitHub release](https://img.shields.io/github/v/release/damsleth/owa-piggy.svg)](https://github.com/damsleth/owa-piggy/releases)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![ci](https://github.com/damsleth/owa-piggy/actions/workflows/ci.yml/badge.svg)

Turn your existing Outlook Web session into a reusable API token from the
terminal. No app registration, no tenant admin ask, no client secrets.

`owa-piggy` is the auth broker. The companion
[`owa-tools`](https://github.com/damsleth/owa-tools) ships the `owa-*` CLIs
(`owa`, `owa-cal`, `owa-mail`, `owa-graph`, `owa-doctor`, `owa-people`,
`owa-sched`, `owa-drive`, and more) that borrow tokens from `owa-piggy` -
separate package, separate token store, never imported. `owa-piggy` stays the
only thing that ever touches your refresh tokens, and follows a consistent CLI
contract (output classes, exit codes - documented in `owa_piggy/conventions.py`).

[Logo and brand assets](https://github.com/damsleth/owa-piggy/tree/main/brand)

## Install

Most people want the whole suite: owa-tools (`owa-cal`, `owa-mail`,
`owa-teams`, ... - the CLIs agent skills use) brings owa-piggy along.

```bash
brew install damsleth/tap/owa-tools                  # Homebrew
curl -fsSL https://owa-piggy.dv.ms/install.sh | bash   # no Homebrew: uv or pipx, adds to PATH
```

The curl installer installs owa-piggy and owa-tools, asks whether to add
owa-tui (optional terminal UI), and puts them on PATH. `OWA_TOOLS=0` installs
owa-piggy only, and `OWA_TUI=1|0` answers the question without a terminal.
The script is [`install.sh`](install.sh) in this repo.

Just the token broker:

```bash
brew install damsleth/tap/owa-piggy
uv tool install owa-piggy                            # or: pipx install owa-piggy
```

Bleeding edge (main): `brew install --HEAD damsleth/tap/owa-piggy`

Started with owa-piggy alone? `owa-piggy install-owa-tools` adds the suite
with brew, pipx or uv, matching how owa-piggy was installed. The first time
you run any owa-piggy command in a terminal, it also offers owa-tools and
owa-tui if they are not on PATH yet, once. A successful interactive `setup`
checks again. Scripts and piped output never see the question, and
`OWA_PIGGY_NO_COMPANIONS=1` turns it off.

### Edge sidecars

owa-piggy uses stable Microsoft Edge for its separate sign-in profiles.
`OWA_EDGE_PATH` in the environment or `profiles.conf` can select another
binary, including Edge Dev.

If upgrading switches a profile from another channel to stable Edge, AAD
rejects the old sidecar session (AADSTS50058). Sign in once per affected
profile:

```bash
owa-piggy reseed --profile <alias> --visual
```

The same applies when switching channels with `OWA_EDGE_PATH`; a first launch
may also ask for keychain access to "Microsoft Edge Safe Storage".

On macOS, clicking stable Edge in the Dock while a hidden stable capture is
running can reopen into that invisible instance, so no window appears. Wait
for the capture to finish and click again.

## Quickstart

```bash
# 1. One-time auth setup (opens Edge, signs you in, captures a refresh token)
owa-piggy setup --profile work --email you@yourcompany.com

# 2. Verify it works
owa-piggy status

# 3. Use the token
curl -H "Authorization: Bearer $(owa-piggy)" https://graph.microsoft.com/v1.0/me
```

For the Outlook REST audience:

```sh
curl -s -H "Authorization: Bearer $(owa-piggy --audience outlook)" \
  "https://outlook.office.com/api/v2.0/me/messages?\$top=1" | jq -r '.value[0].Subject'
```

For SharePoint tenant admin (CSOM / REST against `<tenant>-admin.sharepoint.com`):

```sh
curl -s -H "Authorization: Bearer $(owa-piggy --audience sharepoint-admin)" \
  -H "Accept: application/json;odata=nometadata" \
  "https://contoso365-admin.sharepoint.com/_api/web/title" | jq -r .value
```

The tenant host is auto-resolved on first use (see [SharePoint](#sharepoint-tenant-admin) below) - no flag needed.

Raw token on stdout, logs on stderr - pipe-friendly by design.

---

## CLI surface

```
owa-piggy <command> [options]
```

Bare `owa-piggy` is shorthand for `owa-piggy token` - the access token goes to stdout, nothing else.

| command                  | what it does                                                          |
| ------------------------ | --------------------------------------------------------------------- |
| `token` (default)        | print access token to stdout (default audience: Microsoft Graph)      |
| `status`                 | compact ISO8601 health summary; all profiles if `--profile` omitted; `--json` emits token health without token values |
| `debug`                  | full setup diagnostics for one profile                                 |
| `setup`                  | interactive first-time setup; creates the profile if new              |
| `reseed`                 | fetch a fresh refresh token headlessly from the Edge sidecar           |
| `mode`                   | show or set a profile's `OWA_MODE` (`client` default, `vps`, `cf`, `vps,cf`): where its token may be copied |
| `push`                   | copy the token of profiles whose mode is not `client` to their remote runners (`--profile`, `--all`, `--dry-run`) |
| `serve`                  | run the tailnet hub: hand access tokens to your other devices (`--bind`, `--port`, `--profiles`); see "Tailnet hub" |
| `storage-state`          | export sidecar cookies as Playwright storageState JSON                |
| `decode`                 | print JWT header and payload of the current access token              |
| `remaining`              | print minutes remaining on the current access token                   |
| `audiences`              | list all known FOCI-accessible audiences                              |
| `profiles`               | on a TTY, opens the interactive dashboard (same screen as `tui`); `--json` emits aliases and config presence |
| `profiles list`          | non-interactive list (bare `profiles` without the dashboard); `--json` emits the registry doc - use this in scripts |
| `profiles set-default A` | make `A` the default profile; `--json` emits an action envelope     |
| `profiles delete A`      | remove profile `A`'s config + Edge sidecar dir; `--force` to override default-pointer guard, `--yes` to bypass TTY confirmation (required in non-TTY), `--json` for action envelope |
| `tui`                    | interactive dashboard: profile list + live per-profile token freshness in one screen, with reseed / toggle / set-default / edge actions; falls back to a plain status table when not a TTY. Bare `profiles` on a TTY opens the same screen - `tui` is the explicit name for it |
| `install-owa-tools`      | install the companion owa-tools suite with brew, pipx or uv (whichever installed owa-piggy) |
| `version`                | print version information; `--json` emits `{"tool": ..., "version": ...}` |

Top-level flags: `--version`, `--help`. Per-command options (`--profile <alias>`, `--audience <name>`, `--scope <explicit>`) are accepted on the bare invocation too, because it's rewritten to `owa-piggy token <opts>`. `--audience` is validated against the known list at parse time, so typos error out with the full audience set instead of silently using the default. Per-command help: `owa-piggy <command> --help`.

### Machine surface

owa-piggy exposes the same introspection/agent surface as the owa-tools
consumer CLIs, so one agent can drive the whole suite uniformly:

| invocation                 | what it does                                                        |
| -------------------------- | ------------------------------------------------------------------- |
| `owa-piggy schema`         | JSON command schema (`tool`, `suite`, `schema_version`, `commands`) |
| `owa-piggy schema <cmd>`   | schema for one command                                              |
| `owa-piggy --help --json`  | the same schema via the help flag                                   |
| `owa-piggy --agent <cmd>`  | wrap JSON stdout in a stable `{"_owa": …, "data": …}` envelope (or `OWA_AGENT=1`); non-interactive commands only |
| `owa-piggy --err-json <cmd>` | structured JSON error on stderr (or `OWA_ERR_JSON=1`)              |
| `owa-piggy --doctor [--json] [--fix]` | health doctor payload; `--fix` repairs known config permissions |

## Examples

```sh
owa-piggy                              # Graph token (default audience)
owa-piggy --audience outlook           # Outlook REST audience
owa-piggy --audience teams             # Teams audience
owa-piggy --audience sharepoint        # SharePoint site collections / content (host auto-resolved)
owa-piggy --audience sharepoint-admin  # SharePoint tenant admin
owa-piggy remaining                    # minutes left on current token
owa-piggy token --json | jq .scope     # inspect granted scopes
eval $(owa-piggy token --env)          # export ACCESS_TOKEN= / EXPIRES_IN=
owa-piggy status                       # compact ISO8601 health summary
owa-piggy status --json                # machine-readable health (incl. reseed.state), no token values
owa-piggy profiles list                # non-interactive list (safe in scripts)
owa-piggy profiles list --json         # machine-readable profile registry
owa-piggy debug                        # full setup diagnostics
owa-piggy --version                    # print version
owa-piggy version --json               # machine-readable version
```

Token surfaces are intentionally secret-bearing. The raw token, `--json`,
`--env`, and `--agent` token paths return usable credentials because
`owa-piggy` is an auth broker and the goal is highest possible usability with
the least possible friction. Do not treat human or agent output as redacted.
Prefer command substitution such as `eval "$(owa-piggy token --env)"` when you
want to avoid putting token values in shell history, and avoid redirecting token
output to persistent logs unless that is the point of the command.

Pipe-friendly - raw token goes to stdout, everything else to stderr:

```sh
# Fetch calendar events via Graph
curl -s -H "Authorization: Bearer $(owa-piggy)" \
  "https://graph.microsoft.com/v1.0/me/events" | jq .

# Use in scripts
TOKEN=$(owa-piggy)
az rest --headers "Authorization=Bearer $TOKEN" --url "https://graph.microsoft.com/v1.0/me"
```

Default audience is **Microsoft Graph**, which covers everything Outlook REST exposes plus OneDrive, Teams, SharePoint, directory, and more. Override persistently with `OWA_DEFAULT_AUDIENCE=<short-name-or-https-url>`, or per-call with `--audience <name>` (see `owa-piggy audiences`) or `--scope <explicit>`.

### SharePoint tenant admin

SharePoint's resource URL is tenant-specific (`https://<tenant>-admin.sharepoint.com`), unlike the globally-fixed audiences. The same FOCI refresh token captured from the Outlook sign-in works for SharePoint unchanged - only the requested scope differs - so no separate sign-in is needed. Two templated audiences:

| audience | resource | use |
| --- | --- | --- |
| `sharepoint` | `https://<tenant>.sharepoint.com` | site collections / content (the token is valid for every `/sites/...` and `/teams/...` under the host) |
| `sharepoint-admin` | `https://<tenant>-admin.sharepoint.com` | tenant admin CSOM / REST (site-collection admins, tenant settings) |

A token's audience is the **host**, not a specific site - so one `sharepoint` token works across all site collections, while tenant-admin cmdlets need the separate `sharepoint-admin` host.

The `<tenant>` host prefix (the tenant's initial `.onmicrosoft.com` name, e.g. `contoso365`) isn't derivable from your email domain or tenant GUID. owa-piggy resolves it for you: on first use it mints a Graph token, reads the hostname from `GET /sites/root`, and persists it as `OWA_SHAREPOINT_TENANT` on the profile - every later call skips the round-trip. You can also set it explicitly:

```sh
owa-piggy --audience sharepoint                          # content host, tenant auto-resolved + persisted on first use
owa-piggy --audience sharepoint-admin                    # tenant admin host
owa-piggy --audience sharepoint --sharepoint-tenant contoso365   # set explicitly (also persists via setup/profiles new)
owa-piggy profiles new admin --email me@contoso.com --sharepoint-tenant contoso365

# Inspect the token's audience and scopes (look for Sites.FullControl.All):
owa-piggy debug --audience sharepoint-admin | grep -i scp

# Tenant admin REST call - e.g. read a site collection's owner:
TOKEN=$(owa-piggy --audience sharepoint-admin)
curl -s -H "Authorization: Bearer $TOKEN" \
  -H "Accept: application/json;odata=nometadata" \
  "https://contoso365-admin.sharepoint.com/_api/web/title"
```

Whether you get tenant-admin capability (e.g. `Sites.FullControl.All` in the token's `scp` claim) depends on the FOCI client's pre-consented delegated permissions **and** your directory roles - check with `owa-piggy debug --audience sharepoint-admin`.

### Playwright browser tests

Use the signed-in Edge sidecar to produce Playwright storage state:

```sh
owa-piggy storage-state --profile work --url https://contoso.sharepoint.com/ > state.json
```

Repeat `--url` for each HTTPS host to visit. The output contains cookies for
those hosts and Microsoft sign-in, but no local storage. Treat the output file
as a credential: it contains live session cookies. If sign-in is required,
run `owa-piggy reseed --profile work --visual` first. Cookies without a CDP
SameSite value are exported as `Lax`, Playwright's default.

### PnP PowerShell

Pass the token straight into `Connect-PnPOnline -AccessToken` - no app registration or `-ClientId` needed. Match the audience to the URL host: `sharepoint-admin` for tenant cmdlets, `sharepoint` for site work.

```powershell
# Tenant admin
Connect-PnPOnline -Url "https://contoso365-admin.sharepoint.com" -AccessToken (owa-piggy --audience sharepoint-admin)
Get-PnPTenantSite | Select-Object Url, Owner

# One content-host token reused across many site collections (~60 min lifetime; re-mint when it expires)
$token = owa-piggy --audience sharepoint
foreach ($u in Get-Content ./legacy-sites.txt) {
    Connect-PnPOnline -Url $u -AccessToken $token
    Add-PnPSiteCollectionAdmin -Owners "svc-admin@contoso.com"
}
```

Pure CSOM/REST cmdlets work with the SharePoint token; the few Graph-backed PnP cmdlets need a separate `owa-piggy --audience graph` connection instead.

---

## How?

OWA (One Outlook Web) is registered in Azure AD as a public SPA client with ID `9199bf20-a13f-4107-85dc-02114787ef48`. Public clients require no client secret. SPA refresh tokens live in your browser's `localStorage` and can be exchanged at Microsoft's standard OAuth2 token endpoint - the only requirement is that the request includes the `Origin` header AAD expects for SPA clients.

The token comes back with a broad set of delegated scopes: `Calendars.ReadWrite`, `Mail.ReadWrite`, `Files.ReadWrite`, and more. OWA is also a FOCI (Family of Client IDs) member, so the same refresh token works against `outlook.office.com`, `graph.microsoft.com`, and other Microsoft first-party APIs.

| Token         | Lifetime                                                           |
| ------------- | ------------------------------------------------------------------ |
| Access token  | ~60-90 min from issue                                              |
| Refresh token | 24h sliding window (rotates on use) AND 24h absolute hard-cap from original sign-in |

The sliding window renews on every exchange. The hard-cap does not - after 24h AAD returns `AADSTS700084` and the token is unrecoverable via rotation. The launchd agent handles the sliding window; `owa-piggy reseed` handles the hard-cap.

The rotated refresh token is saved automatically to `~/.config/owa-piggy/profiles/<alias>/config.json` after every exchange (only when the token originally came from the config file - env-only callers keep env-only semantics and get a rotation notice on stderr). A single shared LaunchAgent keeps the sliding window fresh for whichever profiles you opt in:

```sh
owa-piggy profiles schedule default     # add 'default' to the hourly schedule
owa-piggy profiles unschedule default   # remove it again
```

There is **one** LaunchAgent for the whole tool (`com.damsleth.owa-piggy.scheduled`), so macOS's Login Items & Extensions shows a single row no matter how many profiles you run. Which profiles it actually reseeds is the `OWA_SCHEDULED` set in `profiles.conf`, read at run time - so scheduling/unscheduling a profile is a pure config edit that never re-pokes launchd (and never re-prompts for background-item approval). You can also toggle the schedule from the `owa-piggy profiles` TUI (`l` / `u`).

The agent runs hourly via `launchd`'s `StartCalendarInterval` and, unlike cron, fires on wake for any hour that was missed while the Mac was asleep - so an overnight-closed laptop still rotates each scheduled profile's token before the 24h sliding window closes.

---

## Automated reseed (24h hard-cap recovery)

Because hourly rotation only keeps the sliding window alive, you still hit `AADSTS700084` after 24h of continuous use. `owa-piggy reseed` is the automated recovery path - it drives a sidecar Edge profile via the Chrome DevTools Protocol, extracts a fresh FOCI refresh token from MSAL's localStorage, and pipes it into `owa-piggy setup`.

One-time setup of the sidecar profile (per alias):

```sh
alias=default   # or work, personal, client-x ...
dir="$HOME/.config/owa-piggy/profiles/$alias/edge-profile"
mkdir -p "$dir"
/Applications/Microsoft\ Edge.app/Contents/MacOS/Microsoft\ Edge \
  --user-data-dir="$dir" \
  https://outlook.cloud.microsoft
# sign in, then close Edge
```

Thereafter:

```sh
owa-piggy reseed --profile $alias
```

The scraper detects stale caches (ID token JWT `iat` > 23h old), forces a Page.reload if MSAL gets wedged, and if session cookies have also expired it reopens Edge visibly so you can sign in interactively and then scrapes again automatically. When things work the whole thing is silent and takes a second or two.

The `AADSTS700084` error message from the normal flow also prints `hint: run owa-piggy reseed` so you don't need to remember the recipe.

### Mechanism hierarchy

Five token-acquisition mechanisms, ordered from least to most intrusive.
`setup --email` / network capture is the preferred path for new profiles
because it works with encrypted MSAL caches. The legacy localStorage scraper
remains as a compatibility backend for older paste-flow profiles. `owa-piggy`
walks this ladder so the silent paths run first and you only see a browser
window when nothing cheaper works.

| # | Mechanism | When it runs | Where |
|---|-----------|--------------|-------|
| 1 | Pure HTTP `POST /oauth2/v2.0/token` (curl-equivalent) | Every `owa-piggy token` call. Trades RT for AT; AAD also rotates the RT in the response. | `owa_piggy/oauth.py` |
| 2 | Headless Edge - legacy MSAL scrape | `reseed` for profiles **without** `OWA_AUTH_MODE=capture`. Defaults to `--headless=new`, reads MSAL `localStorage`. | `scripts/reseed-from-edge.sh` (`HEADLESS=1`) |
| 3 | Headless Edge - network capture via CDP | `reseed` for profiles with `OWA_AUTH_MODE=capture` (encrypted MSAL cache, e.g. Okta-federated). Intercepts the `/oauth2/v2.0/token` response off the wire. | `owa_piggy/capture.py` (default headless) |
| 4 | Offscreen non-headless Edge | Fallback when headless never reaches the SPA. Edge starts windowless (`--no-startup-window`); the capture tab is created over CDP and pushed off the screen edge and minimized in the same breath, so the window exists onscreen for a CDP round-trip rather than for the reseed. macOS clamps every offscreen coordinate back onto the display, so minimized is the only real hiding place. | `OWA_RESEED_HEADLESS=0` or `OWA_CAPTURE_HEADLESS=0`; automatic on `headless_blocked`, and the automatic choice expires after 24h |
| 5 | Visible Edge | TTY only. Triggered when sidecar cookies expired or AAD rejected the scraped RT (AADSTS700084 after scrape). | `visible_signin()` / `capture.capture_signin()` |

Only step 1 runs continuously. Steps 2-5 fire on `owa-piggy reseed`, which is needed when the RT itself is dead (24h SPA hard-cap). Under `launchd` (no TTY) step 5 is never reached - the reseed bails with an error logged to the per-profile `refresh.log` and the user must re-run interactively. The `headless_blocked` status that drops the flow to step 4 is a misnomer kept for compatibility: it fires when Edge is still on a blank document 15s after launch, which in practice means a cold start over a large sidecar profile dir far more often than it means tenant policy.

---

## Remote runners (opt-in)

By default a refresh token never leaves this machine. A profile opts in with
`OWA_MODE` in its settings: `client` (the default, and what an absent setting
means), `vps`, `cf`, or `vps,cf`. Nothing changes for a profile without a mode.

```sh
owa-piggy mode --profile work vps,cf     # set (no value prints it)
owa-piggy push --profile work --dry-run  # profile, target, sizes; sends nothing
owa-piggy push --all                     # every profile whose mode is not client
```

`push` only reads the profile; it never refreshes or reseeds. A `client`
profile is never sent, even with `--profile` (it says so and exits 0). Output
is one line per profile and target, never a token; the exit code is non-zero if
any target failed. `setup --mode <m>` sets the mode once setup succeeded.

- `vps`: `rsync` of that profile's `config.json` (the refresh token and
  settings; never `cache.json` or the Edge profile) to
  `$OWA_PUSH_VPS/<profile>/config.json`. `OWA_PUSH_VPS` is any rsync
  destination, e.g. `owa-push:`, so your `~/.ssh/config` picks host and key (a
  key restricted with `rrsync` works). rsync writes a temp file and renames it,
  so a reader on the VPS never sees half a file.
- `cf`: `POST $OWA_PUSH_CF_URL/ingest/accounts` with `Authorization: Bearer
  $OWA_PUSH_CF_TOKEN`, one krok mailbox account per
  profile: `alias` (the profile name, or the profile setting `OWA_PUSH_CF_ALIAS`),
  `provider` (`msal` or `google`; other providers are skipped), `client_id`,
  `refresh_token`, and when set `email`, `tenant_id`, `origin`, `client_secret`,
  `rt_issued_at`.

Only this machine reseeds, so keep `owa-piggy reseed` on its schedule and run
`push` after it. A remote runner uses the pushed profile with
`OWA_AUTO_RESEED=0`: when the token expires `owa-piggy token` fails at once
with the AAD error and a non-zero exit instead of opening a browser, and the
runner waits for the next reseed and push.

On the remote host, enable each pushed profile once: `push` copies only
`config.json`, and a profile missing from that host's `profiles.conf` is
disabled (`owa-piggy profiles` toggles it). Each push replaces the remote copy,
including a token the runner has rotated since; the token from this machine
still refreshes.

## Tailnet hub (opt-in)

One always-on host can hand access tokens to your other devices over your
tailnet, so those devices hold no refresh token. The host (the "hub") is a
remote runner as described above: it gets its profiles from `push` and never
opens a browser.

On the hub:

```sh
export OWA_SERVE_TOKEN="$(openssl rand -hex 32)"   # the shared secret; keep it
export OWA_SERVE_PROFILES=work,home                # nothing is served unless named
owa-piggy serve --bind "$(tailscale ip -4)"        # port 8377; --port changes it
```

`serve` refuses to start without a secret of at least 32 characters, without
a profile list, or on every interface (`0.0.0.0`). The default bind is
`127.0.0.1`. To keep it running, use a service unit, for example
`~/.config/systemd/user/owa-piggy-hub.service`:

```ini
[Unit]
Description=owa-piggy tailnet hub
After=tailscaled.service

[Service]
EnvironmentFile=%h/.config/owa-piggy/hub.env
ExecStart=%h/.local/bin/owa-piggy serve
Restart=on-failure
RestartSec=10
# owa-piggy exits 143 on SIGTERM; without this a stop is logged as a failure.
SuccessExitStatus=143

[Install]
WantedBy=default.target
```

`hub.env` (mode `0600`) holds `OWA_SERVE_TOKEN`, `OWA_SERVE_PROFILES` and
`OWA_SERVE_BIND`.

On each client device, install `owa-piggy` and set two variables:

```sh
export OWA_REMOTE=http://hub.example.ts.net:8377
export OWA_REMOTE_TOKEN=<the hub's OWA_SERVE_TOKEN>
```

`owa-piggy token`, `decode`, `remaining` and `profiles` (list only) then ask
the hub. owa-tools and owa-tui need no change: they call `owa-piggy token
--json` and `owa-piggy profiles --json`. Commands that need local profiles
(`setup`, `reseed`, `status`, `clients`, ...) are refused while `OWA_REMOTE` is
set.

A Windows device works as a client in remote mode only (`pip install` from
this repository); local profiles, setup and reseed need macOS or Linux.

Limits:

- The hub never reseeds for a remote request. When a refresh token has
  expired the client gets the AAD error and the hub's exit code, and it stays
  that way until the laptop reseeds and pushes.
- PIM tokens are never served.
- `--no-cache` and `--sharepoint-tenant` are not sent to the hub.
- A profile's Edge sidecar cannot be driven from a client: `edge_dir` is empty
  in `profiles --json`, so `owa-swodp` works only on the machine with the
  sidecar.
- The traffic is plain HTTP inside the tailnet's encryption. Do not expose the
  port outside the tailnet. See SECURITY.md.

## Diagnostics

```sh
owa-piggy status --profile work
```
```
profile:      work
authtoken:    expires 2026-04-20T11:46:51Z (1h24m)
refreshtoken: expires 2026-04-21T09:30:00Z (22h38m)
audience:     graph (https://graph.microsoft.com)
scopes:       default(26)
launchd:      true
```

Without `--profile`, `status` probes every configured profile concurrently and reports them in a stanza per alias (in configuration order). Prints `no valid token` (exit 1) and an `ERROR:` line on stderr if the live probe fails for a profile. The refresh-token expiry is the 24h hard-cap, computed from `OWA_RT_ISSUED_AT` which is stamped on `setup` and `reseed` (setups from before this field landed will show `unknown` until the next reseed). `scopes:` collapses to `default(N)` for the default scope set; an explicit `--scope` request prints the granted scope list verbatim. `launchd:` shows whether a per-profile LaunchAgent is bootstrapped.

`owa-piggy status --json` returns a machine-readable shape for scripts and companion tools: one object per profile with `state` (`ok|fail|disabled`), `access_token.expires_at`, `refresh_token.expires_at`, and `hints[]`.

```sh
owa-piggy debug
```

Full triage dump: config file state, RT shape, live exchange probe, access-token claims (aud/scp/exp/iat), launchd agent status (`gui/<uid>/<label>` bootstrap, runs, last exit code), PATH install, Edge sidecar profile presence, reseed script discoverability.

---

## Security model

This tool deliberately operates within the boundaries of what Microsoft allows for public SPA clients:

- **No credentials stored in Azure** - there is no app registration to compromise
- **Delegated permissions only** - the token acts as you, with your existing access, nothing more
- **Standard OAuth2 token exchange** - no browser automation in the hot path, no cookie theft, no undocumented APIs
- **Your session, your token** - the refresh token is the same one OWA already stores in your browser; this tool just makes it usable from the terminal

The token is scoped to your user identity. A password change or admin revocation invalidates it immediately - the same as it would in the browser.

See [SECURITY.md](SECURITY.md) for the full threat model and known failure modes.

Per-profile config lives at `~/.config/owa-piggy/profiles/<alias>/config.json`, mode 0600: the profile's settings plus the other services it signs in to.

```json
{
  "version": 2,
  "settings": {
    "OWA_REFRESH_TOKEN": "1.AQ...",
    "OWA_TENANT_ID": "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
    "OWA_RT_ISSUED_AT": "2026-04-19T10:15:00Z"
  },
  "clients": [
    {"name": "teams", "client_id": "5e3ce6c0-...", "enabled": true,
     "refresh_token": "...", "capture_url": "https://teams.cloud.microsoft/"},
    {"name": "swodp", "enabled": true}
  ]
}
```

`owa-piggy clients enable|disable <name>` toggles a client without forgetting its token: a disabled client is not used for minting, not captured on reseed, and drops out of the profile's `services` (so owa-tools `-A` skips it). Every write is a locked read-modify-write, so concurrent token rotations can't overwrite each other. The dashboard's `c` key edits a copy, validates it, and merges only what you changed. Profiles from before 1.3 (`config` + `clients.json`) must run owa-piggy 1.3.x once, which migrates them and keeps the old files as `*.v1.bak`; delete those once everything works.

Google profiles with an OAuth client ID and secret show a read-only `gauth` client in the dashboard and profile list. The entry comes from profile settings and is not stored in `clients[]`. Edit the profile config to change it. `status --json` shows the authentication method and any scopes returned by the live refresh.

A small registry at `~/.config/owa-piggy/profiles.conf` tracks which profiles exist and which is the default.

Writes are atomic (temp file + fsync + rename) so a crash mid-rotation cannot corrupt the only live token. Environment variables take precedence over the config file:

- `OWA_REFRESH_TOKEN`, `OWA_TENANT_ID` - override the corresponding config values (when `OWA_REFRESH_TOKEN` is env-supplied, rotated tokens are kept env-only and not written back to disk)
- `OWA_CLIENT_ID` - override the default OWA client ID (set automatically when capturing a non-FOCI client's token, e.g. Azure DevOps). Prefer `setup --with-client` for the normal case: it keeps the extra client's token *inside* the identity's profile (see [One identity, several clients](#one-identity-several-clients)) instead of splitting the user across two profiles.
- `OWA_CAPTURE_URL` - point the capture/reseed sidecar at a non-OWA SPA so its bound refresh token is grabbed off the wire instead of OWA's. Use for non-FOCI clients (e.g. the Azure DevOps app) whose RT the FOCI client cannot mint itself (AADSTS65002 preauth wall). Persisted on the profile so scheduled reseeds rotate the *same* client's token; env wins for ad-hoc runs.
- `OWA_ORIGIN` - override the `Origin` header used in the token exchange. Auto-derived per client; set automatically alongside `OWA_CLIENT_ID` / `OWA_CAPTURE_URL` when capturing a non-FOCI client so the exchange replays under the minting origin.
- `OWA_DEFAULT_AUDIENCE` - change the default audience (a short name from `owa-piggy audiences` like `outlook`, or a full https URL). Command-line `--audience` / `--scope` still wins. A profile bound to a non-default `OWA_CLIENT_ID` implies its own default: the Azure DevOps client defaults to `devops`, the Teams web client to `teams`, so `owa-piggy token --profile nc-ado` and `--profile dno-teams` need no `--audience` at all. Only the graph fallback is replaced - every explicit tier above still wins.
- `OWA_PASSWORD`, `OWA_TOTP_SECRET` - written by `owa-piggy creds --op-item <item>` (never by hand): the account password and the base32 seed behind its one-time password, copied from 1Password via `op`. With both set, a scheduled reseed that finds the sidecar session dead signs in itself (password, verification code, stay signed in) instead of backing off. Opt-in per profile, and a real trade - see SECURITY.md. `creds --clear` removes them.
- `OWA_MODE` - per-profile, set with `owa-piggy mode`: `client` (default), `vps`, `cf` or `vps,cf`. Only `push` reads it. See "Remote runners".
- `OWA_PUSH_VPS`, `OWA_PUSH_CF_URL`, `OWA_PUSH_CF_TOKEN` - environment for `push`: the rsync destination for `vps`, and the krok URL and ingest bearer for `cf`. `OWA_PUSH_CF_ALIAS` (a profile setting) names the krok account when it differs from the profile name.
- `OWA_AUTO_RESEED=0` - make `owa-piggy token` fail at once on an expired refresh token instead of reseeding through Edge (for remote runners).
- `OWA_SERVE_TOKEN`, `OWA_SERVE_PROFILES`, `OWA_SERVE_BIND`, `OWA_SERVE_PORT` - environment for `serve` on the hub: the shared secret (32+ characters), the comma-separated profiles it serves, and the listen address (default `127.0.0.1`) and port (default `8377`). See "Tailnet hub".
- `OWA_REMOTE`, `OWA_REMOTE_TOKEN` - on a client device: the hub's URL and secret. Setting `OWA_REMOTE` puts `owa-piggy` in remote mode.
- `OWA_SHAREPOINT_TENANT` - SharePoint tenant name (the `.onmicrosoft.com` prefix, e.g. `contoso365`) used to fill the `{tenant}` placeholder for the `sharepoint` / `sharepoint-admin` audiences. Auto-derived and persisted on first use; `--sharepoint-tenant` overrides it. See [SharePoint](#sharepoint-tenant-admin).
- `OWA_PROFILE` - select the active profile, overriding `OWA_DEFAULT_PROFILE`. Equivalent to `--profile <alias>`.
- `OWA_AUTH_MODE` - stamped on the profile config by `setup` (`scrape` for legacy MSAL paste flow, `capture` for the network-capture flow used by encrypted-MSAL / Okta-federated tenants). `reseed` branches on this to pick the right mechanism.
- `OWA_EMAIL` - account hint stamped on the profile when `setup --email` is used; reseed validates captured tokens against it.
- `OWA_RT_ISSUED_AT` - ISO-8601 timestamp written on every `setup` / `reseed`. Drives the refresh-token hard-cap calculation in `status`.
- `OWA_RESEED_HEADLESS=0`, `OWA_CAPTURE_HEADLESS=0` - escape hatches for tenants whose Conditional Access blocks headless Edge. Drop the reseed/capture flow to an offscreen non-headless window (mechanism step 4 in the hierarchy table above). Set in the environment these are permanent; the same key written into a profile config by an automatic fallback carries `OWA_CAPTURE_HEADLESS_AT` and is retried headless once it is a day old.
- `OWA_CAPTURE_HEADLESS_AT` - timestamp on an automatically-persisted `OWA_CAPTURE_HEADLESS=0`. A fallback that succeeded once must not pin the profile to a visible browser window forever, so the preference expires 24h after this stamp and is cleared when headless works again.

---

## Multiple profiles

owa-piggy supports multiple independent tenants / identities via named profiles. Each profile gets its own config, access-token cache, Edge sidecar userdata dir, and launchd job, so a broken reseed on one profile does not knock out the others.

```sh
owa-piggy setup --profile work                # create a new profile
owa-piggy setup --profile personal            # ...and another
owa-piggy --profile work                      # raw token for 'work'
OWA_PROFILE=work owa-piggy                    # same, via env
owa-piggy tui                                 # dashboard: profiles + live token freshness
owa-piggy profiles                            # same dashboard on a TTY (explicit name: tui)
owa-piggy profiles list                       # non-interactive list (scripts, CI)
owa-piggy profiles list --json                # machine-readable registry
owa-piggy profiles set-default work           # change the default pointer
owa-piggy status --profile personal           # health check, per profile
owa-piggy reseed --profile work               # recover one profile after 24h
owa-piggy reseed --profile work --visual      # same, in a visible window (MFA / passkey)
owa-piggy reseed --all [--visual]             # every enabled profile, in parallel
owa-piggy creds --profile work --op-item "work m365"   # password+TOTP from 1Password, for unattended sign-in
owa-piggy profiles delete personal            # remove a profile (config + Edge)
owa-piggy profiles schedule work              # add 'work' to the shared hourly agent
owa-piggy profiles unschedule work            # stop auto-reseeding 'work'
```

`owa-piggy tui` is the one-screen answer to *"are my tokens fresh, and if not, fix it"*: a profile list with single-key actions (toggle, set-default, schedule, add/delete, reseed, edge, capture mode, edit config) plus a live freshness column from a `status` probe of every profile — green `fresh 58m`, yellow `expiring 4m`, red with the fix hint when a profile needs a reseed. Reseeding (`r`/`R`), toggling, and adding re-probe automatically; `g` forces a refresh. A capture-mode column shows whether this profile's silent reseed runs `headless` or with a (minimized, offscreen) `visible` Edge window; `h` pins the other mode, and a leading `~` means nobody pinned it - the value is the default or the fallback's self-expiring preference. `c` opens a copy of the profile's `config.json` in `$EDITOR` for everything the dashboard has no key for (validated, and only your changes are merged back). One column per service the profile can sign in to (`owa teams ado halo swodp kova pim`, plus any other client a profile holds): `●` green in use, `●` yellow added but needing attention (not captured yet, or an SPA token older than 24h), `○` disabled with its token kept, `·` not added. `←`/`→` moves a cell cursor onto a service; there `space` enables/disables it, `a` adds it (asking for the org URL where one is needed, prefilled from another profile), `e` edits its URL, `d` removes it, `r` captures just that service. On the first column every key keeps its profile meaning. Probing is network-bound, so the screen paints a `probing...` skeleton first, then fills in results. Bare `owa-piggy profiles` on a TTY opens this same dashboard — `tui` is just the explicit, discoverable name for it. For scripts and CI, use `profiles list` (offline, no probe) or `status --json`.

Selection precedence when `--profile` is omitted: `OWA_PROFILE` env var > `OWA_DEFAULT_PROFILE` in `profiles.conf` > lone profile on disk > `default` on fresh installs. If multiple profiles exist but none is marked default, the command errors out rather than guessing.

### One identity, several clients

A profile is a **user**, not a (user, client) pair. Most audiences are reachable
with the FOCI refresh token captured from OWA, but some endpoints authorize on
the token's `appid` rather than its scopes:

| Endpoint | Refuses | Wants |
| --- | --- | --- |
| `teams.microsoft.com/api/authsvc/v1.0/authz` (mints the Skype token, and with it chatsvc / middle tier / trouter) | `410 ApiRestricted` for every other client | Teams web app |
| Azure DevOps APIs | `AADSTS65002` preauth wall | Azure DevOps app |

An OWA-minted `api.spaces.skype.com` token is therefore perfectly valid *and*
useless at authsvc. The audience is reachable; the client is not. So a profile
keeps its FOCI token in `config.json` `settings` and any extra client-bound
refresh tokens in the same file's `clients` array, all captured through the one Edge sidecar session that
profile already owns — one sign-in, one identity, several minting clients.

Setting one up is a conversation, not a flag list. `setup` asks on a TTY:

```
$ owa-piggy setup --profile nc
[nc] email address for Edge sign-in capture (blank = paste flow): cj@example.com

Services for profile 'nc' - one browser sign-in each, same account:
  Outlook / Microsoft 365 is always included.
  Teams as well? (chats, presence, channels) [Y/n]
  Azure DevOps as well? [y/N] y
    org name or full URL: MyOrg
    -> https://dev.azure.com/MyOrg
```

Then it signs in to each in turn. An org name is enough for Azure DevOps - the
full `https://dev.azure.com/<org>/<project>/_workitems` shape is accepted too,
but nobody has to remember it.

Add or drop a service later without re-running setup:

```sh
owa-piggy clients --profile nc              # what this profile can mint
owa-piggy clients add teams --profile nc    # sign in to one more, now
owa-piggy clients add devops=MyOrg --profile nc
owa-piggy clients remove devops --profile nc
owa-piggy clients --profile nc --json       # for scripts
```

Every prompt has a flag, so scripts and CI stay non-interactive - and a piped
or non-TTY `setup` never asks anything:

```sh
owa-piggy setup --profile dno --email kim@example.com \
    --with-client teams --with-client devops=MyOrg

owa-piggy token --profile dno --audience teams    # minted by the Teams client
owa-piggy token --profile dno --audience graph    # minted by the OWA client
```

The Teams client is attempted by default (its sign-in URL is the same for every
tenant); a tenant that cannot mint it drops the declaration again rather than
paying a capture timeout on every reseed. Azure DevOps must be named explicitly
because its sign-in URL is org-specific.

`reseed` rotates every declared client after the FOCI token, opening each
recorded URL in turn — so a profile with OWA + Teams + an ADO org refreshes all
three. A client that fails is skipped with a warning and keeps its previous
token; it never fails the reseed.

The parent's sidecar may not have signed in to a folded client's site (those
cookies lived in the old profile's Edge dir). That client reports `reauth` on
the next reseed and keeps its existing token; `owa-piggy edge --profile <alias>`
plus one visit to the site fixes every later rotation.

Profiles that predate this — a separate `nc-ado` or Teams profile for the same
person — were folded in by earlier releases: the token moved into the parent's
`clients.json` and the old alias became a pointer (`OWA_FOLDED_INTO`), so
`--profile nc-ado` still works and routes to the ADO client from `nc`.

There is a single shared launchd agent (`com.damsleth.owa-piggy.scheduled`) that reseeds the `OWA_SCHEDULED` set, so macOS's Login Items & Extensions shows one row regardless of profile count. Add profiles to the schedule with `owa-piggy profiles schedule <alias>` (or the `profiles` TUI).

---

## Caveats

- **Seed from Microsoft Edge.** Edge integrates with Microsoft's native SSO broker and stores a real FOCI refresh token (`1.AQ...`) in MSAL's cache `.secret` field. Plain Chromium browsers (Vivaldi, Brave, Chrome) fall back to a lighter flow that stores a session-bound opaque token at `.data` which AAD rejects as malformed (`AADSTS9002313`). That's also why those browsers log you out of OWA more often - the session token has a shorter fuse.
- Requires an account with OWA access (Microsoft 365 / Exchange Online)
- Uses a Microsoft first-party client ID - fine for personal tooling, not for production services or anything you'd ship to other users
- Refresh tokens are bound to your session; admin revocation or a password change will invalidate them
- `owa-piggy reseed` is macOS + Edge specific (uses `--user-data-dir` profile isolation and Chrome DevTools Protocol). The manual `setup` flow works everywhere.

## Disclaimer

```
This is a personal CLI tool for people who understand OAuth tokens and their risks.
If you don't know why storing a refresh token on disk might be a bad idea you should not use this.
```

## PIM audience (unreleased)

The `pim` audience uses a separate Microsoft Graph Command Line Tools native-client sign-in for delegated
`RoleManagement.ReadWrite.Directory`. Set it up explicitly for one existing
Microsoft profile:

```bash
owa-piggy clients add pim --profile work --browser
owa-piggy status --audience pim --profile work --json
owa-piggy token --audience pim --profile work --json
```

Complete the interactive browser sign-in with that profile's account. The
loopback callback is protected with PKCE, state, and nonce checks. Omit `--browser`
for device-code sign-in. The broker checks the returned tenant, identity, client, and permission
before saving the native refresh token in the profile's `clients.json` (0600).
Ordinary Graph and Outlook tokens retain their existing routing. PIM has no
fallback to the OWA credential, and browser reseeding excludes this native client.
If native authentication expires, repeat `clients add pim`.

`token --no-cache` bypasses the access-token cache and performs a fresh exchange.
Token output contains credentials; `status --json` reports health without tokens.
Native refresh tokens do not have the OWA SPA's fixed 24-hour expiry, so their
expiry is reported as unknown. Tenant revocation and sign-in policies still apply.

Conditional Access can block device-code sign-in even for a PIM-eligible account.
Error 53003 means Conditional Access denied the request; the Entra sign-in log
identifies the policy. An unregistered device in the error details alone does
not identify that policy. See [Microsoft's troubleshooting guide](https://learn.microsoft.com/en-us/entra/identity/conditional-access/troubleshoot-conditional-access).
The browser flow can also require device enrollment under tenant policy.
This flow has offline test coverage; live token issuance and PIM API access remain
unverified in the target tenants.
