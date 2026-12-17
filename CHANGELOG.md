# Changelog

All notable changes to owa-piggy are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html)
(0.x: minor = user-visible change, patch = fix/polish).

Releases before v0.12.0 are recorded only in the annotated git tags
(`git tag -n99`).

## [Unreleased]

## [1.9.0] - 2026-12-17

### Added

- `owa-piggy mode [--profile <alias>] [client|vps|cf|vps,cf]` shows or sets a
  profile's `OWA_MODE`, which says whether its refresh token may be copied to
  remote runners. Absent means `client`: nothing changes for a profile that
  never sets it. `setup --mode <m>` sets it after a successful setup.
- `owa-piggy push [--profile <alias> | --all] [--dry-run]` copies the token of
  profiles whose mode is not `client` to a VPS (`rsync` of `config.json` to
  `$OWA_PUSH_VPS/<profile>/`) and/or a krok Worker (`POST /ingest/accounts`,
  `OWA_PUSH_CF_URL` + `OWA_PUSH_CF_TOKEN`). It never prints a token and never
  refreshes or reseeds. A remote runner runs with `OWA_AUTO_RESEED=0`.

- `owa-piggy serve` runs an opt-in tailnet hub: other devices get access tokens
  from one host over HTTP instead of holding refresh tokens. It needs a shared
  secret (`OWA_SERVE_TOKEN`, 32+ characters) and a profile list
  (`OWA_SERVE_PROFILES`); it serves nothing by default, never returns a refresh
  token, never serves PIM, never reseeds for a remote request, and refuses to
  listen on every interface.
- Remote mode: with `OWA_REMOTE` and `OWA_REMOTE_TOKEN` set, `token`, `decode`,
  `remaining` and `profiles` (list only) ask the hub; commands that need local
  profiles are refused. owa-tools and owa-tui work unchanged on such a device.
  The package now imports on Windows, for remote mode only.

### Changed

- The README, interactive dashboard, and macOS launcher use the new pixel snout identity.

## [1.8.3] - 2026-12-04

### Added

- Google OAuth client credentials appear as a read-only `gauth` client in the
  dashboard, profile list and JSON status. JSON status includes granted scopes
  when the refresh response supplies them.

## [1.8.2] - 2026-12-02

### Fixed

- `storage-state` no longer fails with `TimeoutError` on heavy pages (such as
  a SharePoint site still loading): a page that answers the readiness check
  late counts as not ready yet, and polling continues until the deadline.
- A CDP call that times out never cuts a reply frame in half, so reusing the
  sidecar session after a timeout can't misread the next reply.

## [1.8.1] - 2026-12-02

### Fixed

- The release workflow builds the macOS binary on `macos-latest`. GitHub
  retired the `macos-14` runner, so the v1.8.0 binary job failed and its
  GitHub Release was never created (PyPI and Homebrew got 1.8.0 as normal).
  1.8.1 has no code changes; it brings back the GitHub Release with binaries.

## [1.8.0] - 2026-12-02

### Removed

- Python 3.9 support. owa-piggy now needs Python 3.10 or newer: 3.9 is past
  end of life, and GitHub's `ubuntu-latest` runners no longer ship it, so the
  3.9 CI and release gates could not run.

### Fixed

- Lint, formatting and type errors in `storage-state`.

1.8.0 is the first PyPI release with the changes listed under 1.7.0. The
v1.7.0 tag exists, but its release workflow stopped at the 3.9 gate, so it was
never published to PyPI or as a GitHub Release (Homebrew briefly installed it).

## [1.7.0] - 2026-12-02

### Changed

- `reseed --all` reseeds every profile at once, one child process each,
  instead of one after another. The hourly `reseed --scheduled` agent
  stays sequential. Output lines are
  tagged `[alias]`, and a per-profile ok/FAILED summary closes the run.

### Added

- `owa-piggy storage-state --profile <alias> --url <https-url> [--url ...]`
  turns a profile's Edge sidecar sign-in into Playwright `storageState` JSON
  on stdout, so browser tests can reuse it without MFA. It visits each URL
  headless under the sidecar lock and prints only the cookies those URLs
  would get plus the Microsoft sign-in cookies. A URL that ends on a sign-in
  page fails with the `reseed --visual` hint. The output is a live session:
  treat it like a token (see SECURITY.md).
- `owa-piggy creds --op-item <1Password item>` stores a profile's password
  and TOTP seed (0600, next to the refresh token). With them, an unattended
  reseed whose sidecar session has died signs back in on its own - password,
  verification code, stay signed in - instead of waiting for `setup`. Opt-in
  per profile; `creds --clear` forgets them. See SECURITY.md.
- `reseed --visual` signs in through a visible Edge window instead of
  headlessly, also past the unattended back-off: the way back in for a
  capture profile whose session needs MFA or a passkey. `reseed --all
  --visual` opens one window per profile, all at once.
- `OWA_EDGE_PATH` (env or `profiles.conf`) picks the Edge binary the
  sidecars run, e.g. Edge Dev; stable Edge stays the default. AAD rejects a
  sidecar session created in another channel (AADSTS50058), so run
  `owa-piggy reseed --profile <alias> --visual` once after switching. On
  macOS, a Dock click while a hidden stable-Edge capture runs can reopen
  into that invisible instance; wait for the capture to finish.
