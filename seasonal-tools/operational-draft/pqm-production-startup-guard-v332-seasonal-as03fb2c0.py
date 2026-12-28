"""Exact guarded service entry; only controlled initial registration uses false."""
import json,os,sys
def serve_without_startup_catchup(server):
    """One initial scheduler registration only; no stored flags or product edits."""
    original=server.apply_scheduler_settings
    calls=[]
    def initial_registration(*,catch_up):
        server.apply_scheduler_settings=original
        calls.append({'RequestedCatchUp':catch_up,'EffectiveCatchUp':False})
        result=original(catch_up=False)
        print(json.dumps({'Result':'PQM_INITIAL_SCHEDULER_REGISTRATION_NO_CATCHUP','Calls':calls}),flush=True)
        return result
    server.apply_scheduler_settings=initial_registration
    try:
        return server.main()
    finally:
        server.apply_scheduler_settings=original

def main():
    if sys.argv[1:]==['--rollback-base']:
        assert os.environ.get('RENDER_GIT_COMMIT')==BASE,'PQM_STOP wrong rollback AS'
        from pqm_prod_ops_v332 import startup_verify
    else:
        assert not sys.argv[1:],'PQM_STOP unknown entry arguments'
        from pqm_prod_ops_v332_seasonal import startup_verify
    startup_verify()
    sys.path.insert(0,'/app')
    import server
    serve_without_startup_catchup(server)

BASE='4cbb297c9a3b453d8563b08dbfc139573648c0a2'
if __name__=='__main__':main()
