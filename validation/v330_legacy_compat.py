"""Isolated legacy-call compatibility, not a substitute for Sandbox V33 tests."""
import json,os,socket,sys,tempfile,unittest,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
temp=Path(tempfile.mkdtemp(prefix='pqm-v330-compat-'))
os.environ.update(PQM_DATA_DIR=str(temp),PQM_DB_PATH=str(temp/'synthetic.sqlite3'),PQM_LOG_DIR=str(temp/'logs'),
    PQM_SANDBOX='0',PQM_ENV='local',PQM_BACKGROUND_JOBS_DISABLED='1',PYTHONDONTWRITEBYTECODE='1')
sys.dont_write_bytecode=True
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'validation/local_release_20260911'))
connect=socket.socket.connect
def guarded(sock,address):
    if isinstance(address,tuple) and address[0] not in ('127.0.0.1','localhost','::1'):raise RuntimeError('External network denied')
    return connect(sock,address)
socket.socket.connect=guarded
os.environ['NODE_OPTIONS']='--require='+str(ROOT/'validation/v330_fixture_redirect.cjs')
module=sys.argv[1];out=Path(sys.argv[2]).resolve()
try:
    import server
    server.init_db();server.init_reference_tables(server.DB_PATH)
    suite=unittest.defaultTestLoader.loadTestsFromName(module)
    replacements=[]
    if '--current-contracts' in sys.argv:
        def flatten(items):
            for item in items:
                if isinstance(item,unittest.TestSuite):yield from flatten(item)
                else:yield item
        old='test_operational_tasks.OperationalTaskCardTests.test_active_task_renderer_installs_amcu_row_save_handler'
        new='validation.v329_completed_test_operational_tasks.OperationalTaskCardTests.test_active_task_renderer_installs_amcu_row_save_handler'
        cases=[]
        for case in flatten(suite):
            if case.id()==old:
                cases.extend(flatten(unittest.defaultTestLoader.loadTestsFromName(new)))
                replacements.append({'old':old,'current':new,'reason':'Approved versioned stored-PDF contract; raw historical FAIL preserved'})
            else:cases.append(case)
        assert replacements,'Required versioned contract routing did not execute'
        suite=unittest.TestSuite(cases)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    out.write_text(json.dumps({'scope':'Non-Sandbox legacy call compatibility only','module':module,
        'testsRun':result.testsRun,'failures':[(t.id(),d) for t,d in result.failures],
        'errors':[(t.id(),d) for t,d in result.errors],'skipped':[(t.id(),why) for t,why in result.skipped],
        'versionedReplacements':replacements},ensure_ascii=False,indent=2),encoding='utf-8')
    success=result.wasSuccessful()
finally:
    import logging,gc
    logging.shutdown();gc.collect()
    assert temp.name.startswith('pqm-v330-compat-') and temp.parent==Path(tempfile.gettempdir())
    shutil.rmtree(temp)
sys.exit(0 if success else 1)
