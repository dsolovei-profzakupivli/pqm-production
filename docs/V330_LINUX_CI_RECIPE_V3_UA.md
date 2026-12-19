# V33.0: versioned Linux CI recipe v3

Це підготовлений рецепт, НЕ виконаний CI/Docker запуск. NO-GO зберігається.
Передумова — адресне незалежне приймання нового exact tree/manifest з HANDOVER.
Docker/WSL на користувацькому ПК не встановлювати. Git publication/CI/build/run
потребують окремого дозволу; цей пакет його не надає.

## Входи та ізоляція

Передати exact source tree, MANIFEST SHA256, SEAL і незмінні closure bundles.
Підготувати повне gitless staging через validation/v330_gate_prepare.py за явно
погодженими EXPECTED_TREE / EXPECTED_MANIFEST. Source read-only, без .git.
PQM_INPUT_IMAGE має вже містити саме це дерево та чинні продуктові залежності
в робочому каталозі; Gate Dockerfile не додає інший вихідний код. Звірити source
provenance, platform/architecture, installed versions і immutable image digest.
Використати validation/Dockerfile.v330-gate-v3 та зафіксувати отриманий
GATE_IMAGE_DIGEST; усі контролі виконувати цим самим образом.

Python3.12, UID/GID10001, explicit Chromium, Node/EDS1.1.2 і чинний frozen pnpm
lock залишаються обов'язковими. Range requirements/apt не є повністю frozen build;
зафіксувати фактичний immutable результат і inventory. Продуктові залежності,
resource criteria, timeouts, loader НАЗК та queues не змінюються.

Runtime network none, read-only rootfs, only synthetic writable data у власному
/tmp. Не передавати live DB, .env, secrets, Render env, інтеграційні токени або
Docker socket у контейнер. Дозволені лише два mounts: read-only closure та
власний persistent evidence directory. Docker CLI виконується ЗОВНІ контейнера.

## CI-E1: постійні докази, не tmpfs

EVIDENCE — новий унікальний каталог на host disk-backed filesystem поза source,
PACKAGE та volatile /tmp/tmpfs. Перевірити findmnt/df, вільне місце й retention.
CI готує власний каталог UID/GID10001 із0750, без world-writable дозволів:

```sh
install -d -m 0750 -o 10001 -g 10001 "$EVIDENCE"
```

Цю операцію виконує належно уповноважений CI host setup; не запускати sudo або
змінювати власника чужих каталогів за неперевіреним шляхом. Driver працює як
UID10001 або root на виділеному CI host і змінює owner лише щойно створеного
власного leaf. При відсутності прав/UID10001 write access — FAIL.

Driver bind-mounts evidence rw в /evidence. Gate --output=/evidence/gate;
журнали, JSON, actual outcomes, child receipts, screenshots і resource reports
пишуться на persistent mount. /tmp лишається tmpfs для disposable runtime,
не для доказів. PLAN.json, проміжний GATE-RESULT.json і ARTIFACTS.json записуються
атомарно з fsync до виконання та після кожного job. Уже записані файли зберігаються
при container FAIL/kill/OOM. Відсутній остаточний report означає FAIL, не PASS.

## Обов'язковий ПЕРШИЙ Docker-контроль

До повного Gate фактично виконати чотири synthetic containers тим самим image:
success0, controlled FAIL7, SIGKILL137 та real cgroup OOM137/OOMKilled=true.
Тестовий UID10001 пише JSON, outcomes, log, representative screenshot, resource
marker, hashes та READY у persistent /evidence. Host перевіряє bytes/UID/наявність
ПІСЛЯ зупинки; docker cp із volatile tmpfs не використовується.
64m/1CPU тут — лише контрольний бюджет маленького artifact/OOM probe, не зміна
погоджених продуктових ресурсних критеріїв. Кожний expected failure відрізняється
від PASS справжнього Gate; fake/simulated OOM не зараховувати.

```sh
cd "$OWNED_STAGE"
python -B -m validation.v330_ci_driver_v3 --mode selfcheck \
  --image "$GATE_IMAGE_DIGEST" --evidence "$EVIDENCE" --closure "$PACKAGE/closure" \
  --memory "$TEST_MEMORY" --cpus "$TEST_CPUS"
```

