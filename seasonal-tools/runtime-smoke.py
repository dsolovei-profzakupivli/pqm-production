"""Prepared targeted Linux smoke. Not a release Gate; never accepts Live data."""
from pathlib import Path
from datetime import datetime,timezone
import ast,hashlib,json,os,subprocess,sys,time,urllib.request,urllib.parse

ROOT=Path('/app');TOOLS=Path('/opt/pqm-seasonal-smoke');OUT=Path('/evidence')
def load(p):return json.loads(Path(p).read_bytes())
def one_shot(server):
    # Execute the exact prepared operational adapter definition, not a copy.
    p=next((TOOLS/'operational-draft').glob('*startup-guard*.py'))
    tree=ast.parse(p.read_bytes())
    node=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='serve_without_startup_catchup')
    ns={'json':json};exec(compile(ast.Module(body=[node],type_ignores=[]),str(p),'exec'),ns)
    ns['serve_without_startup_catchup'](server)

def serve(mode):
    assert sys.platform=='linux'and os.getuid()==10001
    assert not os.getenv('RENDER_SERVICE_ID'),'No real Render service identities in synthetic smoke'
    sys.path.insert(0,str(ROOT))
    data=(Path('/tmp')/'pqm-seasonal-sandbox' if mode=='sandbox' else Path('/var/data')/mode)
    data.mkdir(mode=0o700)
    settings=dict(PQM_ENV='web',PQM_SANDBOX='1'if mode=='sandbox'else'0',PQM_SANDBOX_LOCAL_FIXTURE='1',PQM_SAFE_MODE='0',PQM_AUTH_ENABLED='1',PQM_LOCAL_ROLE_IMPERSONATION='0',PQM_RELEASE_SCHEMA_ONLY='1',PQM_DATA_DIR=str(data),PQM_DB_PATH=str(data/'synthetic.sqlite3'),PQM_LOG_DIR=str(data/'logs'),PQM_ENABLE_BROWSER='0',PQM_ENABLE_GOOGLE='0',PQM_ENABLE_SCHEDULER='0',PQM_ENABLE_PROZORRO_SCHEDULER='0',PQM_ENABLE_VIOLATION_SCHEDULER='0',PQM_ENABLE_NAZK_SCHEDULER='0',HOST='127.0.0.1',PORT='18080')
    if mode=='sandbox':
        import sandbox_runtime
        settings.update(sandbox_runtime.POLICY)
        settings['PQM_DB_PATH']=str(data/'pqm_sandbox.sqlite3')
    os.environ.update(settings)
    if mode=='sandbox':sandbox_runtime.validate_environment()
    import server
    assert server.SANDBOX_MODE==(mode=='sandbox')
    server.init_db();server.init_reference_tables(server.DB_PATH)
    with server.db()as con:
        con.execute('INSERT INTO auth_users(username,password_hash,role,active,created_at,updated_at,created_by)VALUES(?,?,?,1,?,?,?)',('seasonal.fixture',server.hash_password('SyntheticSeasonalOnly!'),'admin','2026-12-28','2026-12-28','owned-seasonal-smoke'))
        for job in ('prozorro','violation_reports','nazk_registry'):
            server.scheduler_runtime.save_enabled(con,job,mode=='production','owned-seasonal-smoke')
    one_shot(server)

