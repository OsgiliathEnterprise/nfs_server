# Design: make the NFS server role idempotent

## Context

See proposal.md for motivation. Current state that shapes the approach:

- The converge path (datastore host) is: `tcharl.ansible_volumes` (LVM, sibling role) → `prereq.yml` (`package` nfs-utils + python3-pip, `pip` netaddr) → `facts.yml` (`hostname`, `df -h` commands, both `changed_when: false`) → `nfs-server.yml` (two `ipaservice` tasks, keytab stat/validation/retrieval, `nfs-vgs.yml` → `nfs-entry.yml` file/lineinfile tasks, `tcharl.ansible_routing` include for firewalld) → handlers (systemd restart, `exportfs -rav`, per-client `ipa-client-automount -U`).
- `tasks/nfs-server.yml` calls `ipaservice` with `force: True`; the freeipa collection re-adds an existing service when `force` is set, which reports `changed` on every run.
- The keytab retrieval task gates on `(not keytab_stat.stat.exists) or (validate_keytab.rc > 0)` but reports change via `changed_when: "'Keytab successfully retrieved and stored in' in get_keytab.stdout"` — a fragile match on `ipa-getkeytab` output text.
- `handlers/main.yml` marks the state-changing `exportfs -rav` and `ipa-client-automount -U` tasks with blanket `changed_when: false` (past shortcuts); both only execute when the exports handler is notified, i.e. only when `/etc/exports` actually changed.
- Molecule 24.12.0 is pinned; no scenario defines a custom `test_sequence`, so the default `molecule test` sequence — which includes `idempotence` between `converge` and `verify` — already applies to all three scenarios. `tox.ini` already wires `idempotence` / `idempotence-monorepo` envs to `molecule idempotence`.
- `molecule/kvm/tests` is a symlink to `../default/tests`, but `molecule/parallels/tests` is a stale independent copy (same three files, no longer in sync); `molecule/default/tests/test_datastore.py` holds the only real tests (three).
- The second converge re-executes sibling roles `tcharl.ansible_volumes` and `tcharl.ansible_routing`; `tcharl.ansible_routing` already carries its own `idempotence` capability, `tcharl.ansible_volumes` does not.

## Goals / Non-Goals

**Goals:**

- `molecule idempotence` (and `molecule test`) pass: a second converge reports zero changed tasks on the `parallels` scenario.
- Every task's changed status reflects actual state; no blanket `changed_when: false` on state-changing tasks.
- The `parallels` scenario runs the shared test suite, and the verify tests assert the full configured NFS state.
- The role's standard workflow (AGENTS.md) includes the idempotence step.

**Non-Goals:**

- No changes to role variables, public interface, supported distros, or the molecule topology.
- No changes to sibling roles (`tcharl.ansible_volumes`, `tcharl.ansible_routing`) — if the gate fails because of one, a separate openspec change is created on that role (monorepo rule 4).
- No redesign of the `ipa-client-automount` handler's authentication (the `kinit admin` with the realm password stays; only its change reporting changes).
- The `failed_when: False` on the mountpoint `file` task in `nfs-entry.yml` is an error-swallowing concern, not an idempotence concern — left as-is (recorded observation).
- No custom testinfra idempotence test — molecule's built-in double-converge check is the mechanism.

## Decisions

### D1: Remove `force: True` from the `ipaservice` task

Drop `force: True` from the first `ipaservice` task in `tasks/nfs-server.yml`. Without `force`, the collection's module reports `changed` only when it creates the missing `nfs/<nfs_server_host>` service; against an existing service it reports `ok`.

- *Alternative considered:* keep `force: True` and mask the repeated change with `changed_when: false`. Rejected: it would mask a real (and unnecessary) state transition — force re-add regenerates the service's keytab on every converge — and the spec forbids blanket suppression of state-changing tasks.
- Behavior change: a stale or corrupted `nfs/<host>` service entry is no longer silently re-created on every converge; repairing one is an explicit `ipa service-del` + re-converge. The known stale-LDAP issue (AGENTS.md) is handled in the prepare phase, not in the role.

### D2: Change-reporting policy — accurate expressions, no blanket false

Policy applied to every task reachable from converge:

1. Prefer module-native change detection (no `changed_when` at all) when the module compares state itself (`package`, `pip`, `file`, `lineinfile`, `stat`, `systemd`, `ipaservice`).
2. For command/shell tasks, register the result and set `changed_when` to an expression over the registered output that is true only when a real transition occurred.
3. Blanket `changed_when: false` is allowed only for provably read-only tasks (pure queries/validation that cannot mutate persistent state), with a short comment documenting why it is safe.

Concrete application:

