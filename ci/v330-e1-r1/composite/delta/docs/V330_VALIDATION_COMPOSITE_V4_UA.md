# V33.0: composite validation v4, LNX-1–LNX-5

Пакет є окремим validation candidate. Product AS
2a81abdde120149860c1809b115428922a703fe9, product tree
9c4be894294f607c2cb585ccdf5d0dca239a2050 і всі1452 files незмінні.
Новий validation delta та effective product+validation tree мають ОКРЕМІ точні
ідентичності у VALIDATION-MANIFEST.json/MANIFEST/SEAL. Не називати composite tree
старим product AS/tree й не створювати новий продуктовий AS.

## Pins та source guards

VALIDATION-MANIFEST.json знаходиться поза /app, в /gate-provenance. Його exact
SHA256 передається явним build ARG PQM_VALIDATION_MANIFEST_SHA256 і записується в
ENV PQM_V330_VALIDATION_MANIFEST_SHA256. Runtime path —
PQM_V330_VALIDATION_MANIFEST=/gate-provenance/VALIDATION-MANIFEST.json.
Manifest охоплює product commit object/tree/full1452 files, кожен новий validation
file, окремий validation tree та повний effective inventory/tree. Self-pinning
source cycle відсутній: manifest не входить у /app source set.

Gate v4 перевіряє commit OID→product tree, product file set, inherited1379 та
predecessor pins, exact validation delta й повний effective inventory до/після
виконання, також при FAIL. Невідомі файли, generated logs, bytes/mode aliases
відхиляються. Єдине успадковане dependency виключення node_modules не розширено;
dependency stack фіксується base digest і незмінним frozen lockfile.

## Незмінні контури й активні adapters

57 standard job names, current142, regression2565/16 slots, history84/25 jobs,
document10+3 guards, host-driver tests18, повні browser flows, platform10,
9 technical resource probes +large-preview,2 exact retired SKIP збережені.
Нові LNX tests/preflight обліковуються ОКРЕМО, не замінюють ці inventories.

LNX-1: child_v4 не передає stale protocol/cache overrides. Штатні defaults
server.py і незмінний Sandbox guard ідуть за fixture DATA. Data/DB/log/tmp ownership
та inherited clean() лишаються; чужі overrides не легалізуються.

LNX-2: run_local_release_v330_v4 встановлює bounded adapter тільки на current
stage_dynamic_package_files. Regular copies у перевіреному own temporary tree
отримують лише owner-write, до/після repeat copy2. Bytes, source mode, executable
bits, ownership, no-symlink/no-shared-inode/path guards збережені.

LNX-3: history_runner_v4 змінює лише Messages transport branch. Всі copied files
та необхідні parent directories для pinned overlays/113 hydrate належать own
Messages trees. Workflow, HISTORICAL_COMPONENTS, sandbox_runtime/app.js, EDR,
integrated overrides, chat/navigation, flattened tests та hydrate write sites
покриті. Originals, parent/workflow/closure hashes,21 IDs/assertions unchanged.

LNX-4: suite_v4 змінює лише module-local tempfile reference у незмінному taxonomy
fixture. Proxy приймає рівно два підтверджені call sites, не змінює __file__, module
origin, global tempfile або cwd. Current job виконує12 methods; HTTP temp-site
probe окремий (--taxonomy-http-probe), не додається в current142.

LNX-5: wrappers v4 зберігають primary traceback/consumed stderr/stdout/result ДО
cleanup. Closed/BrokenPipe/timeout/cleanup errors лишаються окремими diagnostics;
незавершений flow/missing result не стає PASS. Всі inherited browser assertions
AST exact; змінюються лише явні startup/read/cleanup/evidence boundaries.

## Immutable image: план, не виконаний build

validation/Dockerfile.v330-gate-v4 успадковує EXACT Gate base:
ghcr.io/dsolovei-profzakupivli/pqm-v330-gate-ci@sha256:4287308d7768a4dd76e2d323043fb865e00f62561e4303fb6496b258c6812906.
Жодних apt/pip/pnpm installs не потрібно. Build context delta/ містить ТІЛЬКИ
approved new files, COPY не замінює1452 inherited paths. Manifest copied окремо,
root-owned read-only. UID10001 і dependencies успадковані; entrypoint — Gate v4.

