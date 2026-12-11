# Proposal

## Why

The role still acquires Kerberos tickets with in-shell `kinit`: two tasks pipe the realm admin password (`echo '{{ company_realm_password }}' | kinit admin`) — one on the NFS server itself and one, delegated, on **every** FreeIPA client — and the keytab validation runs `kinit -k -t` into the host's ambient credential cache. That leaks a privileged password and root-owned tickets onto machines that only need a ticket, and it diverges from the monorepo's codified pattern (`community.general.krb_ticket` into pre-cleared per-purpose scratch caches, CLI queries authenticated via `KRB5CCNAME`; exemplars: `tcharl.ansible_nameserver/tasks/delete-outdated-ptr.yml`, `tcharl.ansible_securehost/tasks/freeipa-client.yml`). This role is one of the two remaining standing `kinit` shell exceptions in the monorepo AGENTS.md.

## What Changes

- In `tasks/nfs-server.yml`, the keytab validation task (`command: kinit -k -t ... nfs/<host>`) becomes a `community.general.krb_ticket` keytab-mode task minting into a per-purpose scratch cache on the NFS server; the getkeytab gate translates from `validate_keytab.rc > 0` to `validate_keytab is failed` (the module fails instead of returning a nonzero rc).
- In `tasks/nfs-server.yml`, the keytab-retrieval task loses its in-shell password-pipe `kinit admin`: the `admin` ticket is minted on the FreeIPA server with `community.general.krb_ticket` (password mode, `no_log`), the credential cache is shuttled to the NFS server (`slurp` + `copy: content:` with `b64decode` — the AGENTS.md shuttled-bytes exempt row), and `ipa-getkeytab` runs with `environment: KRB5CCNAME:`. The task remains `shell:` with the mandatory "why no native module" comment (the freeipa.ansible_freeipa collection ships no keytab-management module).
- In `handlers/main.yml`, the client automount-reload handler follows the same pattern: one `admin` ticket minted once on the FreeIPA server, shuttled to each client, `ipa-client-automount -U` authenticated via `environment: KRB5CCNAME:`. **The realm admin password no longer flows to any client.**
- Both shuttled caches are removed after use (`file: state: absent`, `changed_when: false` — ephemeral state hygiene), so the admin ticket lives exactly as long as the command that needs it.
- `tasks/facts.yml` gains the cache-path facts (`nfs_server_scratch_cache_dir`, per-purpose ccache paths), computed once and referenced at all call sites.
- `AGENTS.md` is updated: this role drops out of the standing `kinit` shell-exception list, and the two surviving `shell:` tasks carry their exception justifications.
- No dependency change: `community.general` is already in `requirements-collections.yml`. No new default variables. Not breaking.

Supersedes part of design D2 of the completed change `2026-08-23-make-nfs-server-idempotent` (which blessed the in-shell `kinit admin` and its documenting comment); the idempotence requirements of that change remain in force and this change must not regress them.

## Capabilities

### New Capabilities

- `kerberos-authentication`: how the role obtains Kerberos credentials for its privileged CLI operations — scratch credential caches per purpose, `admin` tickets minted only on the FreeIPA server, credential caches shuttled to where the CLI runs, ambient caches and password pipes unused, and change reporting for the ticket tasks.

### Modified Capabilities

<!-- None: the idempotence capability (defined by the completed, not-yet-archived change 2026-08-23-make-nfs-server-idempotent) is a constraint this change must preserve, not a requirement it modifies. -->

## Impact

- `tasks/nfs-server.yml` (validation task, retrieval task), `handlers/main.yml` (automount handler), `tasks/facts.yml` (new cache-path facts), `AGENTS.md` (exception list).
- Security posture: realm admin password touches only the FreeIPA server; admin ticket lifetime on NFS server/clients bounded by the consuming command.
- Gates: the molecule idempotence step must stay green — both ticket shuttles sit on already-conditional paths (keytab repair gate; exports-change handler), so steady-state reconverge remains all-changed=0.
- Related roles untouched: `tcharl.ansible_securehost` keeps its own (remaining) `kinit` usage until a future change migrates it.
