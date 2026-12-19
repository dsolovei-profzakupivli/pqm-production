# Адресне незалежне приймання CI-E1-R1

Exact tree `9c4be894294f607c2cb585ccdf5d0dca239a2050`, predecessor dbd52004. Звірити final manifest
за погодженим SHA/SEAL, new delta3 файлів і всі1449 старі inputs незмінними.
AGG-1/ROUTE-1/S-1 не перевідкривати й не повторювати їхні прийняті контури.

Лише нова driver/collector suite:

python -X utf8 -B "$PACKAGE/run_targeted.py" --output "$OWN_OUTPUT"

Output має бути новим власним каталогом ПОЗА canonical package/source.18 exact
required IDs у TARGETED-IDS.json; перевірити actual outcomes, complete і відсутність
SKIP. Docker/UID mocked, source не змінюється. Не зараховувати як Docker proof.

Чотири protocol negative cases мають FAIL/rejection з правильними причинами й
реальними diagnostic streams. Первинні replies/receipts для порівняння:
D:/AI/Codex/Projects/pqm-v330-acceptance-fixes-independent-20261218/.
Додатково позитивні Gate0 і success/fail7/kill137/oom137 для primary та collector,
порожні exit0 logs, свіжий inspect проти старого PASS, ідентичність/час конкретного
run, missing evidence, log exception/write error. Повторний collector не переписує
старий primary/selfcheck receipt. Відсутність mandatory proof — не PASS.

verify_package.py перевіряє bytes/closure/input seals, а не виконує accepted Gate.
Незмінність verify_probe/validate_selfcheck/main v3↔v4 підтверджена AST тестом.
Source Gate v3/142 catalog/architecture/code — незмінні. Current/history/document/
browser/Windows2565/migration/resources не запускати для цього адресного етапу.

Actual Docker/UID10001/OOM retention залишається обов'язковим початковим блокуючим
Linux CI етапом. Використати новий host module v4 за docs/V330_CI_E1_R1_V4_UA.md,
решта v3 recipe/budgets/isolation збережена. Без окремого дозволу CI/commit/push/
merge/deployment і Docker/WSL installation не виконувати. NO-GO. Після нього STOP.

Політика D:/AI/Codex/Projects/PQM-LOCAL-MATERIALS-POLICY-UA.txt застосовна до всіх
версій; historical cleanup не погоджений, post-deployment audit ще не настав.
Зберігати всі canonical packages/manifests/SEAL/FAIL/ERROR/SKIP/NO-GO й незалежні
докази, owner decisions та rollback materials; повних дублікатів доказів не робити.