Після окремого дозволу: перевірити trusted package/manifest SHA, сформувати
allowlisted delta context, buildx --provenance=mode=max --build-arg
PQM_VALIDATION_MANIFEST_SHA256=APPROVED_SHA. Передати також
PQM_EFFECTIVE_SOURCE_TREE та PQM_VALIDATION_DELTA_TREE з цього
manifest. COPY виконується окремо для regular files; каталоги зберігають execute.
Старі inherited full-image labels явно перевизначені: OCI revision позначає
validation-v4:manifestSHA, pqm.source.tree — effective tree; застарілі source URL
та pqm.package.manifest очищені. Старий package SHA лишається лише в
pqm.product.package.manifest. Product/validation labels мають окремі names.
Зафіксувати новий immutable digest, platform та provenance exact product AS
+validation manifest +effective tree.
Не перезаписувати старий image/tag, не видавати source label AS за цілий composite.
Не використовувати source shadow mounts, sitecustomize або hidden PYTHONPATH.

## Точний контракт розгортальнику CI-only

Тут НЕ публікуються workflow/config/ci_host.py. Майбутній окремо погоджений CI-only
successor повинен розділяти PRODUCT_AS/PRODUCT_TREE1452,
VALIDATION_DELTA_TREE/VALIDATION_MANIFEST_SHA та EFFECTIVE_SOURCE_TREE/FILESET.
Перевіряти labels+ENV+entrypoint v4 проти власноруч погоджених pins, а не довіряти
labels. Product AS/B4 ancestry не переписувати. Старі raw35PASS/22FAIL/18NOT_RUN
та artifact17310843261 залишаються первинними фактами.

Host validation/v330_ci_driver_v4.py незмінний: CLI/schema3, inspect/wait/logs/run
identity/retention4/artifact interfaces збережені. Новий image default entrypoint
приймає ті самі --strict-linux --scope all --output /evidence/gate. Existing host
main --mode gate вимагає retention4 перед запуском контейнера.

У strict-linux/all Gate v4 АВТОМАТИЧНО виконує окремий blocking preflight перед
першим із57 standard jobs. Preflight cases не додаються до57/current142. До PASS
actual Linux UID10001/source-readonly, runtime paths/startup/negative guards,
source0444/private-copy/duplicate/overlay/stat, Messages21/hydrate113,
taxonomy12+HTTP site, actual browser startup і primary-error/cleanup probes
standard jobs НЕ виконуються. FAIL preflight дає FAIL з persisted evidence,
standard jobs залишаються NOT_RUN. Output/PLAN/GATE-RESULT/ARTIFACTS — schema3.

Окремий short preflight до full dispatch можна викликати на тому самому exact
image через entrypoint Python -B -m validation.v330_lnx_preflight_v4 --mode linux
--output OWN_EVIDENCE. Orchestrator зберігає inspect/logs/exit/OOM зовні й bind
evidence rw, closure ro, source/root readonly, network none; Docker socket/secrets/
live DB не mount. Якщо для такого окремого phase потрібні CI-only зміни — лише
після адресного приймання цього пакета та окремого дозволу на публікацію/CI.

## Локальні межі та STOP

Windows model PASS не є actual Linux permission/UID10001/readonly-root PASS.
Actual Linux preflight/retention/full Gate та image build тут NOT_RUN.
Повний Windows regression і всі business contours повторно не запускати.
Production/Sandbox/AS/main/bootstrap/Render/DB/Google/Apps Script/integrations
недоторкані. Commit/push/registry/CI/rerun/image build/deployment заборонені тут.

D:/AI/Codex/Projects/PQM-LOCAL-MATERIALS-POLICY-UA.txt застосовна до всіх версій.
Зберегти prior packages/images/closure/pins/manifests/SEAL та raw FAIL/ERROR/SKIP/
STOP/NO-GO й незалежні докази. Historical cleanup не погоджене; deployment/
practical acceptance і післярелізний аудит не настали. NO-GO. Після локального
завершення STOP до незалежного адресного приймання.
