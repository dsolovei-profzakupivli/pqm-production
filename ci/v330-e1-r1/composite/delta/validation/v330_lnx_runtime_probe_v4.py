"""Addressed fixture startup/paths and unchanged Sandbox negative guards only."""
from pathlib import Path
import json,os,sys,urllib.request
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'validation')]
from validation.v330_gate_artifacts_v3 import atomic_json
def main():
    output=Path(sys.argv[1]);output.mkdir(parents=True,exist_ok=True)
    import v330_fixture as f
    service=thread=None
    try:
        assert f.server.DATA_DIR==f.TEMP and f.server.DB_PATH==f.TEMP/'pqm_sandbox.sqlite3'
        assert f.server.PROTOCOLS_DIR==f.TEMP/'protocols'and f.server.RUNTIME_CACHE_DIR==f.TEMP/'cache'
        env=dict(os.environ);f.sandbox_runtime.validate_environment(env)
        rejected=[]
        for key,value in [('PQM_PROTOCOLS_DIR',str(f.TEMP.parent/'stale-protocols')),
                          ('PQM_CACHE_DIR',str(f.TEMP.parent/'stale-cache')),('PQM_LOG_DIR',str(f.TEMP.parent/'foreign-logs')),
                          ('PQM_DB_PATH',str(f.TEMP.parent/'foreign.sqlite3')),('PQM_USERS_JSON','forbidden-fixture-value')]:
            try:f.sandbox_runtime.validate_environment({**env,key:value})
            except RuntimeError as error:rejected.append({'key':key,'error':str(error)})
            else:raise AssertionError('Sandbox guard accepted '+key)
        service,thread,url=f.http_service()
        with urllib.request.urlopen(url+'/api/health',timeout=10)as response:assert response.status==200
        report={'status':'PASS','platform':sys.platform,'actualLinux':sys.platform.startswith('linux'),
          'DATA':str(f.server.DATA_DIR),'DB':str(f.server.DB_PATH),'PROTOCOLS':str(f.server.PROTOCOLS_DIR),
          'CACHE':str(f.server.RUNTIME_CACHE_DIR),'LOG':os.environ['PQM_LOG_DIR'],'TMP':os.environ['TMPDIR'],
          'serverStartup':'actual loopback HTTP200','originalGuardNegatives':rejected,'productHandlerModified':False}
        atomic_json(output/'runtime.json',report)
    finally:
        if service is not None:service.shutdown();service.server_close();thread.join(10)
        f.cleanup()
    return 0
if __name__=='__main__':raise SystemExit(main())