- `mscloud` audience for MS Cloud / Windows 365.

### Fixed

- The Teams client is captured at `https://teams.cloud.microsoft/` instead
  of `teams.microsoft.com`, which now only redirects there. Profiles that
  stored the old URL switch over on their next reseed. The token-exchange
  `Origin` is unchanged.
- No more "Restore pages" bubble in `--visual` and `owa-piggy edge` windows.
  Capture Edges are always killed, which left the sidecar profile marked as
  crashed; owa-piggy now marks it cleanly closed before each launch.
- Sidecars keep session-cookie sign-ins across reseeds. Chromium drops
  every cookie without an expiry at a launch that follows a clean exit, so
  tenants whose sign-in lives in one (no persistent browser session, or an
  Okta-federated IdP) lost it every run: hourly Okta Verify pushes, even
  right after `reseed --visual`. Every capture now gives its session
  cookies an expiry before Edge stops; the server's own session lifetime
  still applies.
- Sidecar profiles shrink from about 1 GB to 300-500 MB. Every reseed now
  deletes what a sidecar never needs (history, GPU and shader caches,
  metrics, and Edge's on-device models, Wallet, Shopping and Widevine
  components), and launches pass `--disable-component-update` so those
  stay gone. Service-worker storage is pruned past 320 MB instead of
  500 MB, and the disk cache cap drops from 100 MB to 32 MB. Cookies,
  Local Storage, IndexedDB and extensions are kept.
- A running reseed no longer starves `owa-piggy token` (and the profiles
  TUI) on the same profile. Reseed released the Edge profile lock between
  clients and took it back at once, so a waiter never got a turn and failed
  with "another process is using the Edge profile". A process now pauses
  briefly after releasing so a waiter goes first, and the wait is 150s
  instead of 60s, enough to outlast one slow client capture.
- A capture that times out now says why when AAD refused the app's silent
  sign-in (e.g. `login_required: AADSTS50058 ...`, with the `--visual`
  command to fix it), instead of a generic "try non-headless" hint. With no
  refusal seen it says the app made no /token call, the normal miss.

## [1.6.1] - 2026-10-28

### Changed

- The curl installer installs owa-tools by default and only asks about
  owa-tui; `OWA_TOOLS=0` installs owa-piggy alone. The README leads with
  the suite install.
- Edge's "Restore pages" bubble is hidden in sidecar windows.
- GitHub Actions pins bumped to the latest releases (checkout v7,
  setup-python v7, setup-uv v10, upload-artifact v7, download-artifact v8,
  pypi-publish v1.14.3, action-gh-release v3). Dev dependencies were
  already current.

## [1.6.0] - 2026-10-19

### Changed

- The owa-tools / owa-tui offer now comes on the first interactive run of
  any command, not only after `setup`, and only once (marker:
  `~/.config/owa-piggy/.companions-offered`; the curl installer sets it).
  It needs stdin, stdout and stderr on a terminal, so `$(owa-piggy token)`
  and owa-tools' subprocess calls never prompt.

## [1.5.0] - 2026-10-19

### Added

- `curl -fsSL https://owa-piggy.dv.ms/install.sh | bash` installs
  owa-piggy with uv (or pipx), asks about owa-tools (recommended) and
  owa-tui (optional), and adds the tool directory to PATH. `OWA_TOOLS` and
  `OWA_TUI` answer the questions without a terminal.
- A successful interactive `setup` offers owa-tools and owa-tui when they
  are not on PATH. It stays silent without a TTY, and
  `OWA_PIGGY_NO_COMPANIONS=1` turns it off.

### Changed

- `install-owa-tools` installs with whichever of brew, pipx or uv installed
  owa-piggy, instead of always brew.

## [1.4.2] - 2026-10-16

### Fixed

- Sidecar Edge profiles no longer grow without bound (7 profiles had
  reached 13.6 GB). Every Edge launch caps the HTTP and code cache at
  100 MB; Chromium trims an existing oversized cache on the next run.
  Reseeds pull no extra data, since their working set is ~30 MB.
- A reseed now deletes the profile's Service Worker, WebStorage and
  component-download storage once together they pass 500 MB. Cookies and
  Local Storage are kept, so sign-in is unaffected. The next reseed
  re-downloads about 35 MB for a Teams profile, then returns to normal.
  The prune is skipped while an Edge window is open on the profile.
- CDP timeouts raise `TimeoutError` instead of `socket.timeout` on
  Python 3.9.

## [1.4.1] - 2026-10-12

### Added

- Dashboard `b` key: opens the highlighted service's page (its capture URL,
  or the profile's own app on the profile column) in that profile's
  signed-in sidecar Edge.

### Changed

- `profiles delete` on a TTY now asks before deleting, as documented.
  `profiles delete --json` (and `--agent`) needs `--yes`, like a non-TTY
  call, so a prompt never lands in the JSON output.
- `setup` refuses to switch an existing profile between Google and
  Microsoft; set the other provider up under a new alias.
- `setup` re-captures every declared client, not only newly added ones.
- Bound-client token rotation keeps the client's `rt_issued_at`, the same
  rule as the profile token, so the dashboard's 24h warning stays accurate.

