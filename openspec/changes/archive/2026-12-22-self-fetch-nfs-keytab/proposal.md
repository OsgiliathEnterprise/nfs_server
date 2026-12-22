# Proposal

## Why

Retrieving the `nfs/<nfs_server_host>` keytab currently mints a full realm `admin` Kerberos ticket on the FreeIPA server (`idm`) and shuttles it over the Ansible control node to the NFS server (`slurp` + `copy`), adding six tasks and unnecessarily exposing a domain-admin credential to the NFS host. Because the NFS server is already an enrolled FreeIPA client with its own `host/<nfs_server_host>` principal in `/etc/krb5.keytab`, it can authenticate directly with its own host principal to fetch its `nfs/<nfs_server_host>` keytab—applying least privilege and matching the principals-in-place pattern used elsewhere in the monorepo.

## What Changes

- Grant the NFS server host explicit keytab-creation permission on `nfs/<nfs_server_host>` via `freeipa.ansible_freeipa.ipaservice` (fixing the existing no-op `action: member` task that currently specifies no member attribute).
- Replace the 6-task `idm` admin-ticket mint/slurp/shuttle/cleanup chain in `tasks/nfs-server.yml` with a local `community.general.krb_ticket` acquisition using `host/<nfs_server_host>` from `{{ keytab_path }}` into a pre-cleared per-purpose scratch credential cache on the NFS server.
- Keep the existing atomic staging, validation, replacement, and `always` cleanup flow intact, and update the scratch cache fact name in `tasks/facts.yml` to reflect a host-principal (not admin) fetch cache.
- Update the `kerberos-authentication` specification so keytab retrieval requires host-principal self-authentication instead of a shuttled `admin` ticket (while preserving `admin` ticket shuttling for the client `ipa-client-automount` handler, which still requires admin privileges).

## Capabilities

### New Capabilities
<!-- None — this change modifies an existing capability. -->

### Modified Capabilities
- `kerberos-authentication`: Keytab retrieval on the NFS server authenticates with a local ticket minted from the host's own `host/<nfs_server_host>` keytab entry instead of an `admin` ticket minted on the FreeIPA server and shuttled to the NFS server.

## Impact

- `tasks/nfs-server.yml`: `ipaservice` membership/keytab-permission task updated; `idm`-delegated admin ticket mint/slurp/shuttle tasks removed and replaced with local `host/<nfs_server_host>` `krb_ticket` acquisition.
- `tasks/facts.yml`: `nfs_server_keytab_fetch_ccache` renamed/updated to reflect host-principal ownership (no `admin-` prefix).
- `openspec/specs/kerberos-authentication/spec.md`: Delta spec updates the keytab-retrieval scenarios under "Admin tickets are minted only on the FreeIPA server", "Keytab validation gate semantics are preserved", and "Shuttled admin tickets live only as long as the consuming command".
- `molecule/*/tests/test_datastore.py`: Verify that `test_no_lingering_admin_credential_caches` (and any new assertion for the host-fetch scratch cache) matches the updated cache lifecycle.
- Operational precondition: the NFS server must have a valid `host/<nfs_server_host>` entry in `/etc/krb5.keytab` (already guaranteed by FreeIPA client enrollment via `tcharl.ansible_securehost`).
