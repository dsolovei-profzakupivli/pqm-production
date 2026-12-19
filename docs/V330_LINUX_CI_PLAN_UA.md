# План штатного Linux CI для versioned Gate V33.0

Це план і готові локальні runners, не виконаний CI. Потрібне окреме погодження
запуску CI. Docker/WSL на користувацькому ПК не встановлювати. Git commit/push/merge,
Render/deployment, інтеграції та робочі дані цим планом не змінюються.

## Входи та середовище

1. Передати sealed пакет нового Gate, його погоджені tree та MANIFEST SHA256.
   Старі canonical packages/independent evidence залишаються за їхніми SHA,
   без повних дублікатів. Перевірити SEAL, новий delta round-trip і всі old input pins.
2. Використати Linux Python3.12, Docker із cgroupv2, чинні залежності Dockerfile,
   Node/Chromium та незмінний pnpm-lock.yaml. Lock SHA256:
   d70dbb146d0a93365334088a06b41210cd202dc6cc096a1ec9e5b93518717e5c;
   @prozorro/prozorro-eds1.1.2. pnpm install — тільки --frozen-lockfile --prod.
   Продуктові requirements.txt/Dockerfile не переписано. Test-only Playwright1.61.0
   задано окремо. Записати Python/pip/pnpm/Node/Chromium versions та digest образів.
3. PQM_INPUT_IMAGE має бути immutable digest образу саме перевіреного вихідного
   дерева, з чинними dependencies. V33 Gate image будується окремим
   validation/Dockerfile.v330-gate, а не перейменованим V32.9 Gate. Після build
   зафіксувати digest Gate image; повторювати саме цей образ, не довільні apt/pip
   версії наступного дня. Поточний продукт має range requirements: лише рецепт
   без зафіксованого результату build не є гарантією byte-identical dependencies.
4. Не передавати live secrets, Render env/secret mounts, робочі БД, .env або Docker
   socket усередину тестового контейнера. Runtime network — none; дозволений лише
   loopback у власному namespace. Тестовий образ працює як non-root10001, щоб
   POSIX permission/secret/symlink/TOCTOU guards реально виконались і не були SKIP
   через root. Всі БД, документи, users, HTTP credentials — synthetic у /tmp.

## Повний gitless staging і технічний Gate

Параметри EXPECTED_TREE/EXPECTED_MANIFEST брати з погодженого handover, а не
самостійно довіряти значенням у завантаженому архіві. Приклад для Linux shell:

```sh
python -B "$PACKAGE/candidate/validation/v330_gate_prepare.py" \
  --package "$PACKAGE" --output "$OWNED_STAGE" \
  --expected-tree "$EXPECTED_TREE" \
  --expected-manifest-sha256 "$EXPECTED_MANIFEST"
```

Prepare перевіряє computed Git tree, всі source blobs/package hashes, boundary та
ownership marker. Він відновлює96 omitted historical inputs із closure без Git
чи Windows path/junction. Nonempty unowned staging відхиляється. Збережений staging
не є дозволом видаляти будь-який інший каталог.

Після окремо погодженої підготовки immutable продуктового образу:

```sh
docker build --build-arg PQM_INPUT_IMAGE="$PQM_INPUT_IMAGE" \
  -f "$OWNED_STAGE/validation/Dockerfile.v330-gate" \
  -t "$GATE_TAG" "$OWNED_STAGE"
docker image inspect "$GATE_TAG" > "$EVIDENCE/gate-image.json"
```

Усі наведені далі resource budgets повинні бути явно погоджені та записані в CI
inputs. Не вгадувати Render/worker limits. TEST_MEMORY — бюджет технічної регресії,
а не твердження про продуктову місткість. Важкі історичні архіви також займають RAM.

```sh
docker run --name v330-technical --network none --read-only \
  --memory "$TEST_MEMORY" --cpus "$TEST_CPUS" --shm-size 1g \
  --tmpfs /tmp:rw,nosuid,nodev,size=8g \
  --mount type=bind,src="$PACKAGE/closure",dst=/gate-inputs/closure,readonly \
  -e PQM_V330_CLOSURE=/gate-inputs/closure \
  "$GATE_IMAGE_DIGEST" --strict-linux --output /tmp/v330-results
```

Після завершення, навіть при ненульовому exit, штатно зібрати /tmp/v330-results,
container inspect (включно з OOMKilled/ExitCode), logs та source/image identities
до видалення лише свого контейнера. Не застосовувати shell `set -e` так, щоб воно
втратило докази після FAIL. Підсумковий CI має повернути FAIL при будь-якому FAIL,
ERROR, втраченому обов'язковому ID/count або незапланованому SKIP. Це не означає
змінювати сирі FAIL на PASS заради зеленого CI. Artifact collection не є GO.

