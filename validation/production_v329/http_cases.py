for role in ['admin','officer','viewer']:
 status,me=api('/api/auth/me',role=role);check(status==200,'real Production RBAC '+role)
check(request('/api/auth/me',role=None)[0]==401,'Production unauthenticated access rejected')
from html.parser import HTMLParser
from collections import Counter
class Ids(HTMLParser):
 def __init__(self):super().__init__();self.ids=[]
 def handle_starttag(self,tag,attrs):self.ids.extend(v for k,v in attrs if k=='id')
parsed_ids=Ids();parsed_ids.feed((W/'index.html').read_text(encoding='utf-8'));duplicates=[key for key,n in Counter(parsed_ids.ids).items()if n>1]
check(not duplicates,'Production HTML IDs are unique after port',duplicates=duplicates)
with server.db()as con:
 check(con.execute('PRAGMA integrity_check').fetchone()[0]=='ok'and not con.execute('PRAGMA foreign_key_check').fetchall(),'owned synthetic database integrity and FK')
check(request('/api/admin/declension-overrides',method='POST',body={},role='viewer')[0]==403,'viewer dictionary mutation rejected')
status,preview=api('/api/declension-overrides/preview?'+urllib.parse.urlencode({'original':NAME,'entity_type':'legal_entity'}));check(status==200 and len(preview['forms'])==7,'seven-case real HTTP preview')
payload={'entity_type':'legal_entity','original':NAME,'genitive':'РУЧНА КОНТРОЛЬНА ФОРМА','dative':preview['forms']['dative']['value']}
status,saved=api('/api/admin/declension-overrides',method='POST',body=payload);check(status==201,'manual override create',response=saved)
status,listing=api('/api/declension-overrides');item=next(x for x in listing['items']if x['original']==NAME);check(item['genitive']==payload['genitive'],'manual form persisted')
status,_=api('/api/admin/declension-overrides/'+urllib.parse.quote(item['id']),method='PATCH',body={'expected_revision':'wrong','dative':'НЕПРИЙНЯТНА'});check(status==409,'stale CAS rejected')
check(server.violation_civil_code_required({'reason':'signingRefusal'},{},{'internal_decision':'warning'})is False,'Production signingRefusal warning hotfix retained')
for method in ['GET','POST']:
 for columns in [None,'8','10']:
  base={'type':'ALL','view':'edr_monitoring','mode':'selected','codes':'00000123,00000456,00000789','csv_version':'2'}
  if columns:base['columns']=columns
  status,raw,_=request('/api/supplier-edr-export?'+urllib.parse.urlencode(base))if method=='GET'else request('/api/supplier-edr-export',method='POST',body={'supplier_codes':['00000123','00000456','00000789'],'view':'edr_monitoring','csv_version':'2',**({'columns':columns}if columns else{})})
  check(status==200,'CSV HTTP '+method+' '+str(columns),body=raw[:250]if status!=200 else'')
  parsed=rows(raw);width=10 if columns=='10' else 8;check(len(parsed[0])==width and {r[0]for r in parsed[1:]}=={'00000123','00000456','00000789'},'CSV exact IDs and shape '+method+' '+str(columns),rows=parsed)
  if columns is None:eight=parsed
  elif columns=='8':check(parsed==eight,'eight-column prefix remains exact '+method)
  else:
   check([r[:8]for r in parsed]==eight,'ten-column format appends only '+method)
   named={r[0]:r[8:]for r in parsed[1:]};check(named['00000123']==['ТОВ «СИНТЕТИЧНА, ПОВНА»','']and named['00000456']==['','ТОВ «КОРОТКА»']and named['00000789']==['',''],'EDR-only names without fallback '+method)
status,legacy,_=request('/api/supplier-edr-export?mode=selected&codes=00000123&csv_version=1&view=edr_monitoring');check(status==200 and len(rows(legacy)[0])==5,'Production legacy CSV v1 retained')
check(request('/api/supplier-edr-export?columns=9')[0]==400,'invalid CSV format fails closed')
status,raw,_=request('/api/supplier-edr-export',method='POST',body={'supplier_codes':['00000123','00000456'],'view':'edr_monitoring','columns':'10','filters':{'search':'00000123'}});check(status==200 and [r[0]for r in rows(raw)[1:]]==['00000123'],'CSV selection intersected with actual filters')
for path in ['/api/framework-registry','/api/suppliers-registry','/api/stats']:
 status,result=api(path);check(status==200,'actual business read '+path,response=result if status!=200 else None)
status,raw,_=request('/api/suppliers-registry/export.xlsx?registry_only=1&framework_id=fixture-framework-0');check(status==200 and raw.startswith(b'PK'),'Production registry XLSX invariant and added type')
status,raw,_=request('/api/suppliers-registry/export.xlsx?search=00000123');check(status==200 and raw.startswith(b'PK'),'general filtered XLSX within Production scope')
if TASK:
 status,t=api('/api/operational-tasks/'+TASK);check(status==200,'actual canonical AMCU task with Production history',task=TASK)
 (OUT/'task.json').write_bytes((json.dumps(t,ensure_ascii=False,indent=2)+'\n').encode())
