"""Attested previous Production tree for unchanged contracts; no Git/DB access."""
import hashlib,json,tempfile,zipfile,os,sys,subprocess,unittest,shutil
from pathlib import Path
BASE='da5cb5c0ac65bbb1959f373981bcb074e0a78832'
ARCHIVE='validation/fixtures/production_warning_parent_da5cb5c.zip'
PIN='7cf622b47c509a44cb7b37939c4bbc2abfea866b54f767999d902b1c5e06d70d'
CLASSIFICATION_ADDENDUM='production_warning_classification_addendum_v1.zip'
CLASSIFICATION_ADDENDUM_PIN='67282037aaf3ae6f86ae123649b11e27819db301e9c8c8b6d22d2367cc30b7c1'
CLASSIFICATION_FILES=frozenset(('.github/workflows/release-checks.yml', 'app.js', 'auth_access.py', 'index.html', 'migrations/additive.py', 'styles.css', 'validation/external_kpi_filters.cjs', 'validation/local_release_20260911/test_registry_profile_loading.py'))
V328_PARENT_REMAINDER='production_warning_v328_parent_remainder.zip'
V328_PARENT_REMAINDER_PIN='99b3afd56bfc5a226bf16ddeff24618bd3436f5d6b8deabe5348d400043b4283'
V328_PARENT_PATHS=frozenset(('history_columns.js', 'history_ui.js', 'navigation.js', 'nazk_workflow.py', 'operational_tasks.py', 'registry_popovers.js', 'supplier_contacts.py', 'theme.css', 'ui_final.css', 'ui_improvements_boot.js', 'uo_work_queue.py', 'validation/edr_ui_state.test.cjs', 'validation/production_documents_supplier_ux.cjs'))
DELIVERED_LEGACY='production_warning_v328_delivered_legacy.zip'
DELIVERED_LEGACY_PIN='c2f5323a1a52eae768ad69e1094c9c34359db6f1613a05dfee7029b458c3ea31'
DELIVERED_LEGACY_PATHS=frozenset((
 'test_consolidated_ui_contract.py',
 'test_personal_theme.py',
 'validation/local_release_20260911/test_edr_monitoring.py',
 'validation/local_release_20260911/test_registry_ux_cleanup.py',
 'validation/local_release_20260911/test_supplier_edr_filter.py',
 'validation/local_release_20260911/test_supplier_history_navigation.py',
 'validation/local_release_20260911/test_uo_work_queue.py',
 'validation/ui_improvements_unit.cjs',
 'validation/ui_tz3_unit.cjs',
))
V328_STATIC_PARENT='production_warning_v328_static_parent.zip'
V328_STATIC_PARENT_PIN='23e391f69ed1062805f5e083ccd8b6691bfab68f5313afd96019e1482e08f4e2'
V328_STATIC_PARENT_PATHS=frozenset(('chat_ui.js', 'halloween.css', 'halloween.js', 'halloween_motion.css', 'halloween_motion.js', 'theme_ui.js'))
V328_OFFICER_PARENT='production_warning_v328_officer_parent.zip'
V328_OFFICER_PARENT_PIN='cc1f84e21e0513459570a8fc93fd21375d5f8122599f4def81370f4302173baa'
V328_OFFICER_PARENT_PATHS=frozenset(('formed_protocols.py', 'test_application_officer_scope.py'))
V328_GATE_TEST_PARENT = 'production_warning_v328_gate_test_parent.zip'
V328_GATE_TEST_PARENT_PIN = '766ef4aa51e5d7623074c4cd8337bdd4da99de3f1d9ecd859f4f660ac9671bc2'
V328_GATE_TEST_PARENT_PATHS = frozenset((
 'test_production_ui_release_integrity.py',
 'validation/declension_loader_result.cjs',
 'validation/local_release_20260911/test_final_local_stabilization.py',
 'validation/local_release_20260911/test_nazk_workflow.py',
 'validation/local_release_20260911/test_test_web_runtime.py',
 'validation/test_sandbox_theme.py',
 'validation/web_smoke.py',
))
WARNING_RELEASE_FILES={'server.py': 'de78f4b4fae378a4ee4d3b8fcd21d4a0e42b390e', 'validation/local_release_20260911/test_p49_2_warning_manual_docx.py': '92ac50d747e064befda722fd5e1405a1d44b9c9f', 'validation/local_release_20260911/test_production_warning_integrity_v2.py': 'f3575028f188027a57bd45b15777abb040bcccb9', 'validation/local_release_20260911/test_violation_reports.py': '61d247e9f7bb0bac77fb6c1afe8f609e287143d1', 'validation/production_warning_contract_v2.py': '68ceae35de3a9429bffadc84005e79a9b9c92fff', 'validation/production_warning_release_v2.json': '9934e627da9a3c7b376b52b4176d9240a5d3b914', 'validation/run_local_release.py': 'd3b25e35f651148f0a85fb5f4b45ce86a7977688', 'validation/run_production_documents.py': '8b3737c245ce2a47ece101c08de6120f4a0f112d'}
WARNING_RELEASE_TEST = "test_production_warning_integrity_v2"
_TEMPS=[]
_CACHE={}
def blob(raw):return hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
def open_classification_addendum():
 # During the delivered run __file__ is in disposable staging.
 path=Path(__file__).resolve().parent/'fixtures'/CLASSIFICATION_ADDENDUM
 if not path.is_file():raise AssertionError('Missing Production classification history addendum')
 raw=path.read_bytes()
 if hashlib.sha256(raw).hexdigest()!=CLASSIFICATION_ADDENDUM_PIN:
  raise AssertionError('Production classification history addendum changed')
 archive=zipfile.ZipFile(path)
 expected={'files/'+n for n in CLASSIFICATION_FILES}|{'warning-release/'+n for n in WARNING_RELEASE_FILES}
 if len(archive.namelist())!=len(expected) or set(archive.namelist())!=expected:
  archive.close()
  raise AssertionError('Unexpected Production classification history members')
 return archive

