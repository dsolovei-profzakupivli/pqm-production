# V33.0: завершальне незалежне та Linux/Container-приймання, v2

Цей документ актуалізує docs/V330_LINUX_CI_PLAN_UA.md. Старий план/runner/pins
залишаються історичними незмінними файлами. Нерозв'язане очікування Production
test_13 закрито прямою ухвалою власника та точним current replacement; воно більше
не є продуктовим блокером. Первинний FAIL не переписується.

## Погоджені входи та команди

Використати tree і MANIFEST SHA256 з остаточного HANDOVER-UA.md. Перевірити
SEAL, exact tree/blob hashes, новий delta round-trip, попередній sealed пакет
31fa1770 та незмінність його1417 logical inputs. Не довіряти лише підпису статусу.
Повторно використовуються immutable closure bundles та frozen pnpm-lock; Docker,
requirements, lock, продуктова конфігурація й історичні OID не змінювалися.

На підставі окремого погодження запуску CI, в Linux:

```sh
python -B "$PACKAGE/candidate/validation/v330_gate_prepare.py" \
  --package "$PACKAGE" --output "$OWNED_STAGE" \
  --expected-tree "$EXPECTED_TREE" \
  --expected-manifest-sha256 "$EXPECTED_MANIFEST"
docker build --build-arg PQM_INPUT_IMAGE="$PQM_INPUT_IMAGE" \
  -f "$OWNED_STAGE/validation/Dockerfile.v330-gate-v2" \
  -t "$GATE_TAG" "$OWNED_STAGE"
docker image inspect "$GATE_TAG" > "$EVIDENCE/gate-image.json"
```

PQM_INPUT_IMAGE та отриманий GATE_IMAGE_DIGEST мають бути immutable digests,
Python3.12, чинні dependencies, Node/pnpm frozen-lockfile, explicit Chromium.
Після build зафіксувати всі версії й digest. Non-root10001 потрібен для реальних
POSIX checks; read-only source, network none, власний synthetic /tmp без live
secrets, робочих БД, Render mounts або Docker socket.

```sh
docker run --name v330-technical-v2 --network none --read-only \
  --memory "$TEST_MEMORY" --cpus "$TEST_CPUS" --shm-size 1g \
  --tmpfs /tmp:rw,nosuid,nodev,size=8g \
  --mount type=bind,src="$PACKAGE/closure",dst=/gate-inputs/closure,readonly \
  -e PQM_V330_CLOSURE=/gate-inputs/closure \
  "$GATE_IMAGE_DIGEST" --strict-linux --output /tmp/v330-results
```

Entry point: validation/docker_release_gate_v330_v2.py. Він перевіряє повні pins,
current catalog v2, mapping v2 і фактичні IDs/outcomes. Current —119 methods:
108 попередніх +1 інтеграційний контракт з обома режимами +10 acceptance guards.
Regression —2565 історичних instances із16 точними маршрутизованими слотами;
старий test_13 slot виконує новий current ID у child process з перевіркою receipt.
Повторити84 immutable historical cases/25 jobs,10 document cases і3 негативні
guards, current browsers, усі security/API/schema/notice/taxonomy/PDF контракти.

Full current/historical run на остаточному tree обов'язковий під час незалежного
та Linux приймання; у поточному адресному локальному завданні його не виконували.
2565-slot collection тут підтверджує routing, але не є виконанням2565 тестів.
Scope integration виконує лише11 нових обов'язкових methods, не замінює all.

Нуль tests, втрата/зайвий/дубльований required ID, відсутні outcomes, ненульовий
child exit або SKIP current contract спричиняють FAIL. Два явно retired conversion
SKIP лишаються історичними;10 platform SKIP мають реально виконатися в Linux.
Збирати logs/results/inspect/OOMKilled при будь-якому exit до cleanup контейнерів.

## Ресурсні перевірки й залишкові блокери

Повторити попередній погоджений ресурсний план без зміни budgets/timeouts/product:
спочатку Apply, потім окремо штатний manual NAZK. Паралельні authenticated HTTP
записи УО перевіряти під час NAZK, зі stored-value readback, latency/errors,
DB/WAL/SHM, транзакціями, notice, фактичними RSS/VmHWM/cgroup memory/cpu.
Когорти31069/100000 та великий first Preview10000; первинні FAIL захищені.
Окремий backend/browser cgroup сценарій і точні команди — у попередньому плані;
використати той самий новий GATE_IMAGE_DIGEST. Target memory/cpu/image budgets
мають бути погоджені/зафіксовані в цільовому середовищі; тут їх не вигадувати.

Нове незалежне приймання та Linux/Container all/resources ще не виконані.
Docker/WSL на ПК не встановлювати; CI/commit/push/merge/deployment тут не запускати.
Загальний релізний GO не надавати. CSV C1/maintenance/косметика поза обсягом.

Канонічна політика D:/AI/Codex/Projects/PQM-LOCAL-MATERIALS-POLICY-UA.txt застосовна
до всіх версій PQM. Зберігати старі кандидати, NO-GO, FAIL/ERROR/SKIP, manifests,
SEAL, closure, canonical stores, owner decisions та незалежні докази. Історичне
видалення не погоджено; deployment/practical acceptance і післярелізний аудит ще
не настали. Перед майбутнім backup/deployment окремо прочитати операційний регламент
і перевірити незалежні фонові черги. Після локального завершення — STOP.
