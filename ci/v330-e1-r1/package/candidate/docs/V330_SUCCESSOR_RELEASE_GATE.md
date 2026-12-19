# Current V33 successor Release Gate

This is a local versioned gate, not a CI/deployment authorization. Test the exact
tree identified by CANDIDATE-TREE.json and SEAL. Do not claim historical FAIL,
ERROR, SKIP, unavailable Linux/container checks or interrupted resource runs PASS.

## Required local contracts

* `validation/test_v330_reader_current.py`: current Reader field/direction/time/receipt,
  optimistic revalidation, one-shot apply, rollback/restart/counters contracts.
  It inherits all 27 historical cases, replaces only the explicitly superseded
  inline-NAZK dependent assertion with no-task-write/actual-marker assertions,
  and adds actual marker rollback. Original Reader tests remain byte-identical.
* `validation/test_v330_nazk_notice.py`: real Apply and штатний refresh, no-change,
  partial results, fetch/reconcile/finish errors, unfinished portions, generation
  races, repeated acknowledgements and retry without duplicates.
* `validation/v330_notice_restart.py`: two actual processes, one owned database,
  persisted warning and unchanged tasks; cleans only its owned resources.
* `validation/test_v330_http.py`: real routes/RBAC/transport and both sheets.
* `validation/test_v330_successor.py`: current Sandbox manager, identity, date,
  per-record/combined/undated coverage, current qualification controls, history,
  repeatability, active eligibility and rollback contracts. Production fallback
  compatibility tests do not replace these Sandbox tests.
* `validation/test_v330_taxonomy.py`: versioned exhaustive subject x residency
  matrix including nonexistent; inherits every other assertion of the immutable
  root manual-classification module. The old exhaustive assertion is preserved
  under its original ID and FAIL evidence, not weakened or silently skipped.
* Current PDF contract:
  `validation.v329_completed_test_operational_tasks.OperationalTaskCardTests.test_active_task_renderer_installs_amcu_row_save_handler`.
  The original PDF literal assertion remains historical FAIL. Product PDF actions
  are unchanged. `v330_successor_browser.py` additionally checks actual saved PDF
  keyboard download, exact bytes, invalid/missing file 404 and authentication.
* `v330_successor_browser.py`: real local handler, 1536x790 at 100%, light/dark,
  winter off/on, ten record links, keyboard focus/native form styles, no page
  errors or unexpected background tracebacks. Persistent warning is checked after
  modal close, reload, logout/login and actual штатний refresh completion. Both new proof methods and explicit per-record
  missing-date approval use existing theme controls.

## Resource contracts

`v330_successor_resources.py` measures Preview, Apply and then a separate actual
штатний NAZK refresh. Apply must leave complete task rows unchanged, write no NAZK
task/check/fact/proof records, and report the actual committed manager count.
Each phase records query counts, portion write
leases, peak RSS, independent SQLite writer latency/errors, DB/WAL/SHM peaks,
compact HTTP response sizes, full status size, actual Google fixture GETs and
normalized-registry lookup EXPLAIN. It must finish the 10,000+dependent case;
interruption is ERROR. Independent writer errors are FAIL, not functional PASS.

Run one manager change against 100/500/1000/10000 unrelated managers/tasks, 100 real
manager changes + tasks, 10,000 without tasks, and 10,000 with actual active
qualifications, checks, snapshots and old/new tasks, with a 100,000-row registry.
Only upstream Google/NAZK network responses are fixtures; task callbacks are not
stubbed. Apply intentionally has no NAZK callbacks under the final TZ. Independent
writer timeout stays 2 seconds, timeout is not raised and summary is not an eligibility
gate. Exact keys/indexed predicates must precede dependent joins. Ordinary
100/107/428/1000/5000/7000/10000 Reader probes remain in v330_scale.py.

Local durations and RSS are measurements, not a Render SLA. Independent Linux
acceptance must apply actual worker/memory limits, include realistic proof history,
and assess the one full Preview response separately from compact polling.

## Independent acceptance, before any release decision

1. Independently verify full logical tree, patch round-trip, original input SEAL,
   protected test/manifest hashes, public assets and sparse historical-file OIDs.
2. Use a separate owned DB/process; do not reuse the implementation test results
   as independent evidence. Canonical env/fixtures can be reused by verified bytes.
3. Repeat all business/HTTP scenarios, real crash/restart and concurrent decisions;
   test notice watermark races, owned job finalization rollback and refresh partial
   failure; inspect authorship, documentary links and immutable cycle snapshots directly.
4. Extend registry/proof population, cross-history/supplier identity ambiguity,
   calendar/offset boundaries and both newly received official decision outcomes.
5. Repeat browser tests with semantic result changes, saved documents and theme,
   focus/contrast/seasonal matrix. Test actual target Chromium and Linux deployment
   dependencies; no UI or current application-control exception is implied.
6. Run full Python regression and current versioned replacements. Keep raw old
   PDF/taxonomy FAILs separately, and reject any unexpected new error. Stage only
   required omitted historical fixtures from exact canonical OID into owned staging;
   no missing fixture counts as PASS. Local fixture redirect is hash-checked and
   does not make Linux staging self-contained.
7. Run Container Gate where a local daemon/base image is available, then target
   Linux limits. No CI, Git publication, integration or Render action is authorized.
8. Keep CSV C1 open: pending affects registry CSV last-application date. Only the
   proposal in the handover is prepared; CSV/export method bodies must match the
   frozen candidate. It needs a separate owner decision and separate patch.

STOP after local handover until independent acceptance. Original NO-GO remains
immutable; successor results do not retroactively change it.
