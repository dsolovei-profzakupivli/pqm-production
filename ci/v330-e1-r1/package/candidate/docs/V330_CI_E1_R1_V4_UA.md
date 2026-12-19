# V33.0: CI-E1-R1, host driver/always collector v4

Лише адресна корекція зовнішнього driver/collector. Чинні AGG-1, ROUTE-1, S-1,
Gate v3, current142 та інші прийняті контракти залишаються незмінними. Старий
v330_ci_driver_v3.py — історичний файл, його assertions/pins не редагуються.

## Активний host entry point

У всіх трьох командах recipe docs/V330_LINUX_CI_RECIPE_V3_UA.md використовувати
`python -B -m validation.v330_ci_driver_v4` з попередніми параметрами:

```sh
python -B -m validation.v330_ci_driver_v4 --mode selfcheck \
  --image "$GATE_IMAGE_DIGEST" --evidence "$EVIDENCE" --closure "$PACKAGE/closure" \
  --memory "$TEST_MEMORY" --cpus "$TEST_CPUS"
python -B -m validation.v330_ci_driver_v4 --mode gate \
  --image "$GATE_IMAGE_DIGEST" --evidence "$EVIDENCE" --closure "$PACKAGE/closure" \
  --memory "$TEST_MEMORY" --cpus "$TEST_CPUS"
```

Always/finally collection та artifact upload потрібні також після FAIL/timeout:

```sh
python -B -m validation.v330_ci_driver_v4 --mode collect \
  --image "$GATE_IMAGE_DIGEST" --evidence "$EVIDENCE" --closure "$PACKAGE/closure" \
  --memory "$TEST_MEMORY" --cpus "$TEST_CPUS"
```

Dockerfile.v330-gate-v3, entry point самого Gate, closure/locks/requirements,
mounts, UID10001, budgets і resource criteria не змінюються. Образ має відповідати
новому exact source tree; host-код v4 має бути саме з цього пакета.

## Виправлене приймання доказів

Primary зберігає immutable container ID із docker create. Наступні Docker запити
адресовані цьому ID, а не потенційно повторно використаному імені. Inspect фіксує
ID/name/Created/StartedAt/FinishedAt та image; inspect до/після отримання журналів
мають відповідати одному запуску. Wait/actual ExitCode/OOMKilled звіряються зі
scenario; неповні або суперечливі дані не дають PASS.

Docker logs returncode!=0, transport exception або помилка запису log — FAIL
збору доказів. stdout/stderr/returncode або exception збережені в окремому
*-retrieval.json та host command ledger. Текст Docker-помилки не записується як
успішний container.log. Успішний порожній log допустимий, якщо docker logs exit0
і файл із точними bytes/hash фактично збережений.

Always collector перевіряє АКТУАЛЬНИЙ inspect/exit/OOM, run identity, fresh logs
та всі потрібні artifacts. Старий PASS не має пріоритету. Інший ID/name/image,
restart того самого ID, зміна стану під час збору, missing inspect/receipt/log/
artifact — FAIL. Старий EXTERNAL-RESULT не переписується collector-ом; новий
ALWAYS-COLLECTION окремий. Історичні receipts без прив'язки до конкретного run
не перетворюються автоматично на current proof.

executionStatus означає підтвердження відповідності виконання scenario;
collectionStatus — поточний збір доказів; retentionStatus — окремий selfcheck
результат або NOT_APPLICABLE для справжнього Gate. Контрольовані fail7, SIGKILL137
та OOM137/OOMKilled=true є позитивними selfcheck сценаріями за повних доказів.
Звичайний Gate exit7 або OOM не стає PASS. Повторний успішний collector не змінює
історичний primary receipt і не переписує самостійно RETENTION-SELF-CHECK header.

## Межі підтвердження

Локальні v4 tests моделюють Docker replies/UID metadata й використовують лише
власні synthetic files; actual Docker/UID10001/OOM retention NOT_RUN. Реальні
чотири Docker сценарії залишаються обов'язковим ПЕРШИМ блокуючим Linux CI етапом.
Повний Windows/current/history/document/browser/migration/resources не повторювати
для цієї корекції. Linux full Gate потрібний далі за окремим погодженням.

Production/Sandbox/DB/Google/Apps Script/Render/integrations недоторкані.
Docker/WSL не встановлювати; commit/push/CI/merge/deployment не виконувати.
Канонічна політика D:/AI/Codex/Projects/PQM-LOCAL-MATERIALS-POLICY-UA.txt діє для всіх
PQM версій; prior packages/manifests/SEAL/FAIL/ERROR/SKIP/NO-GO та незалежні докази
захищені. Historical deletion не погоджено, post-deployment audit ще не настав.
Загальний NO-GO. Після локального завершення — STOP.
