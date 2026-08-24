# idempotence Specification (delta)

## Purpose

Guarantees that converging the NFS server role against an already-converged host is a no-op, that every task reports change status accurately (derived from actual state, never blanket-suppressed), and that the molecule scenario enforces both as a test gate.

## ADDED Requirements

### Requirement: Re-convergence is a no-op
Converging the role against a host whose NFS configuration already matches the desired state SHALL report zero changed tasks.

#### Scenario: Second converge run reports no changes
- **WHEN** the molecule scenario runs converge twice in a row on the same platform (the `idempotence` step)
- **THEN** the second run SHALL report 0 changed tasks and the idempotence check SHALL pass

#### Scenario: NFS state is stable across re-convergence
- **WHEN** converge runs a second time against an already-converged host
- **THEN** the `/etc/exports` entries, the keytab file, the mount point, and the active NFS services SHALL be unchanged and subsequent verify tests SHALL still pass

### Requirement: Accurate change reporting
Every task that executes a command or can modify system state SHALL derive its changed status from actual state — module-native comparison, registered command output, or an explicit prior-state check. A blanket `changed_when: false` is permitted only for provably read-only tasks (pure fact-gathering or validation commands) and MUST be documented as such in the task.

#### Scenario: Read-only fact commands are documented as such
- **WHEN** a task runs a provably read-only command to gather facts or validate state (hostname lookup, filesystem listing, keytab validation)
- **THEN** its `changed_when: false` SHALL be accompanied by a comment documenting that the task cannot mutate persistent system state

#### Scenario: State-changing tasks are never blanket-suppressed
- **WHEN** a task can modify system state (service registration, keytab files, exports, service reloads, client automount updates)
- **THEN** its changed status SHALL come from the module's own comparison or an expression over the registered output, and MUST NOT be hardcoded to `false`

### Requirement: The IPA NFS service is created without force
The role SHALL create the `nfs/<nfs_server_host>` IPA service when it does not exist in the realm, and SHALL NOT force-recreate it when it already exists.

#### Scenario: Existing service is not recreated
- **WHEN** converge runs against a host whose `nfs/<nfs_server_host>` service already exists in the realm
- **THEN** the service task SHALL report unchanged and the service's keytab SHALL not be regenerated

#### Scenario: Missing service is created
- **WHEN** converge runs against a host whose `nfs/<nfs_server_host>` service does not exist in the realm
- **THEN** the role SHALL create the service and report the task as changed

### Requirement: The keytab is retrieved only when needed and reported accurately
The role SHALL retrieve the `nfs/<nfs_server_host>` keytab only when the keytab file is missing or fails validation, and SHALL derive the retrieval task's changed status from the registered command result — never from a match on the command's output text.

#### Scenario: Valid keytab is left untouched
- **WHEN** the keytab file exists and authenticates successfully against the realm
- **THEN** the retrieval task SHALL be skipped and SHALL report no change

#### Scenario: Missing or invalid keytab is retrieved
- **WHEN** the keytab file is missing or fails validation
- **THEN** the role SHALL retrieve a new keytab and report the retrieval task as changed only when the retrieval succeeded

### Requirement: Export reload handlers report accurately
The handlers that reload the NFS export table and update client automounts SHALL report changed when they execute, and SHALL execute only after an actual change to the exports file.

#### Scenario: Handlers fire only on real export changes
- **WHEN** the exports file changed during converge
- **THEN** the export reload and client automount handlers SHALL execute and SHALL report changed

#### Scenario: Re-convergence triggers no handlers
- **WHEN** converge runs a second time and the exports file is already in the desired state
- **THEN** no reload handler SHALL execute and no handler SHALL report changed

### Requirement: Idempotence is enforced as a test gate
The molecule scenario test sequence SHALL include the `idempotence` step between `converge` and `verify`, and every scenario SHALL run the shared test suite so that standard test runs fail when re-convergence produces changes.

#### Scenario: Non-idempotent change fails the test run
- **WHEN** any task reports changed during the second converge run
- **THEN** `molecule test` SHALL fail at the idempotence step, and `tox -e idempotence` (`molecule idempotence`) SHALL report the same failure

#### Scenario: All scenarios share the test suite
- **WHEN** a scenario (e.g. `parallels` or `kvm`) runs its verify step
- **THEN** it SHALL run the shared `molecule/default/tests` suite rather than a per-scenario copy

### Requirement: The scenario verify tests assert the configured state
The molecule verify tests SHALL assert the configured NFS state on the datastore platform: the export entry, the keytab, the mount point, the NFS services, and the firewall services.

#### Scenario: Verify tests cover the configured state
- **WHEN** the verify step runs after converge
- **THEN** the tests SHALL assert that `/etc/exports` contains the mount point with the expected share options, that the keytab file exists and contains the `nfs/<nfs_server_host>` principal, that the mount point is mounted, that the `nfs-server` and `nfs-idmapd` services are active, and that the firewall zone allows the `nfs` and `mountd` services
