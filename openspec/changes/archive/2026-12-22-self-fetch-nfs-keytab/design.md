# Design

## Context

See `proposal.md` for motivation and scope.

Currently, `tasks/nfs-server.yml` runs a repair block whenever `keytab_path` (`/etc/krb5.keytab`) is missing or `community.general.krb_ticket` validation for `nfs/{{ nfs_server_host }}` fails. Inside that block, the role delegates 5 tasks to `groups[idm_group][0]` to create `/tmp/nfs_server`, pre-clear `admin-keytab-fetch.ccache`, mint an `admin` ticket with `company_realm_password`, `slurp` it through the Ansible control node, and `copy` it onto the NFS server so `ipa-getkeytab` can authenticate via `KRB5CCNAME`. Meanwhile, lines 9–15 already declare a task `Nfs-server | allows nfs server to get keytab` (`ipaservice` with `action: member`) that passes no member host attribute and therefore acts as a no-op.

On an enrolled FreeIPA client, `/etc/krb5.keytab` already contains `host/<nfs_server_host>@<REALM>`. FreeIPA authorizes a host to run `ipa-getkeytab` for its own `nfs/<nfs_server_host>` service when the host is allowed to create keytabs for that service (via `managedby` / `allow_create_keytab_host`).

## Goals / Non-Goals

**Goals:**
- Authenticate `ipa-getkeytab` on the NFS server with a local `host/{{ nfs_server_host }}` ticket minted from `{{ keytab_path }}` via `community.general.krb_ticket`, eliminating the 6-task `idm` admin-ticket mint/slurp/shuttle/cleanup chain.
- Fix the existing `freeipa.ansible_freeipa.ipaservice` permission task so the NFS server host is explicitly authorized to create keytabs for `nfs/{{ nfs_server_host }}`.
- Preserve the existing atomic staging, strict post-fetch validation, atomic `copy` replacement (sole change-reporting task), and `always` cleanup of the fetch cache and staging keytab.

**Non-Goals:**
- Changing the client `ipa-client-automount` handler in `handlers/main.yml` (client automount reconfiguration still requires an `admin` ticket shuttled from `idm`).
- Moving NFS to a dedicated keytab file outside `/etc/krb5.keytab` (and reconfiguring `gssproxy`).
- Re-enrolling a host whose `/etc/krb5.keytab` is completely missing or has a corrupted `host/<nfs_server_host>` entry (that belongs to `tcharl.ansible_securehost`).

## Decisions

### D1: Grant explicit host keytab-creation permission via `ipaservice`
- **Choice**: Update `Nfs-server | allows nfs server to get keytab` to pass `hosts: ["{{ nfs_server_host }}"]` (or `allow_create_keytab_host: ["{{ nfs_server_host }}"]` depending on the installed `freeipa.ansible_freeipa` version—verify against the module schema during apply) with `action: member`.
- **Rationale**: Makes the existing task functional and idempotent, explicitly authorizing `host/{{ nfs_server_host }}` to create/rotate the `nfs/{{ nfs_server_host }}` keytab without relying on implicit FreeIPA defaults.
- **Alternative considered**: Relying solely on FreeIPA's default `managedby` relationship set when creating `nfs/<fqdn>` and deleting the task. Rejected because explicit membership guarantees permission even if the service principal was pre-created differently.

### D2: Mint `host/{{ nfs_server_host }}` locally into a pre-cleared per-purpose scratch cache
- **Choice**: Inside the `when: nfs_server_keytab_needs_fetch` block, replace the 5 `idm`-delegated + shuttle tasks with:
  1. `ansible.builtin.file` (`state: absent`, `changed_when: false`) to pre-clear `{{ nfs_server_keytab_fetch_ccache }}`.
  2. `community.general.krb_ticket` (`keytab: true`, `keytab_path: "{{ keytab_path }}"`, `principal: "host/{{ nfs_server_host }}"`, `cache_name: "{{ nfs_server_keytab_fetch_ccache }}"`, `changed_when: false`, `become: true`).
  3. Keep `ipa-getkeytab` authenticating via `environment: KRB5CCNAME: "{{ nfs_server_keytab_fetch_ccache }}"` and writing to `{{ nfs_server_keytab_staging_path }}`.
  4. Keep `always:` removing both `{{ nfs_server_keytab_fetch_ccache }}` and `{{ nfs_server_keytab_staging_path }}`.
- **Rationale**: Follows the monorepo's `community.general.krb_ticket` scratch-cache convention (zero in-shell `kinit`, no ambient cache pollution, ticket lifetime = command lifetime) while removing domain-admin credentials from the NFS host completely.
- **Alternative considered**: Keeping `admin` ticket shuttling as a fallback when `host/<fqdn>` is absent. Rejected because it would retain all 6 admin-shuttle tasks and mask a broken host keytab that would break SSSD/FreeIPA auth anyway.

### D3: Rename the scratch cache filename in `tasks/facts.yml`
- **Choice**: Update `nfs_server_keytab_fetch_ccache` from `{{ nfs_server_scratch_cache_dir }}/admin-keytab-fetch.ccache` to `{{ nfs_server_scratch_cache_dir }}/{{ nfs_server_host }}-keytab-fetch.ccache`.
- **Rationale**: The cache no longer holds an `admin` ticket; keeping `admin-` in the filename would be misleading and conflate it with the `admin-automount-reload.ccache` checked by `test_no_lingering_admin_credential_caches`.

## Risks / Trade-offs

- **[Missing or corrupted `host/<nfs_server_host>` in `/etc/krb5.keytab`]** → `krb_ticket` fails loudly before touching `/etc/krb5.keytab` and without reporting `changed`. Mitigation: `tcharl.ansible_securehost` enrolls the host before `tcharl.nfs_server` runs; if `/etc/krb5.keytab` is damaged, failing fast surfaces the real host-enrollment problem instead of masking it.
- **[`ipaservice` parameter name across `freeipa.ansible_freeipa` versions]** → `freeipa.ansible_freeipa.ipaservice` supports `hosts` (`managedby`) and `allow_create_keytab_host`; verify the exact supported parameter in the pinned collection version during apply and confirm idempotence (`changed=0` on second converge).
