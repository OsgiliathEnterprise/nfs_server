# Tasks

## 1. Scratch Cache Fact and Service Permission

- [x] 1.1 Update `nfs_server_keytab_fetch_ccache` in `tasks/facts.yml` from `{{ nfs_server_scratch_cache_dir }}/admin-keytab-fetch.ccache` to `{{ nfs_server_scratch_cache_dir }}/{{ nfs_server_host }}-keytab-fetch.ccache` (design D3). Verify: `grep -n "admin-keytab-fetch" tasks/facts.yml` returns no matches and `yamllint tasks/facts.yml` passes.
- [x] 1.2 Update `Nfs-server | allows nfs server to get keytab` in `tasks/nfs-server.yml` so `freeipa.ansible_freeipa.ipaservice` explicitly grants `{{ nfs_server_host }}` keytab-creation permission on `nfs/{{ nfs_server_host }}` (checking the pinned `freeipa.ansible_freeipa.ipaservice` schema for `allow_create_keytab_host` / `hosts`, design D1). Verify: `ansible-lint` passes and the task succeeds idempotently (`changed=0` on second converge).

## 2. Host-Principal Self-Fetch in `tasks/nfs-server.yml`

- [x] 2.1 Replace the 5 `idm`-delegated admin-ticket mint, slurp, and shuttle tasks inside the `when: nfs_server_keytab_needs_fetch` block in `tasks/nfs-server.yml` with a local pre-clear of `{{ nfs_server_keytab_fetch_ccache }}` (`ansible.builtin.file`, `state: absent`, `changed_when: false`) followed by `community.general.krb_ticket` using `keytab: true`, `keytab_path: "{{ keytab_path }}"`, `principal: "host/{{ nfs_server_host }}"`, `cache_name: "{{ nfs_server_keytab_fetch_ccache }}"`, `changed_when: false`, `become: true` (design D2). Update the task comments and `always` cleanup task name (`remove host ticket cache after keytab retrieval`) while keeping the staging, validation, atomic replacement, and `always` cleanup tasks intact. Verify: `grep -n "admin" tasks/nfs-server.yml` matches only `ipaadmin_password` on `ipaservice` (zero `admin` `krb_ticket` or `slurp` tasks remain), and `yamllint . && flake8 --exclude=.poetry,.tox && ansible-lint` pass with 0 failures/warnings.
- [x] 2.2 Update the Molecule testinfra test (`molecule/parallels/tests/test_datastore.py`, and keep `molecule/default/tests/test_datastore.py` and `molecule/kvm/tests/test_datastore.py` aligned) so it also verifies that no lingering `*-keytab-fetch.ccache` or `*-nfs.keytab.tmp` files remain under `/tmp/nfs_server` after converge. Verify: `flake8 molecule/` passes.

## 3. End-to-End Molecule Verification

- [x] 3.1 Run the full host-OS-matched Molecule cycle (`destroy` → `converge-monorepo` → `idempotence-monorepo` → `verify-monorepo` → `destroy` on `--scenario-name=parallels` on macOS). Verify: `converge-monorepo` retrieves and installs `/etc/krb5.keytab` via `host/datastore.osgiliath.test` with zero `idm`-delegated ticket tasks, `idempotence-monorepo` completes with `changed=0`, all testinfra assertions pass in `verify-monorepo`, and VMs are destroyed afterward.

## Workflow follow-up

- Archive `self-fetch-nfs-keytab` once implementation and verification are complete (`openspec archive`).
