"""Final addressed-only manifest, seal and handover; old evidence referenced."""
from pathlib import Path
import hashlib,json
R=Path(__file__).resolve().parent;P=R.parent/'pqm-v330-acceptance-fixes-local-20261218';I=R.parent/'pqm-v330-acceptance-fixes-independent-20261218'
def load(p):return json.loads(Path(p).read_bytes())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(p,d):Path(p).write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf-8',newline='\n')
index=load(R/'CANDIDATE-TREE.json');checks=load(R/'evidence/ADDRESSED-RESULTS.json')
assert checks['status']=='PASS'and checks['tree']==index['calculatedTree']and len(index['addedFiles'])==3
assert sha(P/'MANIFEST.json')=='48c72f25540df430f1708aa90899e326321c943bb9ddc50f4d549f922e40193a'
assert sha(I/'EVIDENCE-MANIFEST.json')=='72d7ece1c79416b1c229af7bba630c8200ca3c13388c329ddd4561f5371808ae'
changes=['# CI-E1-R1: мінімальний versioned delta\n',f"Predecessor `{index['predecessorTree']}`; added3, modified0, deleted0.\n",'| Шлях | Дія |','| --- | --- |']
changes += ['| `'+e['path']+'` | A |'for e in index['addedFiles']]
(R/'CHANGES-UA.md').write_text('\n'.join(changes)+'\n',encoding='utf-8',newline='\n')
cleanup={'status':'PASS','ownedRuntimeProcessesRunning':0,'workingDatabasesCreated':False,'DockerOrWslInstalled':False,
 'temporaryFixtures':'Targeted default TemporaryDirectory scopes cleaned by unittest; configured proof fixtures are retained as unique evidence',
 'uniqueRequiredEvidenceRetained':True,'historicalMaterialsDeleted':False,'sharedClosureZipEdited':False,'gitClonesCreated':0}
save(R/'evidence/TASK-CLEANUP.json',cleanup)
report=f'''# PQM V33.0 — CI-E1-R1, host driver/collector v4

**Загальний релізний NO-GO збережено.** Підготовлено лише адресне усунення
CI-E1-R1. AGG-1, ROUTE-1, S-1 прийняті власником; їхній код незмінний, їхні
контури НЕ перезапускалися й не відкривалися повторно.

## Кандидат

- Exact tree: `{index['calculatedTree']}`.
- Predecessor: `{index['predecessorTree']}`.
- Base commit (успадкований): `{index['baseCommit']}`; нового commit немає.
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
'''
(R/'HANDOVER-UA.md').write_text(report,encoding='utf-8',newline='\n')
plan=f'''# Адресне незалежне приймання CI-E1-R1

Exact tree `{index['calculatedTree']}`, predecessor dbd52004. Звірити final manifest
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
'''
(R/'INDEPENDENT-PLAN-UA.md').write_text(plan,encoding='utf-8',newline='\n')
inputs=[]
for folder,name,seal in ((P,'MANIFEST.json','SEAL.sha256'),(I,'EVIDENCE-MANIFEST.json','EVIDENCE-SEAL.sha256')):
    inputs.append({'path':str(folder),'manifest':name,'sha256':sha(folder/name),'seal':seal,'sealSha256':sha(folder/seal)})
manifest={'schema':'pqm-v330-ci-e1-r1-v4','calculatedTree':index['calculatedTree'],'predecessorTree':index['predecessorTree'],
 'baseCommit':index['baseCommit'],'commitCreated':False,'releaseDecision':'NO-GO','scope':'CI-E1-R1 driver/collector only',
 'addedFiles':3,'modifiedOldFiles':0,'productChanges':0,'acceptedContoursChanges':0,'acceptedContoursExecuted':False,
 'localChecks':checks,'inputs':inputs,'linuxRetention':'NOT_RUN; initial blocking Linux CI phase',
 'policy':{'path':'D:/AI/Codex/Projects/PQM-LOCAL-MATERIALS-POLICY-UA.txt','applicability':'All PQM versions','historicalDeletionApproved':False,'postReleaseAudit':'Not reached'},
 'protectedMaterials':['All prior candidates/manifests/SEAL/assertions/pins and primary FAIL/ERROR/SKIP/NO-GO','Independent evidence, owner decisions, Windows failures/retests, canonical closure/object stores, rollback materials','Current delta/source/targeted proofs/manifest/SEAL'],
 'packageFiles':[]}
for path in sorted(R.rglob('*')):
    if not path.is_file()or path.is_relative_to(R/'candidate')or path in (R/'MANIFEST.json',R/'SEAL.sha256'):continue
    manifest['packageFiles'].append({'path':path.relative_to(R).as_posix(),'bytes':path.stat().st_size,'sha256':sha(path)})
save(R/'MANIFEST.json',manifest)
(R/'SEAL.sha256').write_text(sha(R/'MANIFEST.json')+'  MANIFEST.json\n',encoding='ascii',newline='\n')
print(json.dumps({'tree':index['calculatedTree'],'manifestSha256':sha(R/'MANIFEST.json'),'files':len(manifest['packageFiles']),'releaseDecision':'NO-GO'}))