### Fixed

- `clients --profile <alias> <verb>` targeted the default profile: the
  subcommand's own `--profile` default overwrote the parent's.
- Disabled profiles stay inert: the dashboard's per-service capture and add
  paths no longer launch Edge or sign in for them, and deleting the last
  enabled profile no longer re-enables a disabled one as the new default.
- A new profile's clients were not captured during setup when another
  profile was already registered.
- Interactive reseed validates the signed-in account before saving bound
  clients' tokens.
- The reauth-failure counter no longer writes back a refresh token that a
  concurrent call had rotated.
- An exported `OWA_REFRESH_TOKEN` neither reads nor writes the profile's
  access-token cache.
- Changing a client's sign-in host drops its old refresh token, so a Halo
  token is never sent to a different Halo host.
- Re-signing in to a disabled PIM client re-enables it.
- Google profiles now use the access-token cache.
- `scrape_edge.py` no longer prints a captured refresh token in its
  unexpected-result error.
- Malformed or non-object token and error responses (AAD, Google, Halo) and
  malformed cache entries fail cleanly instead of raising.
- A CDP command times out on schedule even while the page streams events.

## [1.4.0] - 2026-10-08

### Added

- `status` reports per-profile reseed health, separate from token expiry. A
  profile whose Edge sidecar session died keeps a valid refresh token for up
  to 24h, so `status` used to look healthy while the hourly reseed was
  already failing. `status --json` gains a `reseed` object (`state` is `ok`,
  `needs_signin`, `backed_off` or `unknown`, plus `fails`, `max_fails`,
  `last_attempt_at`, `last_success_at`); human `status` gains a `reseed:`
  line. Additive: existing fields and the single-profile stdout contract are
  unchanged. Failed unattended reseeds now also stamp `OWA_REAUTH_LAST_AT`.

### Changed

- **Breaking:** the tailnet capture appliance is renamed from trough to trau
  (Norwegian for trough), and its options follow: `setup --from-trau`,
  `--trau-tenant`, `--trau-sub` and `OWA_TRAU_URL` replace the `trough`
  spellings, which no longer work. The module is now `owa_piggy/trau.py`.
  Changelog entries below use the new name.
- The capture heartbeat and timeout name the client being rotated
  (`still waiting for teams token`) instead of the `/oauth2/v2.0/token`
  endpoint, which every client shares.

### Fixed

- Teams bound-client reseed no longer times out when Teams' own tokens are
  still fresh (e.g. right after using Teams in `owa-piggy edge`). Teams
  caches access tokens under `tmp.auth.v1.<oid>.Token.*` rather than MSAL's
  `|accesstoken|` keys, so the forced-refresh wipe removed nothing and Teams
  never called `/token`; the wipe now clears those entries too.
- `reseed` that fell back to interactive sign-in now captures the profile's
  bound clients (Teams, ...) in that same still-open window, before it
  closes. Previously the window closed after the first client and each bound
  client started over in a headless sidecar, where Teams' sign-in cannot
  finish, so it waited out the 60s timeout twice.

### Removed

- The one-shot pre-1.3 profile migration (`config` + `clients.json` ->
  `config.json`). A profile that never ran 1.3.x must pass through it once;
  until then it reads as unconfigured and prints a warning. The `*.v1.bak`
  backups are still covered by the permission audit.

## [1.3.1] - 2026-09-30

Same behavior as 1.3.0. The v1.3.0 tag failed the release workflow's
core-coverage gate, so it never reached PyPI or GitHub Releases; 1.3.1 is
the first published 1.3 build.

### Fixed

- Tests cover the config.json validation errors and the pre-1.3 migration's
  edge branches, restoring the 100% branch gate on the token core.
