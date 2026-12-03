PQM V31.4 local migration boundary

The approved E1/E2 v3 plan is preserved byte-for-byte in edr_cache_v314.json
and in install.sql / rollback.sql. Its embedded proposal-status string is an
historical label; the current local authorization and acceptance status are
recorded by the V31.4 candidate manifest, not by rewriting the accepted plan.

There are 46 triggers and one bounded metadata row. A JSON collision witness
is capped at 10 table slots / 2048 UTF-8 bytes. It is transactional scratch,
not a growing log and not a registry cache key.

Only explicit edr_cache_migration.py actions can install/remove the schema.
The CLI requires Sandbox policy, native destination ownership attestation,
explicit database path and the expected source schema digest. Rollback also
requires the independently recorded epoch. No startup, GET, Pre-Deploy or
cache miss installs objects on persistent storage.

The three post-failed-FK-INSERT scalar last_insert_rowid() diagnostic FAIL are
preserved as FAIL. All 16 runtime ID-use sites were audited; successful-write
ID flows and failed-write/retry branches were tested. No application effect
was found for this runtime. This does not claim SQL-diagnostic equivalence.
Any new ID retrieval or new trigger-dependent table must repeat the audit.

Changing/removing a trigger or dependency schema makes the registry return a
retryable unavailable response; no stale or WAL-key fallback is allowed.
The old code's return values and source business rows are preserved by the
trigger study. total_changes includes trigger metadata writes; direct business
counts must continue using the established native cursor/operation counters.

Live installation, maintenance, backups, migration and rollback require a
separate approval. Hot in-place database replacement is unsupported. Restore
requires stopped writers/readers, WAL-aware procedure, new epoch and empty
process caches. No Live action was performed during this implementation.
