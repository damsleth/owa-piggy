# Security model for owa-piggy

## TL;DR

`owa-piggy` is a personal productivity hack that abuses a first-party
client. Microsoft can kill it any Tuesday.  
Don't deploy it for
users who aren't you.

## What this actually is

`owa-piggy` piggybacks on Outlook on the Web's first-party SPA client
(client ID `9199bf20-a13f-4107-85dc-02114787ef48`) to exchange a
refresh token - the same one the user's own Edge profile already
holds for OWA - at `login.microsoftonline.com`. It reads that
refresh token out of the user's MSAL cache, calls AAD with the
`Origin: https://outlook.cloud.microsoft` header that an OWA tab
would send, and prints back the access token. No app registration,
no client secret, no server component (unless you opt in to the
tailnet hub, below).

## Why this works today

- **FOCI.** The OWA client ID is part of Microsoft's Family of
  Client IDs. A refresh token minted for any FOCI member can mint
  access tokens for siblings: Graph, Outlook, Teams, SharePoint,
  OneDrive, Azure Management, Key Vault, etc.
- **Origin check.** AAD's SPA flow validates the `Origin` header
  against the client ID's allowed origins. OWA allows
  `https://outlook.cloud.microsoft`, so the request is accepted.
- **Rotation is normal.** The refresh token rotates on every call.
  That is OAuth2 behavior, not a vulnerability the tool exploits.

## Why this will break

All of these are normal, expected, and unannounced:

- Microsoft restricts the OWA SPA client to Microsoft-owned origins.
  The `Origin` check fails and the tool returns `AADSTS9002327` or
  similar.
- Conditional Access / tenant policy starts requiring device
  compliance, Intune, or MFA signals that `owa-piggy` cannot
  produce. Expect `AADSTS53000`, `AADSTS50005`, or a blanket 400.
- FOCI membership changes; a sibling audience is removed or fenced.
- The 24h absolute hard-cap (`AADSTS700084`) already bounds usable
  token lifetime to one day without an Edge session. If that cap
  shortens, `owa-piggy reseed` becomes the steady state instead of the
  exception.
- MSAL's cache format or storage location changes. The browser
  snippet in the README stops finding the token.

When it breaks, do not assume `owa-piggy` is buggy. Assume Microsoft
changed something. Read the AADSTS code and plan accordingly.

## Threat model

**In scope:**  The tool assumes a single user, logged in to OWA in
Edge on their own machine, running the CLI under their own account.

- The refresh token is stored per profile at
  `~/.config/owa-piggy/profiles/<alias>/config.json`, mode `0600`,
  together with every bound client's token. Any process running as that
  user can read it. The 1.3.x migration left `config.v1.bak` /
  `clients.json.v1.bak` (also 0600, holding the tokens as of migration)
  behind; delete them once the migrated profile works.
- Opt-in only: `owa-piggy creds --op-item ...` stores the account password
  and TOTP seed (`OWA_PASSWORD`, `OWA_TOTP_SECRET`) in the same
  `config.json`, so unattended reseed can complete password + verification
  code sign-in when the sidecar session dies. That is a software
  authenticator on disk: any process running as the user can complete the
  account's MFA, the same way it could already use the refresh token. It
  does not phish or bypass anything - the tenant must already allow
  password + TOTP for the account. Keep it off profiles where that trade
  is not yours to make; `creds --clear` removes it.
- Access tokens are cached per profile at
  `~/.config/owa-piggy/profiles/<alias>/cache.json`, same mode,
  same rules - keyed by `(tenant, client, scope)`, valid until
  each token's `exp`. Delete the file to force a fresh mint.
- The `decode`, `status`, and `debug` subcommands print claims from the
  access token to stdout/stderr. Treat that output like credentials.
- Atomic writes (temp file + fsync + rename) protect the on-disk
  token from partial writes that would require a browser reseed.

**Secret output policy.** Human and agent token surfaces deliberately emit
usable secrets. Raw token output, `token --json`, `token --env`, and agent
wrappers are not redaction boundaries and should be handled like credentials.
`storage-state` likewise emits live session cookies to stdout; handle its
output and any redirected file as credentials, just like `token` output.
That is intentional: highest possible usability and lowest possible friction is
the point of the tool. Best-effort hygiene belongs around shell history and
persistent logs where it does not make normal token use harder; it does not
change the fact that successful token commands return secrets.