Scopes current/regression/history/document/browser можна запускати окремо;
aggregate повинен вимагати всі обов'язкові результати. Мінімум108 current cases,
2565 prior instances,84 immutable historical cases,10 document-history та3
негативні контролі. Два retired conversion SKIP лишаються історичними, current
stored-PDF/download/404/RBAC/browser виконуються насправді. Windows-only skips
не переносити автоматично на Linux. Непояснений Production integration assertion
залишається FAIL до окремого рішення; не приховувати його зміною mode/очікування.

## Ресурси та фактичні записи УО

--scope resources виконує незмінний планер/Apply і тільки після його завершення
окремий штатний manual NAZK refresh. Когорти: одна зміна серед100/500/1000/10000;
100+100 tasks;10000 без tasks і з10000 tasks на31069 та100000 registry rows.
Старий direct SQLite probe має timeout2s; продуктові busy_timeout та client behavior
не змінюються. Raw FAIL31 069/100000 з попередніх пакетів зберігаються.

Доданий observer паралельно штатному NAZK виконує справжні authenticated officer
PATCH /api/suppliers/<code>/note і після кожного HTTP200 читає фактичне SQLite value.
Немає автоматичного replay mutation. Зберігати запити/відповіді, latency, errors,
stored readback, SQL/counts, max/p95 transaction/lock, RSS backend, DB/WAL/SHM,
notice state, first full response і compact polling. Старий90s HTTP test-client
budget незалежного протоколу збережено; продуктового timeout не збільшено.

v330_gate_memory читає реальні /proc/<pid>/status VmRSS/VmHWM (kB×1024), memory.current,
memory.max і cpu.max. Не використовувати лише ru_maxrss або нульове phase sampling.
Перший combined browser harness також вимірює heap і RSS; summed browser RSS може
повторно рахувати shared pages. Його загальний container limit включає browser,
тому він сам не доводить окремий backend worker hard limit.

Для такого підтвердження є окремі fixture backend/client, які працюють у різних
cgroups із спільним закритим loopback namespace. Параметри TARGET_MEMORY і
TARGET_CPUS — погоджені цільові backend limits, BROWSER_MEMORY — окремий бюджет:

```sh
docker run -d --name v330-preview-backend --network none --read-only \
  --memory "$TARGET_MEMORY" --cpus "$TARGET_CPUS" \
  --tmpfs /tmp:rw,nosuid,nodev,size=2g \
  --entrypoint python "$GATE_IMAGE_DIGEST" -B \
  validation/v330_gate_linux_backend.py --port 8787
BACKEND_LIMIT_BYTES=$(docker inspect -f '{{.HostConfig.Memory}}' v330-preview-backend)
docker run --name v330-preview-browser --read-only \
  --network container:v330-preview-backend --memory "$BROWSER_MEMORY" \
  --shm-size 1g --tmpfs /tmp:rw,nosuid,nodev,size=2g \
  --entrypoint python "$GATE_IMAGE_DIGEST" -B \
  validation/v330_gate_linux_preview_client.py --url http://127.0.0.1:8787 \
  --backend-limit-bytes "$BACKEND_LIMIT_BYTES" --backend-cpus "$TARGET_CPUS" \
  --output /tmp/preview-results
```

Перед browser слід дочекатись JSON readiness fixture backend у logs. Client перевіряє,
що actual memory.max/cpu.max відповідають переданим budgets, виконує реальний Preview
на10000 рядків, фіксує повний payload, видимі20 рядків, час, JS heap і backend RSS.
Діагностичний endpoint існує тільки в ізольованому test Handler, не в продукті.
Зібрати обидва container inspect/logs і client artifacts, навіть після OOM/FAIL;
потім штатно зупинити backend (SIGTERM виконує cleanup). Без targetCgroupVerified=true
цей крок не може бути зарахований прийманням погодженого worker memory budget.

## Приймання та STOP

Ненульовий2-second probe є окремим raw FAIL, не доказом автоматичної втрати прийнятого
HTTP-запису. Будь-яка фактична втрата/невідповідність200/stored value потребує окремого
продуктового дефекту з request/response/transaction state; до нового погодження не
будувати чергу, не перебудовувати NAZK загрузку і не збільшувати timeout.

Після Linux execution потрібні незалежна звірка exact new tree/closure/image digest,
actual IDs/counts, schema/migration references, resource/worker budgets, browser і
всіх залишкових FAIL/SKIP. Це не автоматичний GO. CSV C1, maintenance mode,
косметика V33.1 і перебудова бази постачальників залишаються поза пакетом.

Політика D:/AI/Codex/Projects/PQM-LOCAL-MATERIALS-POLICY-UA.txt застосовна до всіх
версій. Старі NO-GO/FAIL/ERROR/SKIP/manifests/SEAL, canonical stores/alternates,
незалежні результати та owner decisions захищені. Deployment/practical acceptance
і післярелізний аудит ще не настали; історичне очищення не погоджено. Перед майбутнім
backup/deployment окремо читати PQM-DEPLOYMENT-OPERATIONS-REGULATION-UA.txt і перевіряти
незалежні фонові черги. Після локальної передачі цього пакета — STOP.
