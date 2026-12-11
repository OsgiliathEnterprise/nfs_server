# Design

## Context

Three call sites acquire Kerberos credentials today:

| Site | File | Today | Ticket |
|------|------|-------|--------|
| Keytab validation | `tasks/nfs-server.yml` | `command: kinit -k -t <keytab> nfs/<host>` into the ambient cache; `changed_when: false` + `failed_when: false`; gates retrieval on `rc > 0` | keytab, local (NFS server) |
| Keytab retrieval | `tasks/nfs-server.yml` | `shell:` `echo <pw> \| kinit admin` then `ipa-getkeytab -s <idm> ...` | admin password, on the NFS server |
| Automount reload | `handlers/main.yml` | `shell:` `echo <pw> \| kinit admin` then `ipa-client-automount -U`, looped `delegate_to` each client | admin password, on every client |

Constraints: the monorepo AGENTS.md pattern table (native module over shell; per-purpose pre-cleared scratch caches; derived values in `tasks/facts.yml`; shuttled result bytes via `slurp` + `copy: content:` are an exempt row; shell exceptions must carry a justification comment); the idempotence capability from completed change `2026-08-23-make-nfs-server-idempotent` (its design D2 blessed the in-shell `kinit admin` — this change supersedes that part); `community.general` is already in `requirements-collections.yml`; `freeipa.ansible_freeipa` ships no keytab-management or client-side automount module (verified against the installed collection: no `ipakeytab`; `ipaautomount*` modules manage the IPA-side maps, not the client-side `ipa-client-automount` tool).

See proposal.md for motivation.

## Goals / Non-Goals

**Goals:**
- All tickets minted by the role come from `community.general.krb_ticket` into pre-cleared, role-owned scratch caches; zero in-shell `kinit`.
- The realm admin password touches exactly one host: the FreeIPA server.
- Steady-state re-convergence stays all-changed=0 (molecule `idempotence` gate).
- The keytab-retrieval gate (`valid keytab ⇒ no admin ticket, no fetch`) is preserved exactly.

**Non-Goals:**
- Migrating `tcharl.ansible_securehost`'s remaining `kinit` usage (separate future change on that role).
- Replacing `ipa-getkeytab` / `ipa-client-automount` themselves (no native modules exist; shell exception stands).
- Changing default variables or the role's external interface (`company_realm_password` remains required).
- Touching `tcharl.ansible_orchestration`'s `tasks/_krb_ticket.yml`.

## Decisions

### D1 — Mint `admin` tickets on the FreeIPA server and shuttle the cache (Option B), over local minting (Option A)
The user chose Option B. `community.general.krb_ticket` mints `admin` once on `groups[idm_group][0]` (password mode, `no_log: "{{ secure_logs }}"`); the cache bytes are read with `ansible.builtin.slurp` and written on the consumer with `ansible.builtin.copy: content: "{{ ... | b64decode }}"` — the AGENTS.md "shuttled result bytes" exempt row, so binary ccache content never passes through Jinja string handling. The consuming CLI runs with `environment: KRB5CCNAME: <path>`.
*Alternative rejected:* Option A (mint locally on the NFS server/client) keeps the pattern simpler but still lands the realm admin password on every client — it preserves the exact leak this change exists to remove. The `_krb_ticket.yml` doctrine ("privileged principals must mint on idm; the realm admin password never flows to a client") decides this.

### D2 — Inline the exemplar task pattern; do not include another role's `_krb_ticket.yml`
Follow the nameserver/securehost exemplars exactly: *ensure cache dir (0700, root) → pre-clear cache → `krb_ticket`* minted with `become: true`, `changed_when: false` on hygiene tasks and on the mint (ephemeral session state, not configuration). `tcharl.ansible_orchestration/tasks/_krb_ticket.yml` is the polished shared include, but reaching into another role's `tasks/` violates monorepo rule 4 without a change on that role; both exemplar roles inline for the same reason.
*Alternative deferred:* promoting the include to a shared location — a monorepo-level refactor, out of scope here.

### D3 — Per-purpose caches, paths as facts in `tasks/facts.yml`
One cache per purpose (pre-clear makes each mint fresh):

```
nfs_server_scratch_cache_dir            = /tmp/nfs_server          (on idm AND on the NFS server/clients)
nfs_server_keytab_validation_ccache     = <dir>/<nfs_server_host>-keytab-validation.ccache   (local to NFS server, keytab mode)
nfs_server_keytab_fetch_ccache          = <dir>/admin-keytab-fetch.ccache                      (minted on idm → shuttled to NFS server)
nfs_server_automount_reload_ccache      = <dir>/admin-automount-reload.ccache                  (minted on idm → shuttled to each client)
```

