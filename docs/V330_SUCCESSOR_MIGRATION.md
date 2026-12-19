# V33 successor: additive Sandbox migration and recovery

Scope: local candidate only. No working database migration, backup, deployment,
historical rewrite, trigger installation, Google write or external integration
change has been performed. Production V32.9 and its AMCU cycle are outside scope.

## Why schema additions are necessary

Existing check/source links identify a source ID, but cannot preserve a different
version of that fact for each completed cycle. Existing evidence stores a document
but cannot express a reviewed per-record identity mismatch or an explicit approval
of a particular undated fact. Existing application updated_at can describe notes,
not the factual verification of the manager. Reusing those fields would invent
coverage, overwrite history or substitute the publication date.

`nazk_v33.schema` adds five tables, without changing existing result/document rows:

* `nazk_v33_facts`: check ID + source ID primary key, exact payload and material
  fingerprint. Open cycles can be extended; completed cycle snapshots are frozen.
* `nazk_v33_proofs`: immutable reviewed document, person name/RNOKPP snapshot,
  originating history row/supplier, method, certificate date, concrete fact version
  when required, evidence ID, actor/time/reason. A unique documentary key makes
  factual proof insertion repeatable. Existing evidence/events remain canonical
  document/history UI; no parallel history UI is introduced.
* `application_manager_observations_v33`: application-local name, locally verified
  RNOKPP, actual observation timestamp, actor and optimistic observation revision.
  Pending edits cannot update supplier_managers or its validity intervals.
* `application_manager_adoptions_v33`: immutable per-observation adoption decision
  in the same transaction as the official qualification transition and its effects.

* `nazk_refresh_required_v33`: one derived state row per changed supplier, monotonic
  revision and acknowledged revision. Reader increments it only in the committed
  supplier savepoint. It is not a work queue and does not select reconciliation
  work. The displayed count is distinct suppliers still needing acknowledgement.

Indexes cover exact supplier keys, person name/tax pairs, proof methods/dates,
current contracts, checks and tasks. The normalized full-name expression index
uses the same deterministic NORMALIZE_NAME as existing matching; reference writer
connections now register this function too. Its initial creation reads the current
registry once, not once for each changed supplier. No evidence/result backfill is
performed. All DDL uses execute, never executescript inside a supplier savepoint.

## Legacy evidence

Verified qualification-certificate documents remain eligible for the same history
identity, using strict sentence_date < document_date. Across history rows/suppliers,
only an established normalized full name + verified 10-digit RNOKPP pair qualifies.
Unknown identities are never transferred solely by name. Generic historical
responses are not silently reclassified as certificates or per-record findings.

Old completed checks without a cycle-specific snapshot use the existing historical
source snapshot with `cycle_snapshot_verified=false`, or an explicit missing-evidence
placeholder. Current registry facts never masquerade as the historical decision
basis. The exact old cycle cannot be reconstructed automatically; a separate
read-only inventory and individual documentary review are required if owners want
that evidence adopted. No mass review or historical result rewrite is scheduled.

Only actual newly received active/unsuccessful transitions enter application manager
adoption. An unchanged full sync does not replay historical applications. Missing
actual observation times preserve current data with a diagnostic reason; neither
publication time nor unrelated application updated_at substitutes for observation.

## Forward plan, requiring separate deployment authorization

1. Read `D:/AI/Codex/Projects/PQM-DEPLOYMENT-OPERATIONS-REGULATION-UA.txt` and the
   applicable working-DB retention/backup policy before any backup/deployment work.
   Check independent background queues as well as schedulers, jobs and leases.
2. Obtain exact deployment SHA, schema inventory and a read-only legacy-evidence
   inventory. Measure one-time normalized-index creation on a representative
   disposable copy; verify disk/RAM. No historic records are modified by inventory.
3. In an isolated environment, run schema initialization twice, verify foreign keys,
   old table/result/document digests and all current contracts. Rehearse interrupted
   transaction/rollback. Review unknown identities and missing snapshot limits.
4. After independent acceptance and separate deployment approval, initialize the
   additive schema under the existing deployment procedure. No new scheduler,
   trigger, Google Writer or integration setting is introduced by this release.
5. Verify actual first establishment, replacement and return, both qualification
   outcomes, unchanged new-application controls, and task/document history.

## Atomicity and recovery

Reader owns supplier data, manager history, receipt, technical notification revision
and portion counters in its existing supplier savepoint. It performs no NAZK task,
check, fact, proof or registry writes/callbacks. A failed supplier rolls back its
marker too. Actual manager_updates increments only after RELEASE, excluding
Preview, conflicts, noops and rolled-back changes. Apply success is independent
of a later NAZK refresh.

The existing штатний registry refresh captures pending revisions before claiming
its existing lease. It fetches the registry as before, then reconciles actual active
suppliers plus unfinished NAZK tasks in portions of 50 under existing ownership
fences. Portions are atomic and restartable through the next normal refresh; no
new queue, worker, schedule or automatic launch exists. Only full successful
reconciliation may acknowledge the captured revisions, in the same transaction
as successful owned scheduler completion. Fetch/reconciliation/finish failure or
interruption leaves notification state pending. A new revision after the captured
watermark remains pending even if the refresh observes that manager. Acknowledgement
never deletes/reset revisions. Concurrent updates serialize in SQLite; repeated
older acknowledgements cannot erase a newer revision.

GET /api/nazk-refresh-required is authenticated and read-only. The persistent banner
is loaded after authorization and refreshed on display polling, focus and Apply
completion. Display polling starts no NAZK operation. State survives reload, relogin
and process restart. The main-page warning uses existing theme styles.

Qualification ingestion/adoption remains one transaction with its scoped NAZK
effects. Its adoption ledger cannot commit separately. Other existing authorized
manager sources reuse the common scoped engine. Same-name changes between verified
distinct RNOKPP values close the old identity and require explicit officer confirmation;
they never rewrite the old check's person.

Reader plan storage accepts old plain JSON and new `PQM33Z\0` + zlib BLOB in the
existing plan_json field. Revision and public fields are unchanged. Compression is
performed before the first plan UPDATE, shortening the large Preview write lease.
Polling can use details=0; one full Preview remains available. A 50 ms fairness yield
occurs only after a committed portion, never inside a supplier transaction.

For rollback to the agreed V32.9 code, stop workers and reconcile unknown operation
outcomes first. Preserve all new proof/snapshot/observation/adoption/notification tables and
business changes. Drop only the new derived `ix_nazk_v33_normalized` index before
returning to a writer that does not register its SQL function. Do not restore a DB
blindly or delete receipts/history. V32.9 ignores the new Reader technical tables;
returning to the frozen NO-GO V33 reader is not an approved rollback target. Any
future rollback procedure and working-DB action require their own authorization.

## Local material policy

Canonical policy: `D:/AI/Codex/Projects/PQM-LOCAL-MATERIALS-POLICY-UA.txt`, all PQM
versions. Original V33 remains independently NO-GO. Successor independent acceptance,
deployment, practical acceptance and post-release audit are pending. Preserve both
candidates, original manifests/SEAL, original independent protocol/diagnostics,
canonical base Git store/alternates, owner decisions and unique successor evidence.
No historical cleanup is authorized. Temporary fixture resources only are removed
after successful result capture and process/connection shutdown.
