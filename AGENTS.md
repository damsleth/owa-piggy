# AGENTS.md

Instructions for AI coding agents working in this repo.

## What this is

`owa-piggy` is a stdlib-only Python CLI (package at `owa_piggy/`,
~4,700 LOC across ~21 modules including the headless-Edge capture
machinery in `capture.py` + `cdp.py`) that exchanges a refresh token
scraped from the user's own browser for a fresh Microsoft
Graph/Outlook/Teams/etc. access token. It abuses OWA's first-party
SPA client ID. No app registration, no server, no multi-user
deployment. One user, one laptop, macOS-first.

Read `SECURITY.md` before suggesting changes that touch the OAuth
flow, the client ID, the `Origin` header, or refresh token storage.
The threat model is "just for me" - do not harden it into a service.

## Ground rules

- **Stdlib only** at runtime. No `requests`, no `msal`, no deps.
  `pytest` is dev-only under `[project.optional-dependencies] test`.
- **Do not touch `CLIENT_ID`, the `Origin`, or the `Content-Type`
  header in `exchange_token`** without a clear reason. Those values
  make AAD accept the request; changing them breaks the tool
  silently. The `Origin` is resolved per client ID by
  `origin_for_client` / `KNOWN_CLIENT_ORIGINS` in `oauth.py` and is
  overridable per profile with `OWA_ORIGIN` - extend the map there
  rather than hardcoding a new origin.
- **Never commit real refresh tokens, access tokens, tenant IDs, or
  `~/.config/owa-piggy/config` contents**, even in tests or fixtures.
  Use obvious fakes (`"fake-rt-for-tests"`).
- Match existing style: docstrings are prose-heavy and explain *why*.
  Keep that tone when editing.

## Layout

```
owa_piggy/
  __init__.py        # re-exports `main` so `owa-piggy = "owa_piggy:main"` resolves
  __main__.py        # `python -m owa_piggy`
  cli.py             # arg parsing + dispatch (argparse subparsers: token, status, ...)
  scopes.py          # KNOWN_AUDIENCES, KNOWN_AUDIENCE_TEMPLATES (tenant-
                     # templated SharePoint), resolve_audience, templated_audience_name
  sharepoint.py      # derive_sharepoint_tenant: Graph /sites/root lookup that
                     # auto-resolves + persists OWA_SHAREPOINT_TENANT (stdlib only)
  jwt.py             # decode_jwt_segment, decode_jwt, token_minutes_remaining
  config.py          # ROOT_DIR, CONFIG_PATH, profile path helpers,
                     # resolve_profile, profiles.conf I/O, load/save_config
  cache.py           # access-token cache keyed by (tenant, client, scope),
                     # scoped per-profile via CONFIG_PATH.parent
  oauth.py           # CLIENT_ID, per-client Origin (origin_for_client /
                     # KNOWN_CLIENT_ORIGINS), exchange_token (the one HTTP call)
  oauth_halo.py      # HaloITSM refresh grant (public agent-app client); Halo is a
                     # service on an AAD profile (config.json clients[] `halo`, capture.capture_halo)
  token_flow.py      # shared live AAD exchange for token/status/debug:
                     # scope resolve, RT shape check, rotated-RT persist
  setup.py           # interactive_setup(alias), read_input (raw-tty paste safety)
  scripts.py         # find_packaged_script + per-script wrappers (reseed, setup-refresh)
  serve.py           # opt-in tailnet hub (`owa-piggy serve`): HTTP -> child `token --json`,
                     # bearer secret, OWA_SERVE_PROFILES allowlist; never returns a refresh token
  remote.py          # client side of the hub: OWA_REMOTE makes token/profiles ask it
  launchd.py         # SHARED_LABEL + shared_plist_path, is_scheduled,
                     # schedule/unschedule (single shared agent)
  reseed.py          # do_reseed(alias), do_reseed_all, do_reseed_scheduled
                     # (launchd entry point: reseeds OWA_SCHEDULED only)
  capture.py         # headless Edge /token interception (capture-mode setup + reseed)
  signin.py          # opt-in unattended Entra sign-in (stored password + TOTP,
                     # `creds` subcommand); drives login.* pages over CDP
  cdp.py             # tiny Chrome DevTools Protocol websocket client used by capture.py
  profiles.py        # registry lifecycle: create/delete/enable/disable/set_default_profile
  profile_tui.py     # interactive `owa-piggy profiles` TUI (run_picker + action handlers)
  status.py          # do_status(alias), do_debug(alias), status_report (JSON broker)
  doctor.py          # `owa-piggy --doctor` health check (doctor JSON
                     # contract; MUST NOT print or log tokens)
  conventions.py     # CLI contract (output classes, exit codes)
scripts/
  reseed-from-edge.sh  # headless Edge sidecar; reads OWA_PIGGY_EDGE_PROFILE_DIR
  scrape_edge.py
  setup-refresh.sh     # shared launchd agent installer (--install-shared /
                       # --uninstall-shared); one plist for the whole tool
  add-to-path.sh       # pipx-based installer shim
tests/                # pytest suite: pure functions + CLI smoke + profile suite
pyproject.toml
.plans/               # design + implementation plans - read before big changes
README.md
SECURITY.md
```