`krb_ticket` shells to a Kerberos CLI that cannot create the cache's parent directory, so the directory is ensured on every host that hosts a cache (NFS server for validation; idm for the two admin mints; each client for the shuttle target). Sharing one cache across purposes was rejected: the automount handler could reuse a stale/expired ticket left by a keytab-repair run.

### D4 — Gate translation: `rc > 0` → `is failed`
`krb_ticket` fails the task instead of surfacing a usable rc gate value, so the validation task uses `ignore_errors: true` + `changed_when: false` and the retrieval `when:` becomes `(not keytab_stat.stat.exists) or (validate_keytab is failed)`. This is the single highest-risk line of the change: a wrong translation (e.g. dropping the error tolerance entirely) fails the play on every fresh host where the keytab does not exist yet; a wrong gate (`when:` still on `rc`) makes retrieval fire unconditionally and breaks the idempotence gate. Corrected during apply: the original design said `failed_when: false`, but that erases the failure from the registered result (`is failed` then always false), silently disabling the repair path — integration converge proved it (stale keytab, fetch skipped). `ignore_errors: true` keeps the play going while still registering `failed: true` for the gate.

### D5 — Remove shuttled caches after use, deviating from the exemplars
After the consuming command, a `file: state: absent` + `changed_when: false` task deletes the shuttled cache on the consumer (NFS server / each client). The exemplars leave their scratch caches (minted and consumed on the same host, in `/tmp`, root-only dir), but Option B deliberately relocates a live admin ticket onto hosts that never held one before; "ticket lifetime = command lifetime" closes the window the shuttle opens. The caches on the idm host are not deleted after use — they are pre-cleared before every mint (D3), so reuse of a stale ticket is already impossible.

### D6 — Idempotence placement
Both shuttles sit on already-conditional paths, so steady-state reconverge never runs them:
- retrieval shuttle: gated by D4 (runs only on keytab repair — a real change);
- automount shuttle: inside the handler, which fires only after an `/etc/exports` change.
Ticket hygiene tasks (`file` absent/dir, `slurp`, `copy` of ticket bytes, cleanup) carry `changed_when: false` per the doctrine "the scratch cache is ephemeral state, not configuration" — honest, not masking: they mutate no persistent configuration, and no *state-changing* task is blanket-suppressed. The handler keeps its existing `changed_when: true` (event-driven, blessed by the prior design D2); retrieval keeps `changed_when: get_keytab.rc == 0`.

### D7 — Shell exception justifications become task comments on the two survivors
Per the shell exception rule, the `ipa-getkeytab` task and the `ipa-client-automount` handler each carry a comment stating why no native module exists (collection verified: no keytab-management module; `ipaautomount*` manage IPA-side maps, not the client autofs/sssd tooling). The validation task becomes pure module usage (no shell comment needed).

## Risks / Trade-offs

- [D4 gate mistranslated → play fails on fresh hosts, or retrieval runs every converge] → use `ignore_errors: true` (not `failed_when: false`, which erases the failure from the register and silences the repair path) on the validation task; the molecule `idempotence` step is the mechanical gate; verify on a fresh converge (keytab absent) and a reconverge.
- [`krb_ticket` keytab-mode differs subtly from raw `kinit -k -t` (e.g. behaves differently on a keytab with wrong kvno)] → validation is best-effort (`ignore_errors: true`); any failure lands on the repair path (fetch fresh keytab), which is the correct conservative outcome.
- [Ticket bytes transit the control node during `slurp`/`copy`] → accepted trade-off: bytes live in control-node memory only, the ticket is time-boxed and consumed within the same task sequence, and SSH transport is encrypted; the alternative (password on every client) is strictly worse.
- [Client unreachable during the handler loop] → preserve today's best-effort semantics: the per-client shuttle/CLI/cleanup tasks keep `failed_when: false`, mirroring the current handler comment ("clients may be unreachable").
- [`copy: content:` of `b64decode`ed bytes corrupts the ccache → CLI silently uses no ticket] → canonical shuttle row from AGENTS.md (same pattern as cert/keytab shuttles elsewhere in the monorepo); `ipa-client-automount -U` failing on an unreachable KDC surfaces via the verify tests.
- [Admin ticket exists briefly on clients (new exposure vs today's ambient-cache ticket, which persisted until expiry)] → strictly better than status quo: same reachability, bounded lifetime (D5), root-only 0700 directory.

## Migration Plan

Conventional molecule cycle on the host-OS scenario (`destroy → converge-monorepo → idempotence-monorepo → verify-monorepo`, then reconverge for idempotence), no data migration, no variable changes. Rollback is a clean `git revert` of the single role commit — the ambient-cache behavior of the old tasks is fully independent of the new scratch caches.

## Open Questions

None.
