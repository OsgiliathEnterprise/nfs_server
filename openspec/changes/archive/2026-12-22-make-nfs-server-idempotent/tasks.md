# Tasks: make the NFS server role idempotent

## 1. Accurate change reporting — tasks

- [x] 1.1 In `tasks/nfs-server.yml`, remove `force: True` from the first `ipaservice` task ("configure nfs service") so an existing `nfs/<nfs_server_host>` service reports unchanged (design D1). Verify: `grep -n "force" tasks/nfs-server.yml` returns no match.
- [x] 1.2 In `tasks/nfs-server.yml`, replace `changed_when: "'Keytab successfully retrieved and stored in' in get_keytab.stdout"` on the keytab retrieval task with `changed_when: get_keytab.rc == 0`, and add a comment noting the task runs only when the keytab is missing or invalid, so a successful run is a real state change (design D2). Verify: `grep -n "Keytab successfully retrieved" tasks/nfs-server.yml` returns no match and `grep -n "get_keytab.rc == 0" tasks/nfs-server.yml` matches.
- [x] 1.3 In `tasks/facts.yml`, add a short comment above the `hostname` and `df -h` tasks documenting they are provably read-only (pure queries), keeping their `changed_when: false` (design D2). Verify: each `changed_when: false` in `tasks/facts.yml` has an adjacent documenting comment.
- [x] 1.4 In `tasks/nfs-server.yml`, add a short comment above the keytab validation task (`kinit -k -t`) documenting it is a validation command that only acquires an ephemeral ticket (no persistent state), keeping its `changed_when: false` + `failed_when: false` (design D2). Verify: the comment is present and the task's directives are unchanged.

## 2. Accurate change reporting — handlers

- [x] 2.1 In `handlers/main.yml`, register the `exportfs -rav` result as `exportfs_result` and replace its `changed_when: false` with `changed_when: exportfs_result.rc == 0` (design D2). Verify: `grep -n "exportfs_result" handlers/main.yml` matches both the `register` and the `changed_when`.
- [x] 2.2 In `handlers/main.yml`, replace the automount reload handler's `changed_when: false` with `changed_when: true` and add a comment noting the handler fires only after a real `/etc/exports` change and its loop uses `failed_when: false` (design D2). Verify: `grep -n "changed_when" handlers/main.yml` shows `true` for the automount handler and `exportfs_result.rc == 0` for the exportfs handler.

## 3. Shared test suite

- [x] 3.1 Replace the `molecule/parallels/tests` directory (including `__pycache__`) with a symlink to `../default/tests`, matching `molecule/kvm/tests` (design D3). Verify: `readlink molecule/parallels/tests` prints `../default/tests` and `ls molecule/parallels/tests/` lists `conftest.py`, `test_datastore.py`, `test_default.py`.

  Result: `readlink` prints `../default/tests`; `ls` lists `conftest.py`, `test_datastore.py`, `test_default.py`.

## 4. New testinfra tests

- [x] 4.1 Add `test_exports_entry` to `molecule/default/tests/test_datastore.py`: `/etc/exports` contains the `/var/nfs` entry with `rw` and `sec=krb5:krb5i:krb5p` (design D4). Verify: the test is present in the file and passes during the verify phase.
- [x] 4.2 Add `test_keytab_contains_nfs_principal` to `molecule/default/tests/test_datastore.py`: the keytab file exists and `klist -kt` on it lists the `nfs/<hostname>` principal (design D4). Verify: the test is present and passes during the verify phase.
- [x] 4.3 Add `test_mountpoint_mounted` to `molecule/default/tests/test_datastore.py`: `/var/nfs` is a mounted filesystem (design D4). Verify: the test is present and passes during the verify phase.
- [x] 4.4 Add `test_nfs_idmapd_is_running` to `molecule/default/tests/test_datastore.py`: the `nfs-idmapd` service is active (design D4). Verify: the test is present and passes during the verify phase.
- [x] 4.5 Add `test_firewall_services` to `molecule/default/tests/test_datastore.py`: `firewall-cmd --list-services` includes `nfs` and `mountd` (design D4). Verify: the test is present and passes during the verify phase.

## 5. Idempotence gate — discovery loop

- [x] 5.1 Run the cycle `tox -e destroy -- --scenario-name=parallels`, `tox -e converge-monorepo -- --scenario-name=parallels`, then `tox -e idempotence-monorepo -- --scenario-name=parallels`, and record every task that reports changed during the second converge run (design D6).

  Result: destroy (no-op, no VMs existed) → converge-monorepo (fresh VM, `datastore.osgiliath.test: ok=66 changed=11 failed=0`) → idempotence-monorepo second converge: `datastore.osgiliath.test: ok=62 changed=0 failed=0`, `INFO Idempotence completed successfully.` Offenders on the second converge: **none** (no `changed:` task lines in the log).
- [x] 5.2 For each offender, apply the design D2 policy (module-native first; registered-output expression second; documented read-only `false` last) and re-run `tox -e idempotence-monorepo -- --scenario-name=parallels` until the second converge run reports zero changed tasks.

  Result: no offenders to fix (5.1 reported zero changed on the second converge).
- [x] 5.3 If an offender belongs to a sibling role (e.g. `tcharl.ansible_volumes`), do not fix it in this role — create a separate openspec change on that role (monorepo rule 4) and record it in the discovery notes. Verify: the discovery notes in this file state the outcome (zero offenders, or the sibling-role change name).

  Discovery notes: **zero offenders** on the idempotence run — no sibling-role changes needed.

## 6. Workflow documentation

- [x] 6.1 Update the role `AGENTS.md` Execution section to the full cycle `destroy → converge-monorepo → idempotence-monorepo → verify-monorepo` (add the `idempotence-monorepo` step between converge and verify, design D5). Verify: the Execution section includes `tox -e idempotence-monorepo -- --scenario-name=parallels`.

## 7. Verification

- [x] 7.1 Run `tox -e verify-monorepo -- --scenario-name=parallels` and verify all testinfra tests (the three existing plus the five new) pass (design D4/D5).
- [x] 7.2 Run `tox -e lint` and verify yamllint, flake8, and ansible-lint all pass with no new findings.
- [x] 7.3 Run the full cycle `destroy → converge-monorepo → idempotence-monorepo → verify-monorepo` on the `parallels` scenario end-to-end and verify every step passes, with the idempotence step reporting zero changed tasks.