On-disk layout at `~/.config/owa-piggy/`:

```
profiles.conf                     OWA_DEFAULT_PROFILE + OWA_PROFILES + OWA_SCHEDULED
refresh.log                       shared launchd agent stderr (all scheduled
                                  profiles; lines are [alias]-prefixed)
profiles/
  <alias>/
    config.json                   settings (OWA_* map) + clients[] (bound
                                  clients/services); see config.py docstring
    .config.lock                  flock held for every config.json write
    cache.json                    access-token cache for this profile
    edge-profile/                 Edge sidecar userdata dir for this profile
```

Planning docs live in `.plans/`. If you are about to do something
non-trivial, check `.plans/plan-*.md` first - the plan may already
exist with acceptance criteria.

## Working on this repo

- **Read before editing.** Don't change code you haven't read.
  Navigate with `Grep` on function names.
- **Preserve behavior** unless a commit explicitly changes it.
  Recent commits encode subtle decisions: default audience = graph
  (dc7662e), env-token does not flip persist (c07a9ec), packaged
  installs ship reseed scripts (a4b8284), cache keyed by
  (tenant, client, scope) (QA fix #1). Do not regress those.
- **Don't add abstractions.** A `class TokenClient` wrapping one
  `urlopen` call is noise. Flat functions are the norm.
- **Test what matters.** Pure functions (`resolve_audience`,
  `parse_kv_stream`/`load_config`, `decode_jwt`,
  `token_minutes_remaining`, `cache.*`) plus CLI dispatch are the
  test targets. Interactive setup, network calls, and launchd
  plumbing are not.

## Verification before claiming done

- `.venv/bin/python -m compileall -q owa_piggy` passes.
- `.venv/bin/python -m owa_piggy --help` and `.venv/bin/python -m owa_piggy audiences` run
  without traceback on a machine with no config.
- `.venv/bin/python -m pytest -q` is green.
- CI's core gate passes (a green `pytest -q` does not imply it; a red gate
  blocks the release workflow's PyPI publish): `.venv/bin/python -m pytest -q
  --cov=owa_piggy --cov-branch --cov-report=` then `.venv/bin/python -m
  coverage report --fail-under=100 --include=owa_piggy/oauth.py,owa_piggy/config.py,owa_piggy/cache.py,owa_piggy/token_flow.py,owa_piggy/jwt.py`.
  Before tagging a release, also check `gh run list --workflow ci.yml --limit 1` is green.
- CI's quality job passes too (not covered by the above): `.venv/bin/python -m ruff check
  owa_piggy tests`, `.venv/bin/python -m ruff format --check owa_piggy tests` and
  `.venv/bin/python -m mypy owa_piggy`. v1.7.0 shipped storage-state with lint and type
  errors because this gate did not list them.
- If you touched token logic: `owa-piggy decode` and `owa-piggy status`
  still produce sane output against a real configured profile. If
  you cannot run against a real token, say so explicitly rather than
  claiming it works.
- If you touched `scripts/*.sh`: `shellcheck` clean.

## Commits and PRs

- Short imperative commit messages (see `git log`). One line is
  usually enough; expand in the body only when the *why* isn't
  obvious from the diff.
- One logical change per commit.
- Do not push or open PRs without the user asking. Do not force-push
  `main`. Do not rewrite published tags (see `.plans/plan-06`).

## Cutting a release (only when the user asks)

Releases are pushed out through a Homebrew tap at
`~/Code/homebrew-tap` (`damsleth/homebrew-tap` on GitHub). The
formula pins a specific tag tarball and sha256, so a version bump
here must be followed by a tap update or `brew upgrade` stays on
the old version.

When the user says "cut a release" / "new patch version" / "ship it":

1. Pick the bump. Patch (`0.3.0 -> 0.3.1`) for bug fixes, doc
   corrections, small UX polish. Minor (`0.3.1 -> 0.4.0`) for new
   flags, new behaviors, anything a user might notice. Never bump
   major without explicit instruction - this tool is 0.x by design.
2. Commit the feature work separately from the version bump. Recent
   history: one `Bump version to X.Y.Z` commit sitting on top of the
   feature commit. Keep that pattern so `git log` reads cleanly.
3. Update `pyproject.toml` `version = "X.Y.Z"` (the only file that
   tracks the version) and add a `## [X.Y.Z]` section to the top of
   `CHANGELOG.md` (Keep a Changelog style).
4. Push `main`, then create an **annotated** tag whose message is the
   release notes (a short prose summary + bullet list of changes
   since the previous tag - mirror the `CHANGELOG.md` entry):
   ```
   git tag -a vX.Y.Z -m "vX.Y.Z - <one-line headline>

   <optional prose paragraph>

   - bullet: user-visible change
   - bullet: breaking change (call out explicitly)
   - bullet: internal refactor worth noting
   "
   git push origin vX.Y.Z
   ```
   Render with `git show vX.Y.Z` or `git tag -n99 vX.Y.Z`. Lightweight
   tags (`git tag vX.Y.Z`) are what the old v0.2.2-v0.3.2 tags did
   and should not be used going forward. Never retag a version that's
   already public - Homebrew users cache the tarball by sha.
5. Fetch the GitHub-generated tarball and compute its sha256:
   `curl -sL https://github.com/damsleth/owa-piggy/archive/refs/tags/vX.Y.Z.tar.gz -o /tmp/owa-piggy-X.Y.Z.tar.gz && shasum -a 256 /tmp/owa-piggy-X.Y.Z.tar.gz`
6. Edit `~/Code/homebrew-tap/Formula/owa-piggy.rb` - bump the `url`
   tag and the `sha256`. Nothing else changes unless dependencies
   did.
7. Commit the tap with message `owa-piggy X.Y.Z` (matches the tap's
   existing convention) and push.
8. `brew upgrade owa-piggy` on the dev machine to actually pull the
   new formula locally - the tap push only updates the metadata;
   nothing on disk changes until brew refetches. Skipping this
   leaves the dev machine on the previous version even though
   `git log` and PyPI both say the new one shipped. (`owa-cal` and
   the other `owa-*` binaries are no longer standalone formulae -
   they ship inside `owa-tools`; use `brew upgrade owa-tools` for
   those.)

   Note: the launchd reseed agent invokes `~/.local/bin/owa-piggy`,
   which on this machine is a symlink into the repo's editable venv
   (`~/.local/bin/owa-piggy -> ./.venv/bin/owa-piggy`). Code changes
   here are live in launchd the moment they hit disk - you do not
   need to reinstall after editing `scripts/scrape_edge.py` or any
   Python module. The brew copy is what end users get.
9. PyPI publishing is automatic. The tag push from step 4 triggers
   `.github/workflows/release.yml`, which re-runs the ci.yml gates, rebuilds the
   wheel + sdist with `uv build`, attaches build-provenance attestations, and
   then **publishes to PyPI via Trusted Publishing (OIDC)** in the `pypi-publish`
   job - no stored credential. It also creates the GitHub Release at the tag with
   the wheel, sdist, and the three PyInstaller binaries attached (each attested).
   You do **not** run `uv publish` by hand anymore.

   One-time setup (already done once per project, listed here for the record):
   - On PyPI, under the project's *Publishing* settings, add `damsleth/owa-piggy`
     as a Trusted Publisher with workflow `release.yml` and environment `pypi`.
   - Delete the old `UV_PUBLISH_TOKEN` from `./.env` and from shell history - it
     is no longer used and a long-lived token in the release path is exactly the
     thing v1-08 removed.

   Verify a released artifact's provenance with:
   ```
   gh attestation verify owa_piggy-X.Y.Z-py3-none-any.whl --repo damsleth/owa-piggy
   ```

If any step fails midway (tag push rejected, sha mismatch, tap push
rejected, the release workflow's PyPI publish erroring on an
already-published file), stop and surface the error - do not try to
"fix" a published tag by force-pushing, and never bump the patch
version a second time to work around an already-published file.

## Learned Patterns

### Large files - prefer grep over full read
- `owa_piggy/cli.py` (~40 kB), `owa_piggy/capture.py` (~28 kB), `owa_piggy/status.py` (~24 kB), and `owa_piggy/profile_tui.py` (~19 kB) are large; use grep/search to locate specific symbols rather than reading the entire file.

### Python environment
- Always use `.venv/bin/python` (not `python` or `python3`) - bare `python` exits 127 in this project. Same for `pytest`: `.venv/bin/python -m pytest`.

### Editing files
- Read a file with the Read tool before using Edit, even for files already seen this session - Edit fails with "File has not been read yet" otherwise. Applies especially to `pyproject.toml`.

### Disabled profiles are inert

A profile is "disabled" when it exists on disk but is absent from
`OWA_PROFILES` in `profiles.conf`. Disabled means *no command may use it*:
`config.resolve_profile` refuses it (callers that are about a disabled
profile - `status`, `setup`, the picker - pass `allow_disabled=True`), and
`reseed.do_reseed` / `capture.open_edge` refuse it again because the TUI
calls those directly. `launchd.schedule` refuses it too (scheduling would
otherwise re-register the alias), and `cli._resolve_and_activate` re-runs
`resolve_profile` on an `OWA_FOLDED_INTO` parent so a pointer alias cannot
reach a disabled profile. Any new code path that mints a token, schedules,
or launches the Edge sidecar must go through one of those gates, or a
switched-off profile starts popping browser windows again.

### Shell script verification gate
- Run `shellcheck scripts/setup-refresh.sh` before every commit touching that file - CI enforces it and failures block the build.

## What NOT to do

- Don't register an Azure AD app to "clean this up". That is the
  whole point of the tool not existing.
- Don't add telemetry, crash reporting, update checks, or any network
  call beyond the one to `login.microsoftonline.com`. The opt-in
  exceptions are `push` and the tailnet hub (`serve.py` / `remote.py`);
  both are off until the user sets them up. Don't widen what the hub
  returns (no refresh tokens, no PIM, no unserved profiles) and keep new
  commands out of `remote.COMMANDS` unless they work without local profiles.
- Don't package this for other users. It is a personal hack. If the
  user asks about multi-user deployment, point them at `SECURITY.md`.
- Don't silently widen scopes or change the default audience.
  `OWA_DEFAULT_AUDIENCE` is the documented override.
- Don't add emoji, badges, or marketing copy to docs.

### Teams silent sign-in failures hide in a 200 page

When a Teams capture times out with "tried N silent sign-in(s) and redeemed
no code", AAD answered each `prompt=none` iframe with a **200 "Redirecting"
page** carrying `$Config.sErrorCode` (seen: 50058), not a 302, so
`capture.auth_errors` (which reads `Location` headers) reports nothing. The
iframe is an out-of-process frame; to see the code, auto-attach with
`Target.setAutoAttach {flatten, waitForDebuggerOnStart}` and evaluate
`$Config` in the iframe session before it navigates to `/v2/authv2`. Teams
only falls back to that iframe once its own 24h SPA refresh token is spent,
so a dead AAD cookie session shows up in Teams roughly a day after it died,
while OWA keeps reseeding off its refresh token.