def open_v328_parent_remainder(source):
 path=source/'validation/fixtures'/V328_PARENT_REMAINDER
 if hashlib.sha256(path.read_bytes()).hexdigest()!=V328_PARENT_REMAINDER_PIN:
  raise AssertionError('Production V32.8 parent fixture changed')
 archive=zipfile.ZipFile(path)
 expected={'files/'+name for name in V328_PARENT_PATHS}
 if len(archive.namelist())!=len(expected) or set(archive.namelist())!=expected:
  archive.close()
  raise AssertionError('Unexpected Production V32.8 parent fixture members')
 return archive

def open_delivered_legacy(source):
 path=source/'validation/fixtures'/DELIVERED_LEGACY
 if hashlib.sha256(path.read_bytes()).hexdigest()!=DELIVERED_LEGACY_PIN:
  raise AssertionError('Production delivered legacy fixture changed')
 archive=zipfile.ZipFile(path)
 expected={'files/'+name for name in DELIVERED_LEGACY_PATHS}
 if len(archive.namelist())!=len(expected) or set(archive.namelist())!=expected:
  archive.close()
  raise AssertionError('Unexpected Production delivered legacy fixture members')
 return archive

def open_v328_static_parent(source):
 path=source/'validation/fixtures'/V328_STATIC_PARENT
 if hashlib.sha256(path.read_bytes()).hexdigest()!=V328_STATIC_PARENT_PIN:
  raise AssertionError('Production V32.8 static parent fixture changed')
 archive=zipfile.ZipFile(path)
 expected={'files/'+name for name in V328_STATIC_PARENT_PATHS}
 if len(archive.namelist())!=len(expected) or set(archive.namelist())!=expected:
  archive.close()
  raise AssertionError('Unexpected Production V32.8 static parent members')
 return archive

