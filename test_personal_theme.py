"""Real account endpoint/authorization against disposable synthetic SQLite only."""
from contextlib import closing
import base64
import gc
import http.client
from http.server import HTTPServer
import json
from pathlib import Path
import re
import sqlite3
import socket
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

import auth_access
import server


class PersonalThemeAccountTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.secret=server.hash_password('theme-fixture-only-password')

    def setUp(self):
        self.folder=tempfile.TemporaryDirectory(prefix='pqm-theme-http-')
        self.addCleanup(self.folder.cleanup)
        self.path=Path(self.folder.name)/'isolated.sqlite3'
        with closing(sqlite3.connect(self.path)) as con:
            con.execute('CREATE TABLE authorized_officers(id INTEGER PRIMARY KEY,active INTEGER,full_name TEXT)')
            auth_access.migrate(con)
            for user,role in [('alice','officer'),('bob','viewer')]:
                con.execute('INSERT INTO auth_users(username,password_hash,role,active,created_at,updated_at,created_by) VALUES(?,?,?,1,?,?,?)',(user,self.secret,role,'before','before','fixture'))
                con.execute('INSERT INTO user_preferences(username,display_name,start_view,color_scheme,density,presence_status,updated_at) VALUES(?,?,?,?,?,?,?)',(user,user.title(),'workQueue','system','compact','away','before'))
            con.commit()
        for key,value in [('DB_PATH',self.path),('AUTH_ENABLED',True),('IS_WEB_ENV',False),('SANDBOX_MODE',False),('SAFE_MODE',False)]:
            p=patch.object(server,key,value);p.start();self.addCleanup(p.stop)
        p=patch.object(server,'configured_auth_accounts',return_value={});p.start();self.addCleanup(p.stop)
        p=patch.object(server,'AUTH_SESSIONS',{});p.start();self.addCleanup(p.stop)
        self.http=HTTPServer(('127.0.0.1',0),server.Handler)
        self.thread=threading.Thread(target=self.http.serve_forever,daemon=True);self.thread.start();self.addCleanup(self.stop_http)

    def stop_http(self):
        self.http.shutdown();self.http.server_close();self.thread.join(timeout=5);gc.collect()

    def call(self,method='GET',payload=None,user='alice',cookie=None,path='/api/account'):
        headers={}
        if cookie:headers['Cookie']=cookie
        elif user:headers['Authorization']='Basic '+base64.b64encode((user+':theme-fixture-only-password').encode()).decode()
        body=None if payload is None else json.dumps(payload)
        if body is not None:headers['Content-Type']='application/json'
        encoded=(body or '').encode()
        headers.update({'Host':'127.0.0.1','Content-Length':str(len(encoded)),'Connection':'close'})
        wire=(f'{method} {path} HTTP/1.0\r\n'+''.join(f'{key}: {value}\r\n' for key,value in headers.items())+'\r\n').encode()+encoded
        with closing(socket.create_connection(('127.0.0.1',self.http.server_port),timeout=10)) as client:
            client.sendall(wire)
            r=http.client.HTTPResponse(client);r.begin();raw=r.read()
            return r.status,json.loads(raw) if raw else None,dict(r.getheaders())

    def row(self,user):
        with closing(sqlite3.connect(self.path)) as con:
            con.row_factory=sqlite3.Row;return dict(con.execute('SELECT * FROM user_preferences WHERE username=?',(user,)).fetchone())

    def test_default_and_legacy_system_are_light(self):
        self.assertEqual(self.call()[1]['color_scheme'],'light')
        with closing(sqlite3.connect(self.path)) as con:con.execute("DELETE FROM user_preferences WHERE username='alice'");con.commit()
        self.assertEqual(self.call()[1]['color_scheme'],'light')

    def test_theme_only_preserves_every_other_preference(self):
        before=self.row('alice');bob=self.row('bob')
        self.assertEqual(self.call('PATCH',{'color_scheme':'dark'})[0],200)
        after=self.row('alice')
        for key in ['username','display_name','start_view','density','presence_status']:self.assertEqual(after[key],before[key])
        self.assertEqual(self.row('bob'),bob)
        self.assertEqual(self.call()[1]['color_scheme'],'dark')
        self.assertEqual(self.call(user='bob')[1]['color_scheme'],'light')

    def test_payload_username_cannot_target_another_account(self):
        before=self.row('bob')
        self.assertEqual(self.call('PATCH',{'username':'bob','color_scheme':'dark'})[0],200)
        self.assertEqual(self.row('bob'),before)
        self.assertEqual(self.row('alice')['color_scheme'],'dark')

    def test_viewer_can_only_save_own_appearance(self):
        self.assertEqual(self.call('PATCH',{'color_scheme':'dark'},user='bob')[0],200)
        self.assertEqual(self.row('alice')['color_scheme'],'system')
        self.assertEqual(self.call(user='bob')[1]['color_scheme'],'dark')

    def test_invalid_values_are_controlled_and_do_not_write(self):
        before=self.row('alice')
        for value in [None,'system','DARK','',0,[],{}]:
            with self.subTest(value=value):self.assertEqual(self.call('PATCH',{'color_scheme':value})[0],400)
        self.assertEqual(self.row('alice'),before)

    def test_unauthenticated_request_cannot_read_or_write_theme(self):
        before=self.row('alice')
        self.assertEqual(self.call(user=None)[0],401)
        self.assertEqual(self.call('PATCH',{'color_scheme':'dark'},user=None)[0],401)
        self.assertEqual(self.row('alice'),before)

    def test_legacy_full_profile_save_preserves_existing_dark(self):
        self.call('PATCH',{'color_scheme':'dark'})
        payload={'display_name':'Alice Updated','start_view':'applications','density':'comfortable','presence_status':'working'}
        self.assertEqual(self.call('PATCH',payload)[0],200)
        self.assertEqual(self.call()[1]['color_scheme'],'dark')
        self.assertEqual(self.row('alice')['display_name'],'Alice Updated')

    def test_full_save_accepts_theme_and_keeps_password_guard(self):
        payload={'display_name':'Alice','start_view':'workQueue','density':'compact','presence_status':'away','color_scheme':'dark','new_password':'replacement-fixture-password','current_password':'incorrect'}
        before=self.row('alice')
        self.assertEqual(self.call('PATCH',payload)[0],403)
        self.assertEqual(self.row('alice'),before)
        payload.update(new_password='',current_password='')
        self.assertEqual(self.call('PATCH',payload)[0],200)
        self.assertEqual(self.call()[1]['color_scheme'],'dark')

    def test_choice_survives_logout_and_new_login(self):
        self.call('PATCH',{'color_scheme':'dark'})
        for _ in range(2):
            status,_,headers=self.call('POST',{'username':'alice','password':'theme-fixture-only-password'},user=None,path='/api/login')
            self.assertEqual(status,200)
            cookie=headers['Set-Cookie'].split(';')[0]
            self.assertEqual(self.call(user=None,cookie=cookie)[1]['color_scheme'],'dark')
            self.assertEqual(self.call('POST',{},user=None,cookie=cookie,path='/api/logout')[0],204)

    def test_get_is_read_only(self):
        before=self.row('alice')
        self.assertEqual(self.call()[0],200)
        self.assertEqual(self.row('alice'),before)


