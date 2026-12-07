"""WEB-specific NEXT integration gates on synthetic data only."""
import hashlib
import json
import unittest
from unittest.mock import patch
import web_smoke as web
s=web.server

class NextAcceptance(web.WebAcceptance):
    def test_09_public_favicons(self):
        from html.parser import HTMLParser
        import xml.etree.ElementTree as ET
        class IconLinks(HTMLParser):
            def __init__(self):super().__init__();self.items=[]
            def handle_starttag(self, tag, attrs):
                data=dict(attrs)
                if tag=='link' and data.get('rel') in {'icon','apple-touch-icon'}:self.items.append(data)
        status,html,_=self.request('/',None)
        self.assertEqual(200,status)
        links=IconLinks();links.feed(html.decode())
        manifest=json.loads((web.ROOT/'pqm-public-assets.json').read_text(encoding='utf-8'))
        assets=[
            ('icon','assets/pqm-q-favicon-prod-192.png','192x192'),
            ('icon','assets/pqm-q-favicon-prod.svg','any'),
            ('icon','assets/pqm-q-favicon-prod-16.png','16x16'),
            ('icon','assets/pqm-q-favicon-prod-32.png','32x32'),
            ('apple-touch-icon','assets/pqm-q-favicon-prod-180.png',None),
        ]
        expected=[(rel,f'/{path}?sha256={manifest[path]}',sizes) for rel,path,sizes in assets]
        self.assertEqual(expected,[(item['rel'],item['href'],item.get('sizes')) for item in links.items])
        for (_,path,_),(_,href,_) in zip(assets,expected):
            status,raw,headers=self.request(href,None)
            self.assertEqual(200,status)
            self.assertEqual(manifest[path],hashlib.sha256(raw).hexdigest())
            self.assertEqual('public, max-age=31536000, immutable',headers.get('Cache-Control'))
            if path.endswith('.png'):
                self.assertEqual('image/png',headers['Content-Type'])
                self.assertTrue(raw.startswith(b'\x89PNG\r\n\x1a\n'))
                continue
            self.assertEqual('image/svg+xml',headers['Content-Type'])
            root=ET.fromstring(raw)
            ns='{http://www.w3.org/2000/svg}'
            self.assertEqual('0 0 48 48',root.get('viewBox'))

    def test_20_new_module_permissions(self):
        for role in ('admin','officer','viewer'):
            self.assertEqual(200,self.request('/api/edr-monitoring',role)[0])
            self.assertEqual(200,self.request('/api/edr-monitoring/termination-exclusions/preview',role,'POST',{'supplier_codes':['00000000']})[0])
        self.assertEqual(403,self.request('/api/edr-monitoring/termination-exclusions/create','viewer','POST',{'supplier_codes':[]})[0])

    def test_21_safe_mode_overrides_persisted_enable_without_rewriting_it(self):
        with s.db() as con:
            cursor=con.execute('SELECT * FROM scheduler_job_settings')
            original_columns=[column[0] for column in cursor.description]
            original=[tuple(r) for r in cursor]
            for key in s.SCHEDULER_TARGETS:s.scheduler_runtime.save_enabled(con,key,True,'synthetic')
            before=[tuple(r) for r in con.execute('SELECT * FROM scheduler_job_settings')]
        try:
            with patch.object(s,'SAFE_MODE',True),patch.object(s,'register_scheduler_job') as start:
                self.assertTrue(all(not v for v in s.apply_scheduler_settings(catch_up=True).values()))
                start.assert_not_called()
                self.assertFalse(s.runtime_feature_state('google',True)['enabled'])
                self.assertEqual(s.rebuild_operational_tasks()['skipped'],'safe_mode')
                self.assertEqual(s.rebuild_nazk_tasks('synthetic',workflow='maintenance')['skipped'],'safe_mode')
                for path in ('/api/sync','/api/admin/runtime-features/google','/api/edr-monitoring/termination-exclusions/create'):
                    self.assertEqual(503,self.request(path,'admin','POST',{})[0])
                self.assertEqual(200,self.request('/api/edr-monitoring','viewer')[0])
                with self.assertRaises(ValueError):s.set_scheduler_job_enabled('prozorro',True,'synthetic')
            with s.db() as con:self.assertEqual(before,[tuple(r) for r in con.execute('SELECT * FROM scheduler_job_settings')])
        finally:
            with s.db() as con:
                con.execute('DELETE FROM scheduler_job_settings')
                columns=','.join('"'+name.replace('"','""')+'"' for name in original_columns)
                placeholders=','.join('?' for _ in original_columns)
                con.executemany('INSERT INTO scheduler_job_settings ('+columns+') VALUES ('+placeholders+')',original)

    def test_22_safe_nazk_control_read_does_not_materialize_missing_control(self):
        with s.db() as con:
            before=[tuple(row) for row in con.execute('SELECT * FROM submission_nazk_controls ORDER BY id')]
        with patch.object(s,'SAFE_MODE',True),patch.object(s,'get_submission_nazk_control',return_value=None),\
                patch.object(s,'ensure_submission_nazk_control') as create:
            status,payload,_=self.request('/api/applications/pending/nazk-control','admin')
            self.assertEqual(200,status)
            self.assertIsNone(payload['control'])
            create.assert_not_called()
        with s.db() as con:
            self.assertEqual(before,[tuple(row) for row in con.execute('SELECT * FROM submission_nazk_controls ORDER BY id')])

if __name__=='__main__':unittest.main(verbosity=2)