- **`tasks/facts.yml`** (`hostname`, `df -h`): keep `changed_when: false`, add a documenting comment — pure queries.
- **`tasks/nfs-server.yml` keytab validation** (`kinit -k -t`): keep `changed_when: false` + `failed_when: false`, add a documenting comment — it validates the keytab; the ticket it acquires is ephemeral session state, not persistent state.
- **`tasks/nfs-server.yml` keytab retrieval**: replace the stdout substring match with `changed_when: get_keytab.rc == 0`. The task's existing `when` guarantees it runs only when the keytab is missing or invalid, so a successful run is a real state change; on failure the task fails (default `failed_when`) and the changed status is moot.
- **`handlers/main.yml` `exportfs -rav`**: register the result as `exportfs_result` and set `changed_when: exportfs_result.rc == 0`. The handler fires only after a real `/etc/exports` change, so firing means a real transition (the kernel export table is re-synced); the rc expression keeps a failed command from being reported as changed.
- **`handlers/main.yml` automount reload**: set `changed_when: true` with a documenting comment. The task loops over `groups[idm_client_group]` with `delegate_to` and `failed_when: false` (clients may be unreachable), so a per-item registered-output expression is not reliably available; the handler fires only when the exports file actually changed, so firing means real work was applied. Accepted simplification: if all clients are unreachable, the task still reports changed — the exports change itself is the state change.

### D3: Shared test suite for all scenarios

Replace the stale `molecule/parallels/tests` directory (including its `__pycache__`) with a symlink to `../default/tests`, matching the existing `kvm` convention. All test additions land in `molecule/default/tests/`.

- *Alternative considered:* keep per-scenario copies and sync them manually. Rejected: the copy has already diverged, and two copies of the same suite is a maintenance trap.

### D4: New testinfra tests

Add to `molecule/default/tests/test_datastore.py` (host: `datastore.osgiliath.test`, same style as the existing tests — `host.sudo()` command + stdout assertion):

- `test_exports_entry` — `/etc/exports` contains the `/var/nfs` entry with `rw` and `sec=krb5:krb5i:krb5p`.
- `test_keytab_contains_nfs_principal` — the keytab file exists and `klist -kt` on it lists the `nfs/<hostname>` principal.
- `test_mountpoint_mounted` — `/var/nfs` is a mounted filesystem (xfs).
- `test_nfs_idmapd_is_running` — the `nfs-idmapd` service is active (the handler restarts both `nfs-server` and `nfs-idmapd`).
- `test_firewall_services` — `firewall-cmd --list-services` in the `internal` zone includes `nfs` and `mountd`.

### D5: Idempotence gate in the standard workflow

No molecule.yml change is needed: molecule 24.12.0's default test sequence already includes `idempotence`, and `tox -e test-exec[-monorepo]` (`molecule test`) therefore runs the gate; `tox -e idempotence[-monorepo]` runs the standalone `molecule idempotence` double-converge (which requires a prior create+converge state). Update the role `AGENTS.md` Execution section to the full cycle `destroy → converge-monorepo → idempotence-monorepo → verify-monorepo`, superseding the monorepo AGENTS.md "reconverge and reverify" fallback for this role. The monorepo-level `ansible/roles/AGENTS.md` lives outside this role's openspec root — left untouched (noted as a follow-up).

### D6: Discovery loop (empirical verification)

After the static fixes, run the full cycle on the `parallels` scenario: `destroy → converge-monorepo → idempotence-monorepo`. For every task that reports changed during the second converge, apply the D2 policy (module-native first; registered-output expression second; documented read-only `false` last) and re-run until the second converge reports zero changed tasks. The exact set of empirical fixes is a discovery outcome, recorded in tasks.md as the sibling roles did.

## Risks / Trade-offs

- [The freeipa `ipaservice` module may still report changed on re-run even without `force` (collection quirk)] → Caught by the D6 loop; fallback is an explicit prior-state check (service-existence query) gating the apply task — never a blanket `false`.
- [Removing `force: True` changes repair behavior] → A stale `nfs/<host>` service is no longer auto-repaired; an explicit `ipa service-del` + re-converge is required. Accepted: steady-state idempotence is the goal; the prepare phase already handles the known stale-LDAP case.
- [The keytab task's `changed_when: get_keytab.rc == 0` is only accurate while its `when` gate guarantees "runs only when a change is needed"] → The gate is reviewed in the same file; changing the `when` condition requires revisiting the changed semantics (documented in the task comment).
- [The second converge re-executes sibling roles whose idempotence is not guaranteed (`tcharl.ansible_volumes`)] → If the gate fails because of a sibling role, a separate openspec change is created on that role (monorepo rule 4); the gate still protects this role's own tasks.
- [The automount handler's `changed_when: true` over-reports when all clients are unreachable] → Accepted simplification (D2); the exports change itself is the real state transition, and the handler's control flow is unchanged.
- [The extra converge run slows test cycles (~1–2 min)] → Accepted for the regression safety gained.
- [Deleting `molecule/parallels/tests` changes test discovery for that scenario] → The symlink preserves identical suite content; verified by running `tox -e verify-monorepo -- --scenario-name=parallels` after the change.

## Migration Plan

No user-facing migration: changes are internal to role task/handler files, the molecule scenario test wiring, and the role AGENTS.md. Rollback is a straight revert of the touched files (`tasks/nfs-server.yml`, `handlers/main.yml`, `tasks/facts.yml`, `molecule/parallels/tests` symlink, `molecule/default/tests/test_datastore.py`, `AGENTS.md`, plus any task file adjusted by the D6 discovery loop).

## Open Questions

None blocking. The exact set of tasks needing `changed_when` adjustments beyond the known ones is determined empirically during implementation (D6 discovery loop) — an implementation detail that does not change the specs, the approach, or the task breakdown.