**Out of scope:**

- Multi-tenant deployment. There is none.
- Service accounts, daemons, or CI secret stores. Do not use this
  tool to mint tokens for non-human principals.
- Sharing tokens across hosts or users. The token is a user
  credential; sharing it is credential sharing.
- A compromised Edge profile. If someone else can read your Edge
  storage, they already have your session - `owa-piggy` adds no
  new attack surface on top of that.

## What `owa-piggy` does _not_ do

- Register an application in anyone's tenant
- Ask for admin consent
- Issue tokens for anyone other than the user running it
- Automate credential theft from other users on the same machine
- Bypass Conditional Access. If your tenant blocks the sign-in,
  `owa-piggy reseed` fails the same way Edge would
- Send telemetry, crash reports, or update checks. The only network
  call is `POST login.microsoftonline.com`

## Don't deploy this for other people

If you are thinking _"I could wrap this in a service for my team"_, 
don't. The refresh token is a user credential. Sharing it across
users is credential sharing. Packaging the CLI so a teammate can
install it on their own laptop, using their own OWA session is
fine. Packaging it as a daemon that logs in on behalf of N people
is not.

There is no support, no SLA, and no promise this keeps working past
today. Treat the tool like your own shell alias, not like software.

## Tailnet hub (`owa-piggy serve`)

Off unless you run it. `serve` is the one server component in this tool: it
answers HTTP requests for access tokens from your own other devices. It is
still one user; it is not a way to share tokens with other people.

- **What a caller gets.** An access token for any profile named in
  `OWA_SERVE_PROFILES`, for any audience or scope that profile's refresh
  tokens can mint (bound clients such as Teams or Azure DevOps included), and
  the list of served profiles. Never a refresh token: the hub strips it from
  every response. PIM tokens are refused.
- **What stops other callers.** Only the shared secret (`OWA_SERVE_TOKEN`).
  Other nodes on a tailnet are not trusted. A leaked secret is worth as much
  as every served profile's access tokens for as long as it stays valid. To
  rotate it: set a new `OWA_SERVE_TOKEN`, restart `serve`, update
  `OWA_REMOTE_TOKEN` on each client.
- **Transport.** Plain HTTP. The secret and the tokens are protected by the
  tailnet's encryption and by nothing else, so bind the tailnet address
  (`serve` refuses `0.0.0.0`) and keep the port off any public interface.
- **No browser.** A remote request runs with `OWA_AUTO_RESEED=0`. It cannot
  start a sign-in or a reseed on the hub.
- **Logs.** One line per request on stderr: time, peer address, path,
  profile, audience, status. No token, no secret.
- **Not built in.** No rate limit, no lockout after wrong secrets, no
  per-device secrets, no caller identity check. Add a tailnet ACL that lets
  only your own devices reach the port.

## Reporting issues

This repo has one user. If you find a real security problem that
affects that user (local privilege escalation via the config file,
token exfiltration through an error path, etc.), open a GitHub
issue or email the address in the commit log. There is no embargoed
disclosure process because there is no deployed service to embargo.

## Native PIM authentication

The opt-in `pim` audience uses a separate Microsoft Graph Command Line Tools native credential,
obtained through explicit device-code or browser sign-in.
It requests delegated `RoleManagement.ReadWrite.Directory` plus identity and
refresh scopes. It does not reuse the OWA family refresh token. Native refresh
exchanges omit the SPA Origin header; existing SPA client headers are unchanged.
The broker stores the verified native refresh token in the selected profile's
`config.json` (`clients[]` `pim`), mode 0600, and routes rotations back to that client entry.

Device challenges are shown only during explicit setup. OAuth credentials and
raw error responses are not logged by that flow. A failed or mismatched sign-in
preserves existing credentials. Tenant consent, MFA, Conditional Access, role
eligibility, and activation policies remain enforced by Microsoft; this feature
does not change those policies or grant eligibility. Scheduled browser reseeding
never starts a device challenge.

Browser sign-in uses a listener bound only to 127.0.0.1 on an ephemeral port for
at most five minutes. PKCE S256, random state, and ID-token nonce validation bind
the callback to the attempt. Callback URLs and authorization codes are not logged.
The listener closes before the authorization code is exchanged.
