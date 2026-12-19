# Sandbox V33.0: Google → PQM

Local candidate based on commit `0236fd248628ddb504f8d030b1c0c1223e06b119`,
tree `8534062ea146f6e85ce1809755e680a300e8f545`.
Independent acceptance, CI and deployment require separate owner approval.

The Reader uses existing OAuth and authorized Google GET transport. Each selected
sheet is read in full as A:O; the opposite sheet contributes B:B only for duplicate
identity control. It never writes Google or imports A/C/F/H/P. B is a literal
text key; numeric cells are not converted into supplier identities.

`google_reader_cycle.py` plans allowed changes against original PQM verification
state. D/E/I/L follow the factual verification instant, including conservative
legacy midnight handling. A newer incomplete D/E/L is a whole-supplier conflict.
G/J/K/M mirror confirmed source values, including blanks. N/O use original I;
missing names may be filled, clearing existing names or O's dash is a conflict.

Each sheet independently owns one current cycle and one last successful summary.
The current row stores immutable `plan_json` separately from small mutable progress.
Ready/results expire after 30 minutes for API use; a new explicit Preview replaces
the previous current row. No run history table, trigger or scheduled Reader exists.
Existing factual history, receipts, manual classification history and Writer tables
remain. Last supplier receipt rows use the existing canonical upsert contract.

States: loading → ready → applying → completed/failed; ready → canceled.
Apply requires sheet, cycle ID, Preview revision, authenticated owner and explicit
confirmation. It is claimed once under an immediate SQLite transaction. A fresh
full source read precedes Apply. Each supplier is compared with its reviewed source
and PQM guards inside a write transaction. Stale suppliers are skipped; no new plan
is generated during Apply. Missing source rows never clear PQM data.

Writes use 50-supplier portions and a savepoint per supplier. Profile, manager,
verification event, existing dependent NAZK operations and receipt share that
savepoint; readback must match. The Reader path skips the already-completed schema
migration in NAZK materialization because `executescript` would commit a savepoint.
Portion counters commit with that portion's data. Technical receipt writes do not
count as business updates. A process interruption preserves confirmed portions;
there is no automatic replay or resume. A fresh Preview is required after failure.

Last sheet success is replaced only after error-free completed Apply with at least
one successful supplier, including validated no-ops. Conflicts/stale skips may
coexist with success. Zero success, cancellation or a technical error preserves the
previous successful summary. Completion time and per-supplier receipt time are
separate from factual verification I.

Manual `nonexistent` classification reuses existing revisions, authorship, history
and cancellation. Its group has no target sheet and is excluded from append/CSV
eligibility; it does not delete suppliers or alter their EDR termination status.

Sandbox direct Writer mutation routes, automatic startup and continuation are
blocked. Historical Writer code/data/credentials remain. The three independent
Prozorro/customer-request/NAZK schedulers retain their existing execution behavior.

The sole admin Reader launch is on EDR monitoring. The administration card contains
connection controls and last successful sheet summaries, without Reader execution
or a schedule. The modal uses the shared layout with one content scroll and fixed
header/footer, tested at 1536×790 in both palettes.

Runtime boundary: the existing single Python HTTP process with background threads.
Process ownership recovery is not a distributed lease for multiple web processes.
The local whole-sheet probes use synthetic owned storage and a mock Google/OAuth
boundary; they do not constitute native Sandbox acceptance or a live resource SLA.

Canonical material policy: `D:/AI/Codex/Projects/PQM-LOCAL-MATERIALS-POLICY-UA.txt`,
applicable to this and subsequent PQM releases. V32.9 owner UI acceptance is recorded
as accepted; Render Gate46 remains NOT_RUN. V33.0 independent acceptance and local
material post-deployment audit are pending. Preserve base identity, unique patch,
manifest/SEAL, owner approval and necessary evidence; historical deletion has no
approval. See the external handover package for exact identities and statuses.
