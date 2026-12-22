# Spec Delta

## ADDED Requirements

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

## MODIFIED Requirements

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

## REMOVED Requirements

### Requirement: Admin tickets are minted only on the FreeIPA server
**Reason**: Superseded by splitting keytab retrieval (which now authenticates locally with `host/<nfs_server_host>` and never mints an `admin` ticket) from client automount reload (which still mints an `admin` ticket on the FreeIPA server).
**Migration**: Satisfied by `Keytab retrieval authenticates with the NFS host's own principal` and `Admin tickets for client operations are minted only on the FreeIPA server`.
