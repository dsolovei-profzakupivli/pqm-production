V31.4 additive local acceptance

Baseline: d9ca23f494ad2d911ff0bba429f827a8998f77ff
Baseline tree: 2b3e330de1ae6f2136111ad619a6101217fef889

python -B validation/v31_4/release_gate.py --phase integrity
python -B validation/v31_4/release_gate.py --phase local --output <isolated-output> --browser

Gate filesystem layout (E6 infrastructure correction):
--work-root selects an existing parent for one unique .v314-gate-* workspace;
the default is the source ROOT itself, not /tmp or the artifact directory.
The native Docker command uses --work-root /app. Real os.link/samefile probes
cover every available protected/owned source before children execute; failure
is fatal, with no copy fallback. No filesystem identity is assumed from names.
PQM_V311_TEMP points only to workspace/children; PQM_V314_OUTPUT and DML/browser
CLI outputs point to workspace/proofs. --output is exclusively final evidence,
outside the source root, on any filesystem. Caller temp hints are recorded,
never used as an alias for --output. Workspaces/output claims are run-exclusive.
Logs, machine JSON and browser PNG are exported on success OR child failure;
synthetic DBs/source staging are not exported. This run's workspace is removed
only after successful export. On export failure it is retained for recovery.
--phase evidence --output <folder> --browser validates hashes, mandatory child
order/exits, machine/browser artifacts, link coverage/path inheritance/cleanup
and source-contract identity. Missing/resealed-incomplete packages fail closed.
The workflow checks the exported package on the host after Docker exits; the
final resource verdict independently requires the same native Gate package.
Windows split-volume probes are not Linux/Docker acceptance. Docker smoke and
actual /app vs /evidence device/link facts remain mandatory during E6.

Predeploy uses synthetic databases only. It never installs Live objects.
A separate browser runtime is required when --browser is requested. The
browser harness uses unchanged PQM shell/CSS and exact registry request,
sequence and renderer functions with the real local synthetic API. Unrelated
application startup/helpers are omitted. Real HTTP 503 is tested separately;
the browser injects the same error response to test presentation deterministically.
A second browser test loads every original PQM script without component stubs,
uses the actual local authenticated API, exercises both themes/page/search and
records page errors, HTTP 500 and non-read requests separately.

Old WAL behavior/assertions are routed to exact baseline source blobs with
unchanged historical tests. Current equivalents prove durable revisions,
coherent generation and fail-closed behavior. Historical files are not edited.
The historical stage uses hard links for unchanged files and materializes
only three baseline code blobs; this is not a second full repository copy.

The E1/E2 operation catalogue and its strict failures are pinned in a NEW
accepted_e12.zip. e12_catalogue.py reuses its unmodified operation definitions
and initializes only an isolated test fixture. The original accepted files
and all pre-existing repository archives/pins remain unchanged.

Current Gate requires actual child process completion/exit codes and checks
source hashes. A self-reported receipt is never an execution substitute.
Trusted CI must additionally pin the independently accepted exact tree before
executing any entrypoint; arbitrary rewritten entrypoints cannot self-attest.

E6 preparation adds resource_server.py: the unmodified V31.3.2 HTTP server,
client, sampler, completion/phase contracts and resource validator are reused.
Only the synthetic fixture reset is extended with native guarded install/check
before warmup. v314-setup.json binds 46 triggers, one table, all four domains,
schema manifest and epoch to the original server/run identity. The additive
resource_verdict.py rejects missing/incorrect/late setup before delegating every
original resource assertion. No runtime/startup/read-path migration is added.

The separate v314-resource.yml requires externally approved exact SHA/tree.
workflow_dispatch uses mandatory inputs; branch-only push uses independently
configured PQM_V314_APPROVED_SHA / PQM_V314_APPROVED_TREE repository variables.
Empty/stale variables FAIL CLOSED. They must be configured only after separate
publication approval. HEAD never supplies a missing approval. No repository
variables, Actions runs or remote branches are changed by local preparation.
The workflow runs native Gate and both browser harnesses in Linux before the
full resource workload; no alternative staging or historical assertion edits.
The image has a pinned Playwright package and its browser dependencies.

resource_smoke.py is a Windows-only reduced protocol smoke (50/60 suppliers),
five actual cycles per group, with explicit native installation. It is never
Linux resource acceptance. Full CI remains 15,227 / 15,603 and five cycles.

Guarded rollback acquires BEGIN IMMEDIATE before reading/validating epoch in
the same transaction that drops objects. A mismatch rolls back and propagates
a nonzero CLI exit. install already checks inside its write transaction;
check uses one read snapshot, including when called from that write transaction.
No accepted triggers, SQL/witness limits or application business logic changed.

Linux criteria remain: memory.max=2000000000, peak<=1600000000,
reserve>=400000000, growth<=64MiB, swap/OOM/OOMKill=0, HTTP500=0,
all A/B/C_conflicts/C_actual scenarios and trusted external final measurements.
No commit/push/CI/merge/deploy/Live migration was performed.

Historical Linux child only: UID/GID 10001, empty supplementary groups, zero effective/permitted/ambient capabilities, no_new_privs=1. Parent stages under a unique source-root directory on the source filesystem, captures logs and cleans it before later groups. Historical source files are never chowned. Child data/default logs are privately owned; final /evidence export remains in the existing parent lifecycle. Windows is a native control, never Linux credential acceptance. Root diagnostic FAIL remains preserved in run 47161301229.
