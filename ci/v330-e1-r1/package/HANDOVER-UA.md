# PQM V33.0 — CI-E1-R1, host driver/collector v4

**Загальний релізний NO-GO збережено.** Підготовлено лише адресне усунення
CI-E1-R1. AGG-1, ROUTE-1, S-1 прийняті власником; їхній код незмінний, їхні
контури НЕ перезапускалися й не відкривалися повторно.

## Кандидат

- Exact tree: `9c4be894294f607c2cb585ccdf5d0dca239a2050`.
- Predecessor: `dbd52004d0baf16c074fb83b8783e78b43ce1e7f`.
- Base commit (успадкований): `0236fd248628ddb504f8d030b1c0c1223e06b119`; нового commit немає.
- Logical1452 / sparse physical1356; prior1449 logical/1353 physical inputs незмінні.
- Лише3 new validation/docs files, modified/deleted0. Product/migrations/config/
  historical assertions/pins0 змін. Старий v3 driver теж побайтово незмінний.

Canonical package: D:/AI/Codex/Projects/pqm-v330-ci-e1-r1-local-20261218/.
CHANGES-UA.md/CHANGED-FILES.json — перелік. PQM-V33.0-CI-E1-R1-v4.patch — strict
additions-only delta; git apply --check/round-trip --whitespace=error-all PASS.
MANIFEST.json/SEAL.sha256 фіксують tree/source/proofs та попередні sealed inputs.
verify_package.py — read-only integrity, не виконання прийнятих тестових контурів.

## Що виправлено

Активний host entry point: validation/v330_ci_driver_v4.py для selfcheck/gate/
collect. Gate/Dockerfile/recipe architecture v3 лишаються; коротка актуалізація
команд — candidate/docs/V330_CI_E1_R1_V4_UA.md. verify_probe, validate_selfcheck і
main у v4 мають ТОТОЖНИЙ AST до v3. Змінено run_container/collect_existing та їхні
невеликі helpers для actual logs/inspect/run identity. Старі source не редагувалися.

Primary не може PASS при docker logs nonzero, exception або неможливості запису
обов'язкового log. Помилка/returncode/stdout/stderr зберігаються у retrieval JSON
і host command ledger, а не як успішний container.log. Успішний порожній log
допустимий за exit0 та збережених exact bytes/hash.

Driver прив'язує запуск до immutable ID із create та ID/name/Created/StartedAt/
FinishedAt/image з inspect. Наступні Docker commands адресовані immutable ID;
inspect до/після logs звіряються. Always collector звіряє АКТУАЛЬНІ exit/OOM,
scenario, wait/prior execution fields та run identity, fresh log і всі artifacts.
Старий PASS не перекриває суперечність. Restart/name reuse/інший ID/image, зміна
стану під час збору або missing current proof дають FAIL.

executionStatus — відповідність виконання scenario; collectionStatus — актуальний
збір доказів; retentionStatus — результат selfcheck або NOT_APPLICABLE для Gate.
Fail7/SIGKILL137/OOM137 залишаються позитивними очікуваними selfcheck сценаріями,
коли стан і докази правильні. Gate exit7/OOM не стає PASS. Повторний успішний
collector не переписує primary receipt або попередній retention aggregate.

## Фактичні адресні перевірки

Final target suite:18 actual methods PASS, exact required/collected/outcomes IDs,
жодного SKIP;53 scenario records. JSON/log/raw synthetic Docker replies та current
receipts — evidence/final-targeted; короткий висновок — ADDRESSED-RESULTS.json.

Чотири exact негативні випадки незалежного CI-E1-R1 відтворено й відхилено:
primary docker logs1; always Gate exit7; always Gate137/OOM=true; always logs1.
Reply/receipt відповідність первинним доказам звірено у
evidence/CI-E1-R1-PROTOCOL-REPLAY.json; logs stderr не перетворено на success log.
Це simulated Docker/UID metadata,0 actual Docker executions.

Positive: справжній за форматом bound synthetic Gate0 та всі4 retention scenarios
в primary/always; empty successful logs; consistent recollection. Negative:
stale PASS/current exit/OOM contradiction, missing inspect/artifacts/identity/wait,
інший ID/name/image/restart times, змінений run під час logs, transport exception,
log write denial та stale old log. Усі належно відхилені.

Позитивні fixtures містять повні Docker run identity fields. Історичні мінімальні
positive fixtures без ID/name/timestamps не є новим current proof; чотири
негативні protocol replies/receipts лишаються точними й не були підмінені.

Початкові test-only ERROR/FAIL збережені окремо (targeted-r1/r2): рекурсія у
mock Path.stat та помилково спільний base для різних scenario fixtures. Виправлено
лише нову тестову фікстуру; v4 driver не змінювався для проходження цих повторів.
targeted-r3 та final-targeted містять повні18 PASS. Продуктових змін немає.

## Незмінність і межі

evidence/UNCHANGED-ACCEPTED-CODE.json звіряє всі1449 prior OID/mode та1353 physical
hashes, з окремими hashes AGG-1/ROUTE-1/S-1/Gate. Жодного повторного current/
history/document/browser, Windows2565, migration або large resource виконання.
Прийняті old source/contracts/negative results/manifests/SEAL збережені.

Linux-only NOT_RUN: actual Docker UID10001 persistent /evidence retention для
success0/fail7/SIGKILL137/actual OOM137+OOMKilled. Це обов'язковий ПЕРШИЙ блокуючий
Linux CI етап; local mocks його не замінюють. Далі за окремим дозволом повний
штатний Linux Gate з погодженими image digests/CPU/memory/worker/browser budgets.
Ресурсні критерії/timeouts/NAZK/queues не змінено. Невідомі CI inputs не вигадані.

Production/Sandbox/working DB/Google Sheets/Apps Script/Render/integrations не
змінені; Docker/WSL не встановлювали. Commit/push/CI/merge/deployment не виконані.

## Політика локальних матеріалів

D:/AI/Codex/Projects/PQM-LOCAL-MATERIALS-POLICY-UA.txt застосовна до всіх PQM версій.
Predecessor addressed acceptance прийняте; новий CI-E1-R1 pending окремого
незалежного/actual Linux приймання. Deployment/practical acceptance та
післярелізний аудит ще не настали; historical deletion не погоджене.
Зберігати всі prior packages/closure/pins/manifests/SEAL, первинні FAIL/ERROR/SKIP/
NO-GO, independent protocols/evidence (також3 Windows cases і їхні retests), owner
decisions, canonical Git object stores та rollback materials. Working DB/backup
регулюються окремо. Жодного історичного матеріалу не видалено.

Нових Git copies немає. Source скопійовано незалежно для захисту predecessor;
повторно використано лише два гарантовано незмінні frozen closure ZIP. Унікальні
raw test fixtures/logs залишено як докази; звичайні temporary scopes прибрано.
Перед майбутнім backup/deployment окремо прочитати операційний регламент і
перевірити незалежні фонові черги. Цей пакет не дозволяє публікацію або CI.

**STOP. Загальний NO-GO зберігається.**