class PersonalThemeSourceTests(unittest.TestCase):
    def test_dark_css_has_no_geometry_or_icon_overrides(self):
        css=Path('theme.css').read_text(encoding='utf-8')
        rules = re.findall(r'([^{}]+)\{([^{}]*)\}', re.sub(r'/\*.*?\*/', '', css, flags=re.S))
        dark_rules = [(selector, body) for selector, body in rules if re.search(r'\[data-theme\s*=\s*["\x27]?dark\b', selector)]
        self.assertTrue(dark_rules)
        forbidden = {
            'width','height','padding','margin','display','position','opacity',
            'font-size','fill','stroke','filter',
        }
        for selector, body in dark_rules:
            declarations = dict(re.findall(r'(?:^|;)\s*([\w-]+)\s*:\s*([^;]*)', body))
            for name in declarations:
                with self.subTest(selector=selector.strip(), property=name):
                    self.assertFalse(any(
                        name == prop or name.startswith(prop + '-') or name.endswith('-' + prop)
                        for prop in forbidden
                    ))
            self.assertNotRegex(body, r'\burl\s*\(')
        self.assertNotIn('data-pqm-environment', css)
        seasonal_selectors = [selector.strip() for selector, _ in rules if 'halloween' in selector.lower()]
        self.assertEqual(seasonal_selectors, ['.pqm-appearance-preferences .halloween-preference'])
        self.assertIn('@media screen',css)
        self.assertIn('html[data-theme="dark"]',css)

    def test_ui_uses_no_shared_storage_or_new_api(self):
        source=Path('theme_ui.js').read_text(encoding='utf-8')
        for forbidden in ['localStorage','sessionStorage','fetch(','XMLHttpRequest','/api/','setInterval(']:self.assertNotIn(forbidden,source)
        self.assertIn('value="light">Світла',source)
        self.assertIn('value="dark">Темна',source)

    def test_html_has_only_approved_production_halloween_dependencies(self):
        html=Path('index.html').read_text(encoding='utf-8').lower()
        self.assertIn('data-pqm-halloween-target="production"',html)
        resources=re.findall(r'(?:href|src)="([^"]*halloween[^"]*)"',html)
        self.assertCountEqual(resources,[
            'halloween.css',
            'halloween_motion.css',
        ])
        self.assertRegex(html, r'<script src="pqm_decorations\.js" defer data-pqm-optional>')
        loader = Path('pqm_decorations.js').read_text(encoding='utf-8')
        self.assertIn('if(!await window.PqmBoot?.afterAuthorization())return;', loader)
        self.assertIn('if(await window.PqmBoot.afterForeground())void load("/halloween_motion.js?sha256=', loader)
        self.assertEqual(re.findall(r'"(/[^"?]+\.js)\?sha256=[0-9a-f]{64}"', loader),
                         ['/halloween_season.js', '/halloween.js', '/pqm_winter.js', '/halloween_motion.js'])
        self.assertIn('script.src=url', loader)
        self.assertIn("script.dataset.pqmOptional=''", loader)
        for forbidden in ['sandbox_runtime','sandbox_theme','sandbox_contrast','data-pqm-environment="sandbox"','pqm_disable_background_jobs']:
            self.assertNotIn(forbidden,html)
        self.assertIn('theme.css',html)
        self.assertIn('theme_ui.js',html)

    def test_seasonal_loader_authorization_and_independent_winter(self):
        program = r'''
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync('pqm_decorations.js','utf8');
const tick=()=>new Promise(resolve=>setImmediate(resolve));
async function scenario(authorized,foreground){
  const loaded=[];let releaseAuth,releaseForeground,foregroundCalls=0;
  const auth=new Promise(resolve=>releaseAuth=resolve),front=new Promise(resolve=>releaseForeground=resolve);
  const context={window:{PqmBoot:{afterAuthorization:()=>auth,afterForeground:()=>{foregroundCalls++;return front}}},
    document:{createElement:()=>({dataset:{}}),head:{append(script){
      loaded.push(script.src.split('?')[0]);
      // A stalled winter download must not prevent reaching the motion barrier.
      if(!script.src.startsWith('/pqm_winter.js'))queueMicrotask(()=>script.onload());
    }}}};
  const done=vm.runInNewContext(source,context);
  await tick();assert.deepEqual(loaded,[]);assert.equal(foregroundCalls,0);
  releaseAuth(authorized);await tick();
  if(!authorized){assert.deepEqual(loaded,[]);assert.equal(foregroundCalls,0);await done;return;}
  assert.deepEqual(loaded,['/halloween_season.js','/halloween.js','/pqm_winter.js']);
  assert.equal(foregroundCalls,1); // Winter started while foreground is unresolved.
  releaseForeground(foreground);await done;
  assert.deepEqual(loaded,foreground?['/halloween_season.js','/halloween.js','/pqm_winter.js','/halloween_motion.js']:
    ['/halloween_season.js','/halloween.js','/pqm_winter.js']);
}
(async()=>{await scenario(false,true);await scenario(true,false);await scenario(true,true);})()
  .catch(error=>{console.error(error);process.exitCode=1});
'''
        result=subprocess.run(['node','-e',program],capture_output=True,text=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_halloween_is_client_only_and_separate_from_personal_theme(self):
        halloween='\n'.join(Path(name).read_text(encoding='utf-8').lower() for name in (
            'halloween_season.js','halloween.js','halloween_motion.js','halloween.css','halloween_motion.css'))
        for forbidden in ['/api/','fetch(','xmlhttprequest','pqm_disable_background_jobs','runtime_feature_settings','db_path','sqlite','database','postgres','scheduler','google_integration']:
            self.assertNotIn(forbidden,halloween)
        self.assertIn("if(document.documentelement.dataset.pqmhalloweentarget!=='production')return;",halloween)
        theme_ui=Path('theme_ui.js').read_text(encoding='utf-8').lower()
        self.assertNotIn('halloween',theme_ui)
        self.assertNotRegex(Path('halloween.js').read_text(encoding='utf-8'),r'dataset\.theme\s*=')
        self.assertIn("document.documentelement.dataset.halloween=enabled?'on':'off'",halloween)

    def test_halloween_local_toggle_and_kyiv_season_contract(self):
        season=Path('halloween_season.js').read_text(encoding='utf-8')
        halloween=Path('halloween.js').read_text(encoding='utf-8')
        self.assertIn("timeZone='Europe/Kyiv'",season)
        self.assertIn('p.month===10',season)
        self.assertIn("const key='pqm.halloween.cat.enabled.v1'",halloween)
        self.assertIn("localStorage.getItem(key)!=='0'",halloween)
        self.assertIn("localStorage.setItem(key,preferred?'1':'0')",halloween)
        self.assertIn('enabled=current.available&&preferred',halloween)
        self.assertIn("document.documentElement.dataset.pqmCat=preferred?'on':'off'",halloween)
        self.assertIn("document.documentElement.dataset.halloween=enabled?'on':'off'",halloween)
        self.assertIn("current.available?'Halloween · святкове оформлення':'Котик PQM'",halloween)
        self.assertIn("current.available?'Керує Halloween-оформленням і котиком':'Керує видимістю котика PQM'",halloween)
        self.assertIn('if(input){input.checked=preferred;',halloween)
        self.assertIn("input.addEventListener('change',()=>{",halloween)
        self.assertRegex(halloween, r"if\(!preferred\)catImage\.removeAttribute\('src'\);else\{"
                                    r"const source=enabled\?'/assets/halloween-witch-cat\.webp\?sha256=[0-9a-f]{64}'"
                                    r":'/assets/pqm-seasonal/pqm-cat-no-hat\.webp\?sha256=[0-9a-f]{64}'")
        self.assertIn("if(catImage.getAttribute('src')!==source)catImage.src=source", halloween)
        self.assertIn("window.addEventListener('focus',synchronize)",halloween)
        self.assertNotIn('input.disabled=',halloween)

    def test_halloween_respects_reduced_motion(self):
        motion=Path('halloween_motion.js').read_text(encoding='utf-8')
        for stylesheet in ['halloween.css','halloween_motion.css']:
            css=Path(stylesheet).read_text(encoding='utf-8').lower()
            self.assertIn('@media(prefers-reduced-motion:reduce)',css)
        self.assertIn("matchmedia('(prefers-reduced-motion: reduce)')",motion.lower())