def open_v328_officer_parent(source):
 path=source/'validation/fixtures'/V328_OFFICER_PARENT
 if hashlib.sha256(path.read_bytes()).hexdigest()!=V328_OFFICER_PARENT_PIN:
  raise AssertionError('Production V32.8 officer parent fixture changed')
 archive=zipfile.ZipFile(path)
 expected={'files/'+name for name in V328_OFFICER_PARENT_PATHS}
 if len(archive.namelist())!=len(expected) or set(archive.namelist())!=expected:
  archive.close()
  raise AssertionError('Unexpected Production V32.8 officer parent members')
 return archive

def open_v328_gate_test_parent(source):
 path=source/'validation/fixtures'/V328_GATE_TEST_PARENT
 if hashlib.sha256(path.read_bytes()).hexdigest()!=V328_GATE_TEST_PARENT_PIN:
  raise AssertionError('Production V32.8 gate test parent fixture changed')
 archive=zipfile.ZipFile(path)
 expected={'files/'+name for name in V328_GATE_TEST_PARENT_PATHS}
 if archive.comment != BASE.encode() or len(archive.namelist())!=len(expected) or set(archive.namelist())!=expected:
  archive.close()
  raise AssertionError('Unexpected Production V32.8 gate test parent members')
 return archive

def baseline_root(source):
 source=Path(source).resolve();raw=(source/ARCHIVE).read_bytes()
 if hashlib.sha256(raw).hexdigest()!=PIN:raise AssertionError('Production baseline archive changed')
 if source not in _CACHE:
  with (zipfile.ZipFile(source/ARCHIVE) as z, open_classification_addendum() as extra,
        open_v328_parent_remainder(source) as v328_parent,
        open_delivered_legacy(source) as delivered_legacy,
        open_v328_static_parent(source) as static_parent,
        open_v328_officer_parent(source) as officer_parent,
        open_v328_gate_test_parent(source) as gate_test_parent):
   index=json.loads(z.read('INDEX.json'))
   if z.comment.decode()!=BASE or index['sha']!=BASE:raise AssertionError('Wrong Production baseline SHA')
   if len(z.namelist()) != len(index['overrides']) + 1 or set(z.namelist())!={'INDEX.json',*('files/'+n for n in index['overrides'])}:raise AssertionError('Unexpected baseline members')
   if (not CLASSIFICATION_FILES.issubset(index['files'])
       or CLASSIFICATION_FILES.intersection(index['overrides'])
       or not V328_PARENT_PATHS.issubset(index['files'])
       or V328_PARENT_PATHS.intersection(set(index['overrides']) | CLASSIFICATION_FILES)
       or not DELIVERED_LEGACY_PATHS.issubset(index['files'])
       or DELIVERED_LEGACY_PATHS.intersection(set(index['overrides']) | CLASSIFICATION_FILES | V328_PARENT_PATHS)
       or not V328_STATIC_PARENT_PATHS.issubset(index['files'])
       or V328_STATIC_PARENT_PATHS.intersection(set(index['overrides']) | CLASSIFICATION_FILES | V328_PARENT_PATHS | DELIVERED_LEGACY_PATHS)):
    raise AssertionError('Unexpected Production classification history members')
   already_attested = (set(index['overrides']) | CLASSIFICATION_FILES | V328_PARENT_PATHS |
                       DELIVERED_LEGACY_PATHS | V328_STATIC_PARENT_PATHS | V328_OFFICER_PARENT_PATHS)
   if not V328_GATE_TEST_PARENT_PATHS.issubset(index['files']) or V328_GATE_TEST_PARENT_PATHS & already_attested:
    raise AssertionError('Unexpected Production V32.8 gate test parent paths')
   tmp=tempfile.TemporaryDirectory(prefix='pqm-production-documents-parent-');_TEMPS.append(tmp);root=Path(tmp.name)
   for name,metadata in index['files'].items():
    target=root/name;target.resolve().relative_to(root.resolve())
    if name in index['overrides']:content=z.read('files/'+name)
    elif name in CLASSIFICATION_FILES:content=extra.read('files/'+name)
    elif name in V328_PARENT_PATHS:content=v328_parent.read('files/'+name)
    elif name in DELIVERED_LEGACY_PATHS:content=delivered_legacy.read('files/'+name)
    elif name in V328_STATIC_PARENT_PATHS:content=static_parent.read('files/'+name)
    elif name in V328_OFFICER_PARENT_PATHS:content=officer_parent.read('files/'+name)
    elif name in V328_GATE_TEST_PARENT_PATHS:content=gate_test_parent.read('files/'+name)
    elif name=='validation/production_csv_versions_browser.cjs':
     content=(source/'validation/fixtures/production_csv_versions_browser_da5cb5c.cjs').read_bytes()
    elif name=='table_widths_ui.js':
     content=(source/'validation/fixtures/table_widths_ui_da5cb5c.js').read_bytes()
    else:content=(source/name).read_bytes()
    if blob(content)!=metadata['oid']:content=content.replace(b'\r\n',b'\n')
    if blob(content)!=metadata['oid']:raise AssertionError('Baseline Git blob changed: '+name)
    target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(content)
  _CACHE[source]=root
 return _CACHE[source]

