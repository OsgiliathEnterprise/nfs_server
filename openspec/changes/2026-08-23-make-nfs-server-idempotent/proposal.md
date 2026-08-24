# Proposal: make the NFS server role idempotent

## Why

Converging `tcharl.nfs_server` against an already-converged host is not a guaranteed no-op: `ipaservice` is called with `force: True` (which re-adds an already-existing `nfs/<host>` service on every run), the keytab retrieval task reports change via a fragile substring match on `ipa-getkeytab` stdout, and two state-changing handlers (`exportfs -rav`, `ipa-client-automount -U`) are masked with blanket `changed_when: false` — shortcuts taken in the past. The molecule test suite is also thin (three state tests) and the `parallels` scenario — the one used on macOS hosts — runs a stale copy of them, so nothing catches regressions that make the role non-idempotent.

## What Changes

- Remove `force: True` from the `ipaservice` task in `tasks/nfs-server.yml` so an already-existing `nfs/<host>` service reports unchanged (the service is still created when it is missing).
- Replace the fragile stdout-string `changed_when` on the keytab retrieval task with an expression over the registered result; the task only runs when the keytab is missing or invalid, so a successful run is a real state change.
- Replace blanket `changed_when: false` on the state-changing handlers with accurate change reporting: `exportfs -rav` and the per-client `ipa-client-automount -U` reload only execute when `/etc/exports` actually changed (handler notification), so they report changed when they fire.
- Keep `changed_when: false` only for provably read-only tasks (the `hostname` and `df -h` fact commands, the `kinit -k` keytab validation), documenting each with a comment.
- Add testinfra tests for the remaining configured state: `/etc/exports` content, the keytab file, the mount point, the `nfs-idmapd` service, and the firewall services.
- Make the `parallels` scenario run the shared test suite (replace the stale `molecule/parallels/tests` copy with a symlink to `../default/tests`, matching the `kvm` scenario) so all scenarios share one suite.
- Enforce idempotence as a test gate: the molecule `idempotence` step (already in molecule's default `test` sequence and wired through `tox -e idempotence` / `idempotence-monorepo`) must pass, and the role's standard workflow (AGENTS.md) becomes destroy → converge-monorepo → idempotence-monorepo → verify-monorepo.

## Capabilities

### New Capabilities

- `idempotence`: converging the role against an already-converged host is a no-op (zero changed tasks), every task's change reporting reflects actual state (no blanket `changed_when: false` on state-changing tasks), and the molecule scenario enforces both as a test gate.

### Modified Capabilities

(none — first spec for this role)

## Impact

- `tasks/nfs-server.yml` — `ipaservice` loses `force: True`; the keytab task gains an accurate `changed_when` derived from the registered result.
- `handlers/main.yml` — the `exportfs` and `ipa-client-automount` handlers report changed when they fire.
- `tasks/facts.yml` — read-only commands keep `changed_when: false` but gain a documenting comment.
- `molecule/default/tests/test_datastore.py` — new state tests; `molecule/parallels/tests` becomes a symlink to `../default/tests` (matching `kvm`).
- `AGENTS.md` (role) — the standard cycle gains the `idempotence-monorepo` step.
- Host behavior: the `nfs/<host>` IPA service is no longer force-recreated on every converge, so its keytab is not regenerated unless missing or invalid. No role variable changes, no public interface change, no breaking changes.
- Verification: full cycle `destroy → converge-monorepo → idempotence-monorepo → verify-monorepo` on the `parallels` scenario (macOS host) plus `tox -e lint`.
