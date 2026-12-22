# kerberos-authentication Specification

## Purpose

Governs how the NFS server role obtains Kerberos credentials for its privileged CLI operations: where tickets are minted, how they reach the host that runs the CLI, how long they live, and how the surrounding tasks report change.

## Requirements

### Requirement: Keytab retrieval authenticates with the NFS host's own principal
The NFS server SHALL retrieve the `nfs/<nfs_server_host>` keytab by authenticating locally with a ticket minted from its own `host/<nfs_server_host>` principal in the local keytab into a pre-cleared per-purpose scratch credential cache, and SHALL NOT require an `admin` ticket to be minted on or shuttled from the FreeIPA server.

#### Scenario: Keytab retrieval authenticates locally with host principal
- **WHEN** the role retrieves the `nfs/<nfs_server_host>` keytab on the NFS server
- **THEN** the role SHALL grant the NFS host keytab-creation permission on `nfs/<nfs_server_host>`, mint a `host/<nfs_server_host>` ticket locally from the host keytab into its dedicated pre-cleared scratch cache, and authenticate the retrieval command from that cache with no `admin` ticket minted or shuttled

#### Scenario: Host-principal fetch cache is removed after retrieval
- **WHEN** keytab retrieval completes or fails on the NFS server
- **THEN** the host-principal fetch scratch credential cache SHALL be removed from the NFS server

### Requirement: Admin tickets for client operations are minted only on the FreeIPA server
The realm admin password SHALL be used for Kerberos authentication on the FreeIPA server host only. Client hosts SHALL receive a minted ticket, never the password, for the role's admin-ticket CLI operations, and the NFS server SHALL NOT receive an `admin` ticket for keytab retrieval.

#### Scenario: Automount reload never sends the password to clients
- **WHEN** the exports-change handler reloads automounts on FreeIPA clients
- **THEN** one `admin` ticket SHALL be minted once on the FreeIPA server host and its credential cache shuttled to each client, and no client SHALL receive the realm admin password for authentication

#### Scenario: Keytab retrieval never mints or shuttles an admin ticket
- **WHEN** the role retrieves the `nfs/<nfs_server_host>` keytab on the NFS server
- **THEN** no `admin` Kerberos ticket SHALL be minted on the FreeIPA server or copied to the NFS server

### Requirement: No in-shell kinit and no ambient credential cache
The role's task and handler files SHALL NOT invoke `kinit` from a shell or command task, and SHALL NOT rely on or pollute the executing host's default (ambient) Kerberos credential cache. Every ticket-consuming CLI task SHALL authenticate via an explicit per-purpose credential cache reference in its environment.

#### Scenario: Static check finds no direct kinit usage
- **WHEN** the role's `tasks/` and `handlers/` files are scanned for direct `kinit` invocations
- **THEN** no `kinit` command SHALL be found

#### Scenario: CLI queries authenticate via explicit cache
- **WHEN** a role task runs a Kerberos-authenticated CLI command (`ipa-getkeytab`, `ipa-client-automount`, or ticket validation)
- **THEN** the task SHALL pass its per-purpose credential cache via the process environment rather than depending on the host's default cache

### Requirement: Tickets are minted into pre-cleared per-purpose caches
Each distinct privileged operation SHALL use its own credential cache, created fresh for that purpose and removed (pre-cleared) before each mint, so a stale or expired ticket is never reused.

#### Scenario: Stale cache is cleared before mint
- **WHEN** the role acquires a ticket for any of its privileged operations
- **THEN** the credential cache for that purpose SHALL be deleted immediately before the ticket is minted into it

#### Scenario: Distinct purposes use distinct caches
- **WHEN** keytab validation, keytab retrieval, and client automount reload each need credentials in the same run
- **THEN** each SHALL use a credential cache dedicated to its own purpose

### Requirement: Keytab validation gate semantics are preserved
Validation SHALL authenticate the `nfs/<nfs_server_host>` principal from the local keytab without failing the play, and keytab retrieval SHALL run only when the keytab is missing or validation fails.

#### Scenario: Valid keytab skips retrieval
- **WHEN** the keytab file exists and validation acquires the service ticket successfully
- **THEN** validation SHALL report no change, retrieval SHALL be skipped, and no fetch ticket SHALL be minted

#### Scenario: Missing or invalid keytab triggers retrieval
- **WHEN** the keytab file is missing, or validation fails to acquire the service ticket
- **THEN** retrieval SHALL run on the NFS server using a locally minted `host/<nfs_server_host>` ticket as specified

### Requirement: Shuttled admin tickets live only as long as the consuming command
Credential caches shuttled to clients SHALL be removed after the consuming command completes, and no admin credential cache SHALL remain on the NFS server.

#### Scenario: Client holds no admin ticket after reload
- **WHEN** the automount-reload handler finishes executing `ipa-client-automount` on a client
- **THEN** the shuttled admin credential cache SHALL no longer exist on that client

#### Scenario: NFS server holds no admin ticket after retrieval
- **WHEN** keytab retrieval finishes on the NFS server
- **THEN** no admin credential cache SHALL exist on the NFS server

### Requirement: Ticket lifecycle tasks report no change and never mask real change
Pre-clear, mint, shuttle, and cleanup tasks operate on ephemeral Kerberos state and SHALL report no change. Tasks that consume tickets SHALL keep change status derived from real state: validation is read-only, keytab retrieval reports changed only on successful retrieval, and the automount-reload handler reports changed only when it executes after an exports change.

#### Scenario: Ticket hygiene tasks never report change
- **WHEN** any pre-clear, ticket-acquisition, cache-copy, or cache-cleanup task runs
- **THEN** it SHALL report unchanged

#### Scenario: Steady-state re-convergence stays a no-op
- **WHEN** the role converges a second time on an already-converged host with a valid keytab and unchanged exports
- **THEN** none of the new ticket tasks SHALL execute in a way that reports change, and the total changed-task count SHALL remain 0
