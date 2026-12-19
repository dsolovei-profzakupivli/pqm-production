# Versioned Release Gate V33.0

Це технічне доопрацювання прийнятого дерева 12794f18e73b3adf9d1ac9e01ad9704eb9f954aa.
Усі його продуктові й надані історичні файли залишаються незмінними. Нові файли
містять лише Gate, fixtures, облік виконання та план перевірок. Загальний NO-GO чинний.

## Виконувані контури

Основна команда: `python -B validation/docker_release_gate_v330.py --output <owned-directory>`.
Опції --scope current/regression/history/document/browser/resources дозволяють
перевіряти окремі контури; --strict-linux вимагає Linux, Python3.12, явно встановлений
Chromium і фактичний ненульовий RSS. Будь-який провал обов'язкового контуру дає
ненульовий загальний exit code. Runner збирає всі результати, а не приховує FAIL
після виконання решти команд. Немає continue-on-error, що перетворює це на GO.

| Контур | Обов'язковий склад |
| --- | --- |
| current | Reader28, HTTP7/Writer security, business36, taxonomy12, notice12, schema2, accounting9, layout1, full-namespace ingestion1: разом108; окремо restart |
| regression | Точна попередня матриця2565 випадків після V32.9 routing;15 явних адресних маршрутів V33, решта assertions незмінні |
| history |25 незалежних historical scripts,84 випадки з фіксованими IDs; у тому числі Messages21 на113 точних входах |
| document |10 обов'язкових фактично виконаних document-history випадків та3 негативні контролі |
| browser | Реальні Reader та successor HTTP/UI, notice/PDF, обидві теми та seasonal matrix |
| resources | Послідовні Apply → штатний ручний НАЗК; старий2-second SQLite probe, реальні УО PATCH/stored readback, RSS, перший великий Preview |

Повний список попередніх IDs, включно з29 очікуваними повторними instances,
зафіксовано у validation/v330_gate_prior_ids.json:2565 instances,2536 unique IDs.
Набір не дедуплікується. Current IDs та їхні counts — v330_gate_current_ids.json;
historical — v330_gate_history_ids.json. Усі списки входять до нового tree/SEAL.
Попередній список отримано collect-only із незміненого V32.9 runner над прийнятим
successor, перевірено count2565; collect-only не оголошував тести виконаними.

## G1: точні адресні зміни

Повна old ID → current ID матриця, причина, expectedCount та тип кожного маршруту —
validation/v330_gate_mapping.json. Перед і після маршрутизації перевіряється точний
multiset усіх2565 IDs. Кожний адресний slot реально запускає свій current/historical
випадок у дочірньому процесі та звіряє його фактичні IDs/outcomes/counts. Нуль тестів
або лише exit0 недостатні. Невідомий старий FAIL не отримує автоматичної заміни.

- Старі Google API/UI очікування зіставлено з погодженими sheet/cycle/revision API,
  окремими статусами та новим діалогом; повний справжній browser обов'язковий.
- Retired Sandbox Writer ingress перевіряється реальним403/writer_retired на всіх
  mutation entrypoints. Незмінні внутрішні ticket/claim/security assertions залишені.
- Exhaustive taxonomy використовує погоджений versioned nonexistent контракт.
- Manual-operation fixtures отримують справжній DDL поточного marker із nazk_v33.schema,
  а не підміну notice чи scheduler. Attestation/claim/error/audit assertions збережені.
- Ingestion використовує повний server namespace, актуальну схему та фактичний SQL;
  admission/rejection hook, дата й авторство перевіряються знову. Заглушено тільки
  зовнішній транспорт і сторонній worker, як у первинному harness.
- Git-fixture отримує очищення лише успадкованих command-scoped Git overrides;
  його frozen blob/tree/commit inputs відновлюються у приватному репозиторії без
  виконання git commit. Наявні immutable objects лише звіряються, не перезаписуються.
  Реальні materialization/missing-commit/wrong-tree/bad-test-hash assertions незмінні.