Без RETENTION-SELF-CHECK.json PASS усіх4 scenarios саме цього image, реальних
inspect/exit/OOM і файлів після stop повний Gate НЕ запускати. Цей Docker-контроль
локально у Windows НЕ виконано й не позначено PASS.

## Повний Gate після успішного retention selfcheck

```sh
python -B -m validation.v330_ci_driver_v3 --mode gate \
  --image "$GATE_IMAGE_DIGEST" --evidence "$EVIDENCE" --closure "$PACKAGE/closure" \
  --memory "$TEST_MEMORY" --cpus "$TEST_CPUS"
```

Host використовує docker create/start/wait, не --rm. Зовні записує host commands,
wait exit, inspect State.ExitCode/OOMKilled/Running та container logs. Після exit
перевіряє PLAN/all required jobs/results/logs/outcomes/receipts та artifact hashes.
Втрата будь-якого обов'язкового доказу, partial progress, failure/OOM або missing
JSON/screenshot не дають PASS. Параметри source contract беруться з погодженого
tree, не з довільного status поля.

У CI finally/always-кроці, включно з помилкою/timeout основного driver, повторити
ЗОВНІ контейнера збір за збереженим власним container ledger:

```sh
python -B -m validation.v330_ci_driver_v3 --mode collect \
  --image "$GATE_IMAGE_DIGEST" --evidence "$EVIDENCE" --closure "$PACKAGE/closure" \
  --memory "$TEST_MEMORY" --cpus "$TEST_CPUS"
```

Зберегти весь EVIDENCE як CI artifact з always upload/узгодженим retention навіть
при FAIL/OOM. Host disk зберігає файли після container stop; для збереження після
утилізації самого CI runner потрібен artifact upload у штатне сховище CI.
Container cleanup дозволений лише ПІСЛЯ збереження/перевірки inspect/logs/proofs;
видаляти тільки імена з цього ledger, не чужі контейнери або загальний Docker cache.

## Обов'язкові повні контури та ресурси

Новий Gate: validation/docker_release_gate_v330_v3.py. Current catalog v3 зберігає
всі119 прийнятих methods і додає acceptance/OAuth guards. Regression2565 instances
із2536 unique IDs/29 repeats; усі16 actual routed receipts. History84/25 jobs,
document10+3negative guards, Reader/successor browser і штатні resources.
Current/history/document/regression мають незалежний зовнішній exact multiset/
outcome контроль. Лише2 ТОЧНІ retired conversion IDs з ТОЧНИМ reason дозволені
SKIP;10 platform checks у Linux мають реально виконатись. XFAIL/довільний SKIP,
missing/extra/wrong/duplicate IDs, неповні outcomes або child receipts — FAIL.

S-1: child launcher задає власні PQM_LOG_DIR/DATA/DB/PROTOCOLS/CACHE/TMP до imports
та після inherited clean(). Source inventory guard повний і не виключає logs.
Readonly Linux/non-root execution лишається обов'язковим підтвердженням.

Погоджені великі ресурси повторити лише в Linux: послідовно Apply, окремо manual
NAZK; authenticated officer HTTP writes паралельно штатному NAZK зі stored-value
readback; RSS/VmHWM/cgroup/DB-WAL-SHM/latency/transaction/notice і великий first
Preview. Когорти31069/100000 та їхні первинні FAIL збережені. Для окремого backend/
browser cgroup сценарію з попереднього плану всі outputs також спрямувати на
власний /evidence bind, обидва inspect/logs збирати зовні, не docker cp із tmpfs.
Не збільшувати timeout і не будувати queues для формального проходження.

Вхідні image digests, TEST/TARGET_CPU/memory, worker limits, browser budgets,
platform/CI branch та дозвіл на CI ще потрібні. Не вигадувати ці значення.

## Політика й передача

D:/AI/Codex/Projects/PQM-LOCAL-MATERIALS-POLICY-UA.txt застосовна до всіх версій.
Історичні packages, pins/assertions/manifests/SEAL, незалежні докази й первинні
FAIL/ERROR/SKIP/NO-GO (зокрема3 Windows failures та їхні retests) захищені.
Deployment/practical acceptance та післярелізний аудит ще не настали; історичного
очищення не погоджено. Цей рецепт не змінює Production/Sandbox/робочі DB/Google/
Apps Script/Render/integrations. NO-GO. Після локального завершення — STOP.