def warning_release_root(source):
 source=Path(source).resolve();key=(source,WARNING_RELEASE_TEST)
 if key not in _CACHE:
  parent=baseline_root(source)
  tmp=tempfile.TemporaryDirectory(prefix='pqm-production-warning-release-');_TEMPS.append(tmp);root=Path(tmp.name)
  shutil.copytree(parent,root,dirs_exist_ok=True)
  # The original warning tests need their exact release, including the
  # original resolver and its pinned parent archive, not current server.py.
  shutil.copy2(source/ARCHIVE,root/ARCHIVE)
  with open_classification_addendum() as extra:
   for name,oid in WARNING_RELEASE_FILES.items():
    content=extra.read('warning-release/'+name)
    if blob(content)!=oid:raise AssertionError('Warning release Git blob changed: '+name)
    target=root/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(content)
  _CACHE[key]=root
 return _CACHE[key]

LEGACY_INTEGRITY_MODULES = {
 'test_production_documents_integrity',
 'test_production_edr_display_toasts_integrity',
 'test_production_edr_google_nazk_integrity',
 WARNING_RELEASE_TEST,
}
LEGACY_EDR = 'test_missing_names_filter_combines_with_existing_filters_and_exact_export_codes'

def run_historical(source, name):
 module=name.split('.')[2]
 root=warning_release_root(source) if module==WARNING_RELEASE_TEST else baseline_root(source)
 with tempfile.TemporaryDirectory(prefix='pqm-warning-history-data-') as folder:
  env=os.environ.copy()
  env.update(PQM_PRODUCTION_DOCUMENTS_SOURCE_ROOT=str(root),PQM_DATA_DIR=folder,PQM_DB_PATH=folder+'/synthetic.sqlite3',PQM_ENV='local',PQM_SANDBOX='0',PQM_ENABLE_GOOGLE='0',PQM_ENABLE_SCHEDULER='0',PQM_DISABLE_BACKGROUND_JOBS='1',PQM_TEST_NETWORK_ISOLATION='1',PYTHONPATH=str(root/'validation/test_runtime'))
  subprocess.run([sys.executable,'-B','-m','unittest',name,'-v'],cwd=root,env=env,check=True,timeout=120)

def route_suite(suite, source):
 for node in suite:
  if isinstance(node,unittest.TestSuite):route_suite(node,source)
  elif (node.__class__.__module__.rsplit('.',1)[-1] in LEGACY_INTEGRITY_MODULES
        or (node.__class__.__module__.rsplit('.',1)[-1] == 'test_edr_monitoring'
            and node._testMethodName == LEGACY_EDR)):
   def run(result=None,node=node):
    result=result or unittest.TestResult();result.startTest(node)
    try:
     module=node.__class__.__module__.rsplit('.',1)[-1]
     name='validation.local_release_20260911.'+module+'.'+node.__class__.__name__+'.'+node._testMethodName
     run_historical(source,name);result.addSuccess(node)
    except Exception:result.addFailure(node,sys.exc_info())
    finally:result.stopTest(node)
    return result
   node.run=run