- `mypy owa_piggy` is clean again (two annotation-only fixes in the token
  cache write and the dashboard's `c` edit).

## [1.3.0] - 2026-09-28

### Changed

- One `config.json` per profile replaces `config` (KV) + `clients.json`:
  `{"version": 2, "settings": {OWA_* ...}, "clients": [{"name", "client_id",
  "enabled", ...}]}`. Pre-1.3 profiles are migrated on first read; the old
  files are kept as `*.v1.bak`. Every write is a locked read-modify-write
  (`.config.lock`), which fixes concurrent rotations of two clients (or FOCI +
  a client) overwriting each other.
- `services` derive from the enabled `clients[]` records only; the
  `OWA_SERVICES` key is gone (the migration turns token-less entries such as
  `swodp` into bare client records). `clients add swodp` declares one.
- The dashboard's `c` edits a copy of `config.json`, validates it, and merges
  only the keys and client records you changed.
- Non-headless capture drives a hidden CDP tab instead of a minimized
  window, so Edge never appears or takes keyboard focus. Edge only allows a
  hidden tab once an extension background page is running (uBlock Origin in
  the sidecar is enough); without one it falls back to the minimized window
  and hands focus back to the previous app.

### Added

- Dashboard service columns: one column per client/service (owa, teams,
  ado, halo, swodp, kova, pim, plus any other client a profile holds) with
  its state per profile. `←`/`→` moves a cell cursor onto a service, where
  `space` enables/disables, `a` adds (asks for the org URL when needed,
  prefilled from another profile), `e` edits the URL, `d` removes and `r`
  captures just that service.
- `owa-piggy clients enable|disable <name>`: a disabled client keeps its token
  but is not minted with, not captured on reseed, and not a service.
  `clients` / `clients --json` and `debug` show it; `profiles --json` rows
  gain `clients: [{name, enabled}]`.
- Halo as a service on an AAD profile: `owa-piggy clients add
  halo=https://<tenant>.haloitsm.com --profile work` signs the profile's Edge
  sidecar in to Halo through Entra SSO (clicking the profile's own tile on
  the account picker Halo forces), reads the `refresh_token` cookie, and
  reseed renews it with the other clients. `token --audience halo --profile
  work [--json]` mints Halo's bearer from it, with `host` in the envelope.
- Kova as a session service: `owa-piggy clients add kova --profile volunteer`
  signs the sidecar in to Kova through Okta (a visible window on a TTY when
  there is no session yet), then pins the chain's session cookies with an
  expiry so they survive Edge exiting - Okta's "Keep me signed in" does not
  make them persistent. Reseed revisits Kova, re-pins, and closes Edge
  cleanly so the cookie store reaches disk. Nothing is stored in
  `config.json` but the timestamp; `owa-kova` reads the session from the
  sidecar.
- `profiles --json` rows carry `services` (`owa`, plus `ado`/`halo` for bound
  credentials that hold a token) and `edge_dir`, the sidecar a consumer may drive under the same
  `<edge_dir>/.owa-lock` flock capture takes.
- A pinned-headless profile whose headless capture fails three runs in a row
  while the non-headless fallback works skips headless for a day, without
  touching the pin.

### Fixed

- The access-token cache now works for opaque (non-JWT) tokens by taking the
  expiry from `expires_in`.

## [1.2.0] - 2026-09-23

### Added
- Opt-in `pim` audience and `clients add pim` device sign-in, with an isolated
  Microsoft Graph Command Line Tools native credential per profile. Token refresh and diagnostics use
  that credential without changing ordinary Graph or Outlook routing.
- `token --no-cache` forces a fresh exchange. Native PIM expiry is reported as
  unknown instead of inheriting the OWA SPA expiry.

### Fixed
- **Scheduled reseed now backs off after three consecutive sign-in failures.**
  A capture profile whose sidecar session has expired parks on `login.*` on
  every attempt, which for a remembered account fires an Authenticator
  number-match push - unanswerable, because the Edge window is offscreen. The
  hourly agent repeated that indefinitely. It now counts consecutive
  unattended `reauth` failures per profile and stops launching Edge once it
  hits three, pointing at `owa-piggy setup --profile <alias>` instead. The
  count is stamped against the refresh token it was seen on, so any fresh
  credential clears it; a TTY run is exempt and still signs in interactively.

- **Redirect-based apps (Azure DevOps) can be reseeded headlessly again.**
  `capture_silent` treated any `login.*` hostname as proof the sidecar session
  had expired and returned `reauth` on the first sample that saw one. That
  holds for MSAL SPAs - OWA and Teams refresh in a hidden iframe, so the
  top-level document never leaves the app - but a redirect-based app passes
  *through* AAD on the happy path: `dev.azure.com` bounces to
  `/oauth2/authorize`, to `vssps/_signedin`, back, then through the MSAL v2 leg
  and back again, all silently in ~5s. The check fired ~0.7s in, so every
  Azure DevOps rotation reported `capture returned 'reauth'` and asked for an
  interactive sign-in that changed nothing - the profile's `devops` token then
  rotted until its 24h SPA hard-expiry (AADSTS700084). The verdict is now
  based on where the document comes to *rest*: a host that is not a sign-in
  page means live, still parked on `login.*` when the budget runs out means
  `reauth`. The post-reload check keeps the fixed 4s it always had before it
  starts listening, because a /token response belonging to the document the
  reload is replacing has its body freed the moment the new one commits -
  latching onto that one burns the single exchange the capture gets, which is
  how a first cut at this broke the OWA and Teams captures.
- **A settle sample that races a navigation no longer aborts the capture.**
  Teams' `teams.microsoft.com` -> `/v2/` hop makes `Runtime.evaluate` fail with
  "Inspected target navigated or closed". A navigation is the opposite of
  settled, so the poll now keeps going instead of surfacing a bare CDP failure.

### Added
- **The capture takes the app's own start-up token exchange when it makes
  one.** Plenty of SPAs mint everything they need while booting - Teams fires
  seven `/token` calls between 0.8s and 2.3s after load, and the Azure DevOps
  redirect chain redeems its auth code at ~3s - and one of those responses is
  as good a rotated refresh token as any the reload could force. It is now
  taken before the wipe-and-reload, which is both faster (OWA and ADO usually
  finish here now) and safer, since the reload is what frees the response
  bodies of anything still in flight.

  This is the only exchange Teams offers. It keeps no `accesstoken` entries in
  localStorage, so the wipe has nothing to remove and the reload gives it no
  reason to re-acquire - it serves what it already has. Teams rotation is
  therefore opportunistic: it lands whenever Teams' own tokens are close
  enough to expiry that it refreshes during the capture, which on the hourly
  schedule is often enough to stay well inside the 24h SPA cap.
- **Nothing loads before the capture is listening.** The offscreen modes now
  launch Edge blank and navigate over CDP once `Network.enable` is up. A page
  handed to Edge on the command line starts loading immediately, so an app
  that authenticates while booting could finish the whole exchange before the
  Network domain was enabled - unobservable, and indistinguishable from an app
  that never refreshed.

### Changed
- **`token --json` is served from the access-token cache.** `--json` was the
  one mode that bypassed the cache, because its envelope echoes the rotated
  refresh_token and that is never cached. But no consumer wants that field:
  owa-tools strips it on arrival with a test asserting it never appears, and
  teaminal's notes call it a leak and say to use default-mode stdout. Since
  every `owa-*` CLI authenticates with `token --audience X --json`, each
  invocation paid a full AAD round-trip - 0.31s against 0.03s from cache - and
  an `owa-teams` channel fan-out burned ~80 AAD hits per run, exactly the
  quota the cache exists to protect. A cache hit now synthesizes the envelope
  from the cached AT and its `exp`, so `--json` is ~10x faster and no longer
  emits a refresh token on the hot path. Cold exchanges still echo AAD's
  response verbatim.

### Added
- **`setup` asks which services an identity uses, instead of taking flags.**
  On a TTY it now prompts for the sign-in address and then for Teams (default
  yes) and Azure DevOps (default no, asks for an org), before any browser
  opens - so adding an identity with Outlook + Teams + an ADO org is three
  questions rather than three `--with-client` values. An Azure DevOps org name
  is enough; the full `_workitems` URL still works. Every prompt still has its
  flag, and a non-TTY or flag-driven `setup` asks nothing, so scripts and cron
  behave exactly as before.
- **`owa-piggy clients`** lists a profile's services, and `clients add
  <name[=org-or-url]>` / `clients remove <name>` change them without re-running
  setup or hand-editing `clients.json`. `--json` for scripts.
- **Quality gates in CI: ruff, mypy, and a branch-coverage floor.** `pyproject`
  carries the ruff/mypy/coverage config and a `dev` extra; CI runs
  `ruff check` + `ruff format --check`, `mypy owa_piggy` (every module typed,
  `disallow_untyped_defs`), and `pytest --cov-branch --cov-fail-under=67`
  (currently 74%). New tests cover the security-critical core: the connector's
  address fallback, refresh-token redaction, `exchange_fresh`'s shape checks
  and AAD-error classification, and a property suite. The release workflow is
  hardened (OIDC publish, SHA-pinned actions, build attestations) and
  dependabot watches the actions.
- **Shell completions for zsh, bash and fish**, generated from the argument
  parser by `scripts/gen-completions.py` and committed under
  `scripts/completions/`. A test fails if the committed files drift from what
  the generator produces, so a new flag cannot ship without them.
- **One profile is one identity, not one client.** A profile can now hold
  several client-bound refresh tokens beside its FOCI one, in a sibling
  `profiles/<alias>/clients.json`, and each audience is minted by the client
  that can actually serve it. This exists because some endpoints authorize on
  the token's `appid` rather than its scopes: `teams.microsoft.com/api/authsvc`
  answers `410 ApiRestricted` for every client except the Teams web app, so an
  OWA-minted `api.spaces.skype.com` token is perfectly valid and still cannot
  obtain a Skype token - and without that, chatsvc, the middle tier and trouter
  are unreachable. Azure DevOps is the same problem behind a different wall
  (AADSTS65002). Previously each of those needed a profile of its own for the
  same user; now `--profile dno --audience teams` mints under the Teams client
  while `--profile dno --audience graph` still mints under OWA.
  - `setup --with-client teams` / `--with-client devops=<org url>` (repeatable)
    records the other SPAs an identity signs in to. The Teams client is
    attempted by default since its sign-in URL is tenant-independent, and
    un-declared again if the tenant cannot mint it, so a Teams-less tenant does
    not pay a capture timeout every hour.
  - `reseed` rotates every declared client after the FOCI token, navigating the
    sidecar to each one's recorded URL. A client that fails warns and is
    skipped; it never fails the reseed.
  - `status` / `debug` list a profile's clients, their sign-in URLs and token
    ages.
  - A client whose site the sidecar has never signed in to reports `reauth` and
    keeps its previous token, with the one-line fix (`owa-piggy edge --profile
    <alias>`, visit the site once). Folding hits this: the cookies for a bound
    profile's site live in *its* Edge dir, not the parent's.
  - Existing client-bound profiles (`nc-ado`, a Teams profile) are folded into
    their identity's profile on the next run: the token moves into
    `clients.json` and the old alias becomes a pointer (`OWA_FOLDED_INTO`), so
    `--profile nc-ado` keeps working and routes to the ADO client from `nc`.
- A profile bound to a non-default `OWA_CLIENT_ID` now implies its own
  default audience, so `--profile nc-ado` no longer needs `--audience devops`
  and a Teams-web-client profile no longer needs `--audience teams`. Such a
  client can only reach the audiences it is preauthorized for, which makes
  graph a useless default for it. The new tier sits between the profile's own
  `OWA_DEFAULT_AUDIENCE` and the graph fallback: `--scope`, `--audience`, env
  `OWA_DEFAULT_AUDIENCE` and the profile setting all still win, since asking
  the Teams client for `ic3` or `csa` is legitimate.

### Fixed
- Test runs no longer read or write the real `~/.config/owa-piggy`. The
  conftest promise of "no writes outside tmp_path" only held for tests that
  requested the `tmp_config` fixture; anything calling `main()` without it ran
  against the developer's own profile tree. That was harmless while every
  startup step was read-only or idempotent, and stopped being harmless as soon
  as `main()` grew a migration that writes. An autouse fixture now redirects
  the config tree for every test.
- Non-headless (offscreen) reseed no longer puts an Edge window on screen.
  macOS clamps every offscreen coordinate back onto the visible display -
  `--window-position=-32000,-32000` became `0,39` at Edge's 500x375 minimum,
  and CDP `setWindowBounds` is clamped the same way - so the fallback popped
  a real window for the duration of the capture. Edge now starts windowless
  (`--no-startup-window`); the capture tab is created over the browser-level
  CDP endpoint and pushed off the screen edge and minimized before it is
  handed back, so the window exists onscreen for one round-trip instead of
  Edge's ~1.3s cold start plus the reseed. `Emulation.setFocusEmulationEnabled`
  plus `--disable-backgrounding-occluded-windows`/`--disable-renderer-backgrounding`
  keep the minimized page off Chromium's throttling path mid-`/token`.
- An automatic fall back to non-headless no longer pins a profile to a
  visible browser window forever. The persisted `OWA_CAPTURE_HEADLESS=0` is
  written on any successful fallback, including ones caused by a slow Edge
  start or a transient timeout that has nothing to do with the tenant; it is
  now stamped with `OWA_CAPTURE_HEADLESS_AT`, expires after 24h (as do the
  unstamped values written by earlier versions), and is cleared when headless
  succeeds again. `OWA_CAPTURE_HEADLESS` in the environment is unchanged and
  still permanent.
- The blank-document budget that decides `headless_blocked` went from 7s to
  15s. Sidecar Edge profile dirs reach ~1GB and the scheduled run launches
  them back to back, so a cold start regularly needed more than 7s to resolve
  its first navigation - each overrun was a fallback, and a window onscreen,
  for no reason.
- The expiring headless preference is only cleared when a *headless* capture
  is what produced the token. It previously compared the mode attempted first
  against the final status, so a TTY run whose headless attempt failed and
  whose interactive sign-in succeeded recorded "headless works again" - and
  the profile flapped between the two modes every 24h. An
  `OWA_CAPTURE_HEADLESS=1` experiment in the environment no longer rewrites a
  profile's persisted preference either.
- A reseed that fails because Edge never came up on its CDP port says so,
  instead of reporting "timed out after 60s waiting for /oauth2/v2.0/token"
  and suggesting `OWA_CAPTURE_HEADLESS=0` on a run that was already
  non-headless. Creating the capture tab is no longer swallowed as
  best-effort - only hiding its window is - so that failure fails fast rather
  than waiting out a 20s timeout for a tab that can never appear.
- `--err-json` / `--agent` error envelopes now run their `message` and `hint`
  through `redact()`. Those strings carry AAD error bodies verbatim, and
  `redact()` - which exists for exactly this - had never been wired to a
  caller.

### Changed
- The token exchange connects to AAD by trying the resolved addresses
  IPv6/IPv4-interleaved with a 3s per-address budget, replacing the threaded
  RFC 8305 race (and its queue and reaper thread). A blackholed IPv6 route now
  costs up to 3s instead of ~0s, against the ~75s-per-address hang the racing
  code was written to prevent.

## [1.1.1] - 2026-08-20

Metadata-only patch. v1.1.0's release workflow failed on its Python 3.8
gate, so that tag never produced a GitHub Release and PyPI still advertised
`requires-python >=3.8`; retagging a public version would break the Homebrew
tap's pinned sha, so this corrects both forward.

### Removed
- Python 3.8 support; the floor is now 3.9. 3.8 reached end of life in October
  2024, the `ubuntu-latest` CI runners no longer provide it (which is what
  broke the v1.1.0 release workflow), and macOS has shipped 3.9.6 as
  `/usr/bin/python3` since Sonoma - so no supported macOS could reach 3.8
  without installing it deliberately. No code changed: nothing here used a
  3.8-only compatibility path, and nothing uses a 3.9+ feature either.

## [1.1.0] - 2026-08-20

Google as a second identity provider, and two reliability fixes for the
unattended reseed path.

### Added
- `OWA_PROVIDER=google` selects a Google OAuth profile alongside the default
  MSAL/Entra one. Google refresh tokens are long-lived, so `reseed` skips
  these profiles instead of driving Edge at them.
- `profiles --json` now reports a `type` per profile: `google`
  (`OWA_PROVIDER=google`), `ado` (the Azure DevOps public client id) or
  `m365`. Consumers previously could not tell a Google profile from a
  Microsoft one, so they fed Google tokens to Graph-only tools and collected a
  401 that reads as "auth expired" and cannot be fixed by reseeding.

### Fixed
- Capture-based reseed falls back to non-headless (offscreen) Edge when two
  headless attempts time out, not only on an explicit `headless_blocked`.
  Conditional-Access-heavy tenants stall the `/token` round-trip without ever
  redirecting to `login.*`, which surfaced as a plain timeout and killed the
  reseed. On fallback success the profile persists `OWA_CAPTURE_HEADLESS=0`,
  so later runs skip two doomed headless attempts.
- `--audience` validation no longer rejects google-provider profiles.

## [1.0.0] - 2026-06-19

First stable release. No breaking API changes from 0.17.0 — this marks the
project as production-ready after a security-hardening and cleanup pass.

### Security
- Edge CDP now binds to loopback only, and a parity guard keeps the CDP helper
  in sync so the debugging port can't be reached off-host.
- `owa-piggy` audits and repairs config-file permissions on startup, and the
  docs now call out every secret-bearing token surface.

### Changed
- Agent machine commands default to JSON output.
- Modernized packaging metadata.
- launchd schedule state is kept consistent across reseeds.
- Internal cleanup: trimmed over-engineering (~97 fewer LoC, no behavior
  change) and shrank two helpers (`dict.fromkeys` dedup, dropped a redundant
  cache guard).

## [0.17.0] - 2026-06-16

### Added
- `owa-piggy tui`: an interactive token-health dashboard. One screen shows every
  profile with a live freshness column (green `fresh 58m`, yellow `expiring 4m`,
  red with the fix hint when a reseed is needed), driven by the same concurrent
  `status` probe used by `status` with no `--profile`. Carries all the single-key
  registry actions (toggle, set-default, schedule, add/delete, edge) plus reseed
  (`r`/`R`) and a manual refresh (`g`); state-changing actions re-probe
  automatically. Probing is network-bound, so the screen paints a `probing...`
  skeleton first, then fills in results. Falls back to a plain status table when
  stdin/stdout isn't a TTY. The command is interactive, so it's excluded from the
  `--agent`/`--err-json` machine surface.

### Changed
- Bare `owa-piggy profiles` on a TTY now opens the new dashboard instead of the
  old profile picker. The two interactive screens have been consolidated into one
  (`run_dashboard`) — the picker was a strict subset of the dashboard minus the
  freshness column. `profiles list` and the other `profiles` subcommands are
  unchanged; scripts and non-TTY callers still get the offline plain list.

## [0.16.2] - 2026-06-15

### Fixed
- `status` (and every token exchange) no longer hangs for minutes on hosts with
  a broken/blackholed IPv6 route. `login.microsoftonline.com` resolves to IPv6
  addresses first, and Python's `socket.create_connection` tries them strictly
  in order, blocking on each dead address until the OS TCP timeout (~75s).
  Exchanges now connect via a Happy Eyeballs connector (RFC 8305) that races
  IPv4/IPv6 concurrently and uses the first to connect, like curl. TLS cert and
  hostname verification are unchanged. `EXCHANGE_TIMEOUT` caps each attempt.

### Changed
- `status` with no `--profile` now probes all profiles concurrently instead of
  serially, so one slow or failing profile no longer blocks the rest. Output is
  unchanged: stanzas are still printed in configuration order.
- Internal: the JSON (`--json`) and human `status` paths now share a single
  thread-safe probe core (`_probe_profile`), replacing two divergent copies.
  Token-exchange error capture moved from swapping the global `sys.stderr` to a
  thread-local sink so concurrent probes can't clobber each other.

## [0.16.1] - 2026-06-12

### Added
- Capture a non-FOCI client's refresh token off the wire: point the capture
  sidecar at a non-OWA SPA with `OWA_CAPTURE_URL` (e.g. the Azure DevOps app)
  and grab its bound refresh token, which the FOCI client cannot mint itself
  (AADSTS65002 preauth wall). `OWA_CLIENT_ID` / `OWA_ORIGIN` / `OWA_CAPTURE_URL`
  are persisted to the profile config so the token exchange replays under the
  same minting client and origin.

### Fixed
- Scheduled reseed of a non-FOCI profile now navigates to the SPA it was
  captured against (the persisted `OWA_CAPTURE_URL`) and rotates *that*
  client's refresh token instead of OWA's. Previously the silent reseed loaded
  OWA, never touched the non-FOCI client's MSAL cache, and the launchd reseed
  quietly rotted until a manual re-seed.
- Relaxed the refresh-token shape check in `token_flow`: the `1.`/`0.` prefix
  is a FOCI family property, so non-FOCI clients carry an opaque RT. Defer to
  AAD to reject a malformed token rather than failing the shape gate locally.

## [0.16.0] - 2026-06-09

### Added
- Standalone binary releases: each tagged release attaches a per-OS/arch
  tarball (Linux x86_64, macOS x86_64, macOS arm64) with a single PyInstaller
  binary - run owa-piggy with no Python install. Built via
  `packaging/owa-piggy.spec`.
- `-v` is now accepted as a short alias for the top-level `--version` flag.
  (The `status` subcommand's `-v`/`--verbose` is unaffected.)

### Changed
- Decoupled from the internal "hugr" suite framing; owa-piggy is documented as
  a standalone auth broker for the `owa-*` tools. No behavior change.

## [0.15.1] - 2026-06-09

First public release of the SharePoint work. (v0.15.0 was tagged but never
released - a CI shellcheck gate failed on a pre-existing line - so the
SharePoint feature ships under 0.15.1.)

### Fixed
- `scripts/setup-refresh.sh`: rewrite the best-effort `lsregister` call as an
  explicit `if`-block (newer shellcheck flagged the `A && B || C` form,
  SC2015); behavior unchanged.

### Added
- Tenant-templated SharePoint audiences: `--audience sharepoint`
  (`https://<tenant>.sharepoint.com`, site collections / content) and
  `--audience sharepoint-admin` (`https://<tenant>-admin.sharepoint.com`,
  tenant admin CSOM / REST). The FOCI refresh token captured from the
  Outlook sign-in works for these resources unchanged - no separate sign-in.
- Automatic SharePoint tenant resolution: on first use of a templated
  audience with no tenant configured, owa-piggy mints a Graph token, reads
  the hostname from `GET /sites/root`, and persists it as
  `OWA_SHAREPOINT_TENANT` on the profile so later calls skip the round-trip.
  New module `owa_piggy/sharepoint.py` (stdlib only).
- `--sharepoint-tenant <name>` flag (on the token path plus `setup` /
  `profiles new`) and `OWA_SHAREPOINT_TENANT` config/env key to set or
  override the SharePoint tenant explicitly.
- `owa-piggy audiences` now lists the tenant-templated audiences.
- README: SharePoint section with a PnP PowerShell (`Connect-PnPOnline
  -AccessToken`) walkthrough; `CHANGELOG.md` added.

### Notes
- Whether a token carries tenant-admin capability (e.g. `Sites.FullControl.All`)
  depends on the FOCI client's pre-consented delegated permissions and your
  directory roles - inspect with `owa-piggy debug --audience sharepoint-admin`.

## [0.14.1] - quieter status output

- `status`: audience + scopes lines now gated behind `--verbose`/`-v`
  (they were stable noise - OWA always mints the same scope set).
- `status --json` output unchanged (always carries audience).

## [0.14.0] - trau seeding and User-Agent spoofing

- `setup`: seed from a tailnet-side trau appliance (`--from-trau <url>`,
  `--trau-tenant`, `--trau-sub`, `OWA_TRAU_URL`).
- `capture`/`reseed`: spoof the Edge sidecar User-Agent
  (`setup --user-agent <ua>`, `OWA_USER_AGENT`); persisted per-profile and
  re-applied on every silent reseed.
- New module `owa_piggy/trau.py` (stdlib only, lazily imported).

## [0.13.0] - single shared launchd reseed agent

- Replaced the per-profile LaunchAgent model with one shared agent
  (`com.damsleth.owa-piggy.scheduled`) driven by `OWA_SCHEDULED` in
  `profiles.conf`; macOS Login Items shows a single owa-piggy row.
- New `OWA_SCHEDULED` registry key; `owa-piggy reseed --scheduled` reseeds
  that set. New `profiles schedule|unschedule <alias>` commands and TUI keys.
- `scheduled` boolean in `profiles list --json`; status prints `scheduled:`.
- **Breaking:** old per-profile plists are no longer created - re-run
  `owa-piggy profiles schedule <alias>` for each profile you want rotated.

## [0.12.1] - profiles new subcommand

- `owa-piggy profiles new <alias>` as a thin alias for
  `owa-piggy setup --profile <alias>`, with `--email` for Edge capture.

## [0.12.0] - machine surface for agents

- `schema` / `schema <command>` subcommands; `--help --json` returns the
  full command schema.
- `--agent <cmd>` wraps JSON stdout in an `{_owa, data}` envelope
  (`OWA_AGENT=1`); `--err-json` emits structured errors (`OWA_ERR_JSON=1`).
- Fixes: `--agent` no longer replays raw stdout on parse failure (token
  leak guard); `audiences`/`decode`/`remaining` declared text-only.
- Internal: token-flow extracted into `token_flow.py` (no behavior change).

[0.17.0]: https://github.com/damsleth/owa-piggy/releases/tag/v0.17.0
[0.16.2]: https://github.com/damsleth/owa-piggy/releases/tag/v0.16.2
[0.16.1]: https://github.com/damsleth/owa-piggy/releases/tag/v0.16.1
[0.16.0]: https://github.com/damsleth/owa-piggy/releases/tag/v0.16.0
[0.15.1]: https://github.com/damsleth/owa-piggy/releases/tag/v0.15.1
[0.15.0]: https://github.com/damsleth/owa-piggy/releases/tag/v0.15.0
[0.14.1]: https://github.com/damsleth/owa-piggy/releases/tag/v0.14.1
[0.14.0]: https://github.com/damsleth/owa-piggy/releases/tag/v0.14.0
[0.13.0]: https://github.com/damsleth/owa-piggy/releases/tag/v0.13.0
[0.12.1]: https://github.com/damsleth/owa-piggy/releases/tag/v0.12.1
[0.12.0]: https://github.com/damsleth/owa-piggy/releases/tag/v0.12.0