- History VM отримує обидва document.querySelectorAll, addEventListener і коректне
  browser-співвідношення window/global; framework VM — window та EXCEL_EXPORT_ICON.
  Всі попередні JS assertions виконуються без зміни їхніх очікувань.
- Три старі experience/functionality/Writer-AST assertions виконуються на точних
  creator views a322899/525cfd4/f7e14f6, перевірених за їхніми старими manifests.
  Поточний guard окремо вимагає незмінності всіх1379 старих logical inputs, а не
  тотожності нового Reader/класифікації дуже старому runtime.

Повний V32.9 historical overlay routing не перейменовано на V33. Новий runner
зберігає старі70 scoped replacements і додає лише конкретні15 маршрутів V33.
Старі assertions, hashes, pins, fixtures та первинні FAIL/ERROR/SKIP не редагувались.
Два давні retired conversion SKIP записуються як SKIP; їх не названо PASS.
Чинний stored-PDF, реальний browser/download/404/RBAC є окремими обов'язковими checks.
Windows/POSIX skips — блокери відповідного Linux-приймання.

## G2: відсутність false-positive

v330_gate_document_history.py має фіксовані10 обов'язкових methods та IDs. Вісім
оригінальних випадків і дві раніше погоджені scoped V32.9 заміни реально виконуються;
старий runner із0 тестів та його raw доказ залишаються незмінними.

v330_gate_core звіряє required/collected/actual outcomes як multisets. Порожній required
або collected набір, втрачений/зайвий ID, інша кратність чи невиконані cases дають FAIL.
Негативні режими --fault empty/missing/not-executed мають завершитися ненульовим
кодом саме з відповідним guard, а не випадковою import-помилкою. Негативні raw FAIL
зберігаються як очікувані докази контролю; їх не переписують позитивними результатами.

## Immutable historical closure

closure/INDEX.json, v330-complete.zip та v330-history-extra.zip — один спільний набір
унікальних OID. Logical bytes, SHA256, Git OID, creator views і snapshot descriptors
перевіряються перед використанням. Історичні input manifests/pins не змінюються.
Messages hydrate113 відновлює reference.file за його pinned OID/SHA/size, а не з
поточного одноіменного файлу. Приватний історичний runtime перевіряє всі113 входів.

У постійному пакеті немає десятків повних snapshot-архівів. Для кожного historical
запуску потрібний transport ZIP відтворюється лише на час його виконання, потім
видаляється. Його bytes походять із точних Git blobs, а незмінний старий validator
знову перевіряє manifest/scope/самонормалізацію. Linux/gitless bundle не має symlink
на Windows, не використовує canonical Git stores і не потребує мережі під час тестів.

## Результати та межі

Локальні фактичні результати й нез'ясовані блокери фіксує HANDOVER-UA.md пакета;
ці інструкції не оголошують наперед PASS. Full current2565 має залишити незмінним
pre-existing Production integration assertion, відтворений і на V32.9. Його не можна
автоматично назвати obsolete. Якщо він вимагає продуктової зміни — окреме рішення
власника щодо очікуваної семантики; до погодження STOP для цієї зміни.

Детальний Linux/Container план — V330_LINUX_CI_PLAN_UA.md. Docker/WSL на ПК не
встановлюються. CI, Git-публікація та deployment цим пакетом не виконуються.

Політика D:/AI/Codex/Projects/PQM-LOCAL-MATERIALS-POLICY-UA.txt діє для всіх версій.
Незалежне приймання нового Gate, deployment, practical acceptance й післярелізний
аудит ще не завершені. Зберігати обидва попередні кандидати/патчі/manifests/SEAL,
незалежні NO-GO/raw результати, canonical stores/alternates, рішення власника та
цей новий пакет. Історичне очищення не погоджено.
