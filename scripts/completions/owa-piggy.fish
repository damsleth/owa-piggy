# fish completion for owa-piggy
# Disable file completion unless a command opts back in.
complete -c owa-piggy -f
complete -c owa-piggy -n 'not __fish_seen_subcommand_from token status debug decode remaining setup reseed storage-state creds mode push serve edge tui audiences install-owa-tools version clients profiles' -a token -d 'print access token (default when no command given)'
complete -c owa-piggy -n 'not __fish_seen_subcommand_from token status debug decode remaining setup reseed storage-state creds mode push serve edge tui audiences install-owa-tools version clients profiles' -a status -d 'compact ISO8601 health summary (all profiles if --profile omitted)'
complete -c owa-piggy -n 'not __fish_seen_subcommand_from token status debug decode remaining setup reseed storage-state creds mode push serve edge tui audiences install-owa-tools version clients profiles' -a debug -d 'dump full setup diagnostics for one profile'
complete -c owa-piggy -n 'not __fish_seen_subcommand_from token status debug decode remaining setup reseed storage-state creds mode push serve edge tui audiences install-owa-tools version clients profiles' -a decode -d 'print the JWT header and payload of the current access token'
complete -c owa-piggy -n 'not __fish_seen_subcommand_from token status debug decode remaining setup reseed storage-state creds mode push serve edge tui audiences install-owa-tools version clients profiles' -a remaining -d 'print minutes remaining on the current access token'
complete -c owa-piggy -n 'not __fish_seen_subcommand_from token status debug decode remaining setup reseed storage-state creds mode push serve edge tui audiences install-owa-tools version clients profiles' -a setup -d 'interactive first-time setup; creates the profile if new'
complete -c owa-piggy -n 'not __fish_seen_subcommand_from token status debug decode remaining setup reseed storage-state creds mode push serve edge tui audiences install-owa-tools version clients profiles' -a reseed -d 'fetch a fresh refresh token headlessly from the Edge sidecar'
complete -c owa-piggy -n 'not __fish_seen_subcommand_from token status debug decode remaining setup reseed storage-state creds mode push serve edge tui audiences install-owa-tools version clients profiles' -a storage-state -d 'export sidecar cookies as Playwright storageState JSON'
complete -c owa-piggy -n 'not __fish_seen_subcommand_from token status debug decode remaining setup reseed storage-state creds mode push serve edge tui audiences install-owa-tools version clients profiles' -a creds -d 'store (or clear) a password + TOTP secret so unattended reseed can sign in when the sidecar session dies'
complete -c owa-piggy -n 'not __fish_seen_subcommand_from token status debug decode remaining setup reseed storage-state creds mode push serve edge tui audiences install-owa-tools version clients profiles' -a mode -d 'show or set where a profile\'s token may be copied: client (default), vps, cf, vps,cf'
complete -c owa-piggy -n 'not __fish_seen_subcommand_from token status debug decode remaining setup reseed storage-state creds mode push serve edge tui audiences install-owa-tools version clients profiles' -a push -d 'copy refresh tokens of non-client profiles to their remote runners (vps, cf)'
complete -c owa-piggy -n 'not __fish_seen_subcommand_from token status debug decode remaining setup reseed storage-state creds mode push serve edge tui audiences install-owa-tools version clients profiles' -a serve -d 'run the tailnet hub: hand access tokens to devices that set OWA_REMOTE'
complete -c owa-piggy -n 'not __fish_seen_subcommand_from token status debug decode remaining setup reseed storage-state creds mode push serve edge tui audiences install-owa-tools version clients profiles' -a edge -d 'open a normal Edge window using a profile\'s sidecar session'
complete -c owa-piggy -n 'not __fish_seen_subcommand_from token status debug decode remaining setup reseed storage-state creds mode push serve edge tui audiences install-owa-tools version clients profiles' -a tui -d 'interactive token-health dashboard (profiles + freshness)'
complete -c owa-piggy -n 'not __fish_seen_subcommand_from token status debug decode remaining setup reseed storage-state creds mode push serve edge tui audiences install-owa-tools version clients profiles' -a audiences -d 'list all audiences'
complete -c owa-piggy -n 'not __fish_seen_subcommand_from token status debug decode remaining setup reseed storage-state creds mode push serve edge tui audiences install-owa-tools version clients profiles' -a install-owa-tools -d 'install the companion owa-tools suite (brew, pipx or uv)'
complete -c owa-piggy -n 'not __fish_seen_subcommand_from token status debug decode remaining setup reseed storage-state creds mode push serve edge tui audiences install-owa-tools version clients profiles' -a version -d 'print version information'
complete -c owa-piggy -n 'not __fish_seen_subcommand_from token status debug decode remaining setup reseed storage-state creds mode push serve edge tui audiences install-owa-tools version clients profiles' -a clients -d 'list / add / remove the other services a profile signs in to'
complete -c owa-piggy -n 'not __fish_seen_subcommand_from token status debug decode remaining setup reseed storage-state creds mode push serve edge tui audiences install-owa-tools version clients profiles' -a profiles -d 'list / manage profiles'
complete -c owa-piggy -n '__fish_seen_subcommand_from token' -o h
complete -c owa-piggy -n '__fish_seen_subcommand_from token' -l help
complete -c owa-piggy -n '__fish_seen_subcommand_from token' -l profile
complete -c owa-piggy -n '__fish_seen_subcommand_from token' -l no-cache
complete -c owa-piggy -n '__fish_seen_subcommand_from token' -l audience
complete -c owa-piggy -n '__fish_seen_subcommand_from token' -l scope
complete -c owa-piggy -n '__fish_seen_subcommand_from token' -l sharepoint-tenant
complete -c owa-piggy -n '__fish_seen_subcommand_from token' -l json
complete -c owa-piggy -n '__fish_seen_subcommand_from token' -l env
complete -c owa-piggy -n '__fish_seen_subcommand_from status' -o h
complete -c owa-piggy -n '__fish_seen_subcommand_from status' -l help
complete -c owa-piggy -n '__fish_seen_subcommand_from status' -l profile
complete -c owa-piggy -n '__fish_seen_subcommand_from status' -l no-cache
complete -c owa-piggy -n '__fish_seen_subcommand_from status' -l audience
complete -c owa-piggy -n '__fish_seen_subcommand_from status' -l scope
complete -c owa-piggy -n '__fish_seen_subcommand_from status' -l sharepoint-tenant
complete -c owa-piggy -n '__fish_seen_subcommand_from status' -l json
complete -c owa-piggy -n '__fish_seen_subcommand_from status' -l verbose
complete -c owa-piggy -n '__fish_seen_subcommand_from status' -o v
complete -c owa-piggy -n '__fish_seen_subcommand_from debug' -o h
complete -c owa-piggy -n '__fish_seen_subcommand_from debug' -l help
complete -c owa-piggy -n '__fish_seen_subcommand_from debug' -l profile
complete -c owa-piggy -n '__fish_seen_subcommand_from debug' -l no-cache
complete -c owa-piggy -n '__fish_seen_subcommand_from debug' -l audience
complete -c owa-piggy -n '__fish_seen_subcommand_from debug' -l scope
complete -c owa-piggy -n '__fish_seen_subcommand_from debug' -l sharepoint-tenant
complete -c owa-piggy -n '__fish_seen_subcommand_from decode' -o h
complete -c owa-piggy -n '__fish_seen_subcommand_from decode' -l help
complete -c owa-piggy -n '__fish_seen_subcommand_from decode' -l profile
complete -c owa-piggy -n '__fish_seen_subcommand_from decode' -l no-cache
complete -c owa-piggy -n '__fish_seen_subcommand_from decode' -l audience
complete -c owa-piggy -n '__fish_seen_subcommand_from decode' -l scope
complete -c owa-piggy -n '__fish_seen_subcommand_from decode' -l sharepoint-tenant
complete -c owa-piggy -n '__fish_seen_subcommand_from remaining' -o h
complete -c owa-piggy -n '__fish_seen_subcommand_from remaining' -l help
complete -c owa-piggy -n '__fish_seen_subcommand_from remaining' -l profile
complete -c owa-piggy -n '__fish_seen_subcommand_from remaining' -l no-cache
complete -c owa-piggy -n '__fish_seen_subcommand_from remaining' -l audience
complete -c owa-piggy -n '__fish_seen_subcommand_from remaining' -l scope
complete -c owa-piggy -n '__fish_seen_subcommand_from remaining' -l sharepoint-tenant
complete -c owa-piggy -n '__fish_seen_subcommand_from setup' -o h
complete -c owa-piggy -n '__fish_seen_subcommand_from setup' -l help
complete -c owa-piggy -n '__fish_seen_subcommand_from setup' -l profile
complete -c owa-piggy -n '__fish_seen_subcommand_from setup' -l email
complete -c owa-piggy -n '__fish_seen_subcommand_from setup' -l mode
complete -c owa-piggy -n '__fish_seen_subcommand_from setup' -l from-trau
complete -c owa-piggy -n '__fish_seen_subcommand_from setup' -l trau-tenant
complete -c owa-piggy -n '__fish_seen_subcommand_from setup' -l trau-sub
complete -c owa-piggy -n '__fish_seen_subcommand_from setup' -l user-agent
complete -c owa-piggy -n '__fish_seen_subcommand_from setup' -l sharepoint-tenant
complete -c owa-piggy -n '__fish_seen_subcommand_from setup' -l with-client
complete -c owa-piggy -n '__fish_seen_subcommand_from setup' -l google
complete -c owa-piggy -n '__fish_seen_subcommand_from setup' -l google-client-id
complete -c owa-piggy -n '__fish_seen_subcommand_from setup' -l google-client-secret
complete -c owa-piggy -n '__fish_seen_subcommand_from setup' -l json
complete -c owa-piggy -n '__fish_seen_subcommand_from reseed' -o h
complete -c owa-piggy -n '__fish_seen_subcommand_from reseed' -l help
complete -c owa-piggy -n '__fish_seen_subcommand_from reseed' -l profile
complete -c owa-piggy -n '__fish_seen_subcommand_from reseed' -l all
complete -c owa-piggy -n '__fish_seen_subcommand_from reseed' -l scheduled
complete -c owa-piggy -n '__fish_seen_subcommand_from reseed' -l visual
complete -c owa-piggy -n '__fish_seen_subcommand_from reseed' -l json
complete -c owa-piggy -n '__fish_seen_subcommand_from storage-state' -o h
complete -c owa-piggy -n '__fish_seen_subcommand_from storage-state' -l help
complete -c owa-piggy -n '__fish_seen_subcommand_from storage-state' -l profile
complete -c owa-piggy -n '__fish_seen_subcommand_from storage-state' -l url
complete -c owa-piggy -n '__fish_seen_subcommand_from creds' -o h
complete -c owa-piggy -n '__fish_seen_subcommand_from creds' -l help
complete -c owa-piggy -n '__fish_seen_subcommand_from creds' -l profile
complete -c owa-piggy -n '__fish_seen_subcommand_from creds' -l op-item
complete -c owa-piggy -n '__fish_seen_subcommand_from creds' -l clear
complete -c owa-piggy -n '__fish_seen_subcommand_from mode' -o h
complete -c owa-piggy -n '__fish_seen_subcommand_from mode' -l help
complete -c owa-piggy -n '__fish_seen_subcommand_from mode' -l profile
complete -c owa-piggy -n '__fish_seen_subcommand_from push' -o h
complete -c owa-piggy -n '__fish_seen_subcommand_from push' -l help
complete -c owa-piggy -n '__fish_seen_subcommand_from push' -l profile
complete -c owa-piggy -n '__fish_seen_subcommand_from push' -l all
complete -c owa-piggy -n '__fish_seen_subcommand_from push' -l dry-run
complete -c owa-piggy -n '__fish_seen_subcommand_from serve' -o h
complete -c owa-piggy -n '__fish_seen_subcommand_from serve' -l help
complete -c owa-piggy -n '__fish_seen_subcommand_from serve' -l bind
complete -c owa-piggy -n '__fish_seen_subcommand_from serve' -l port
complete -c owa-piggy -n '__fish_seen_subcommand_from serve' -l profiles
complete -c owa-piggy -n '__fish_seen_subcommand_from edge' -o h
complete -c owa-piggy -n '__fish_seen_subcommand_from edge' -l help
complete -c owa-piggy -n '__fish_seen_subcommand_from edge' -l profile
complete -c owa-piggy -n '__fish_seen_subcommand_from tui' -o h
complete -c owa-piggy -n '__fish_seen_subcommand_from tui' -l help
complete -c owa-piggy -n '__fish_seen_subcommand_from tui' -l profile
complete -c owa-piggy -n '__fish_seen_subcommand_from tui' -l no-cache
complete -c owa-piggy -n '__fish_seen_subcommand_from tui' -l audience
complete -c owa-piggy -n '__fish_seen_subcommand_from tui' -l scope
complete -c owa-piggy -n '__fish_seen_subcommand_from tui' -l sharepoint-tenant
complete -c owa-piggy -n '__fish_seen_subcommand_from audiences' -o h
complete -c owa-piggy -n '__fish_seen_subcommand_from audiences' -l help
complete -c owa-piggy -n '__fish_seen_subcommand_from install-owa-tools' -o h
complete -c owa-piggy -n '__fish_seen_subcommand_from install-owa-tools' -l help
complete -c owa-piggy -n '__fish_seen_subcommand_from version' -o h
complete -c owa-piggy -n '__fish_seen_subcommand_from version' -l help
complete -c owa-piggy -n '__fish_seen_subcommand_from version' -l json
complete -c owa-piggy -n '__fish_seen_subcommand_from clients' -a add -d 'sign in to another service under this identity'
complete -c owa-piggy -n '__fish_seen_subcommand_from clients' -a enable -d 'use a service on this profile'
complete -c owa-piggy -n '__fish_seen_subcommand_from clients' -a disable -d 'stop using (keeps its token) a service on this profile'
complete -c owa-piggy -n '__fish_seen_subcommand_from clients' -a remove -d 'forget a service and its token'
complete -c owa-piggy -n '__fish_seen_subcommand_from clients' -o h
complete -c owa-piggy -n '__fish_seen_subcommand_from clients' -l help
complete -c owa-piggy -n '__fish_seen_subcommand_from clients' -l profile
complete -c owa-piggy -n '__fish_seen_subcommand_from clients' -l json
complete -c owa-piggy -n '__fish_seen_subcommand_from profiles' -a list -d 'list profiles (non-interactive alias of bare `profiles`)'
complete -c owa-piggy -n '__fish_seen_subcommand_from profiles' -a set-default -d 'make <alias> the default profile'
complete -c owa-piggy -n '__fish_seen_subcommand_from profiles' -a new -d 'create a new profile (alias of `setup --profile <alias>`)'
complete -c owa-piggy -n '__fish_seen_subcommand_from profiles' -a delete -d 'remove a profile config + Edge sidecar dir'
complete -c owa-piggy -n '__fish_seen_subcommand_from profiles' -a schedule -d 'add <alias> to the shared launchd reseed schedule'
complete -c owa-piggy -n '__fish_seen_subcommand_from profiles' -a unschedule -d 'remove <alias> from the shared launchd reseed schedule'
complete -c owa-piggy -n '__fish_seen_subcommand_from profiles' -o h
complete -c owa-piggy -n '__fish_seen_subcommand_from profiles' -l help
complete -c owa-piggy -n '__fish_seen_subcommand_from profiles' -l json