def smoke(mode):
    assert sys.platform=='linux'and os.getuid()==10001
    expected=load(TOOLS/'SUCCESSOR-PRODUCT1454.json')
    assert os.getenv('EXPECTED_PRODUCT_AS')==expected['Commit']
    for e in expected['Entries']:
        f=ROOT/e['path'];raw=f.read_bytes()
        assert len(raw)==e['bytes']and hashlib.sha256(raw).hexdigest()==e['sha256'],e['path']
        assert ('100755'if f.stat().st_mode&0o111 else'100644')==e['mode']
    logpath=OUT/('server-'+mode+'.log')
    log=logpath.open('xb')
    child=subprocess.Popen([sys.executable,'-u','-B',__file__,'--serve',mode],stdout=log,stderr=subprocess.STDOUT)
    records=[];errors=[];base='http://127.0.0.1:18080'
    try:
        until=time.monotonic()+60
        while True:
            assert child.poll()is None,'Synthetic server exited; see retained log'
            try:
                with urllib.request.urlopen(base+'/api/health',timeout=1)as r:
                    if r.status==200:break
            except OSError:
                if time.monotonic()>until:raise
                time.sleep(.2)
        from playwright.sync_api import sync_playwright
        assets=load(ROOT/'pqm-public-assets.json')
        wanted={'pqm_winter.js','pqm_cat.js','pqm_cat.css','halloween.js'}
        with sync_playwright()as pw:
            browser=pw.chromium.launch(headless=True,args=['--no-sandbox','--disable-background-networking'])
            try:
                context=browser.new_context(viewport={'width':1536,'height':790},timezone_id='Europe/Kyiv',locale='uk-UA')
                def only_loopback(route):
                    host=urllib.parse.urlsplit(route.request.url).hostname
                    assert host in ('127.0.0.1','localhost','::1'),'Unexpected nonloopback browser request'
                    route.continue_()
                context.route('**/*',only_loopback)
                page=context.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
                def response(r):
                    u=urllib.parse.urlsplit(r.url);name=u.path.lstrip('/')
                    if name in wanted:
                        b=r.body();records.append({'path':name,'status':r.status,'sha256':hashlib.sha256(b).hexdigest(),'query':u.query,'cache':r.headers.get('cache-control')})
                page.on('response',response)
                page.clock.set_fixed_time(datetime.fromisoformat('2026-12-28T10:00:00+00:00'))
                page.goto(base,wait_until='domcontentloaded')
                assert page.locator('#loginGate').is_visible()
                assert page.locator('#winter-landscape').count()==0
                page.locator('#loginUsername').fill('seasonal.fixture')
                page.locator('#loginPassword').fill('SyntheticSeasonalOnly!')
                page.locator('#loginForm button').click()
                page.wait_for_function("document.documentElement.dataset.pqmBoot==='ready'&&document.documentElement.dataset.pqmWinter==='on'&&document.querySelector('img.halloween-cat')?.naturalWidth>0",timeout=45000)
                assert page.locator('#winter-landscape').count()==1
                assert page.locator('#pqmWinterEnabled').count()==1
                assert page.locator('#halloweenDecorationEnabled').count()==1
                assert page.evaluate('document.documentElement.dataset.pqmEnvironment')==mode
                page.screenshot(path=str(OUT/('scene-'+mode+'.png')))
                for n in ('pqm_winter.js','pqm_cat.js','pqm_cat.css'):
                    found=[r for r in records if r['path']==n]
                    assert found and all(r['status']==200 and r['sha256']==assets[n]and r['query']=='sha256='+assets[n]and r['cache']for r in found),n
                assert not errors,errors
            finally:browser.close()
        time.sleep(12) # Beyond the stock10s initial scheduler delay.
        assert child.poll()is None
        log.flush();text=logpath.read_text('utf-8')
        assert 'PQM_INITIAL_SCHEDULER_REGISTRATION_NO_CATCHUP'in text
        assert '"EffectiveCatchUp": false'in text
        assert 'Traceback'not in text
        if mode=='production':
            with urllib.request.urlopen(base+'/api/health',timeout=3)as r:h=json.load(r)
            assert h['sync']['scheduler_enabled']and h['sync']['scheduler_running']and not h['sync']['running']
        result={'UTC':datetime.now(timezone.utc).isoformat(),'Result':'PASS_TARGETED_NATIVE_SEASONAL_SMOKE','Commit':expected['Commit'],'Tree':expected['Tree'],'ProductFiles':len(expected['Entries']),'Mode':mode,'UID':os.getuid(),'Linux':sys.platform,'SourceImage':os.getenv('SOURCE_IMAGE_ID'),'PreAuthSceneAbsent':True,'AuthorizationToOneScene':True,'Resources':records,'PageErrors':errors,'OneShotAdapterActual':True,'RealCredentials':False,'WorkingData':False,'FullGateRun':False,'ProductionPlatformMountGuards':'NOT_RUN_ON_SYNTHETIC_DATA'}
        with(OUT/('runtime-'+mode+'.json')).open('x',encoding='utf-8')as f:json.dump(result,f,ensure_ascii=False,indent=2)
    finally:
        if child.poll()is None:
            child.terminate()
            try:child.wait(timeout=10)
            except subprocess.TimeoutExpired:child.kill();child.wait(timeout=5)
        log.close()

if __name__=='__main__':
    assert len(sys.argv)==3 and sys.argv[2]in('production','sandbox')
    if sys.argv[1]=='--serve':serve(sys.argv[2])
    else:
        assert sys.argv[1]=='--smoke';smoke(sys.argv[2])
