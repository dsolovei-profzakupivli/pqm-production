"""Synthetic local Chromium regression for V31.2 Preview and Apply UI."""
import gc, json, os, shutil, subprocess, threading
from pathlib import Path
import sys
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"validation"/"v31_1"))
from fixtures import server, reset, supplier, row, snapshot, auth, DATA, ROOT
import sandbox_runtime

con=reset()
def logical_rows(connection):
  names=[row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
  state={}
  for name in names:
    rows=[tuple(row) for row in connection.execute('SELECT * FROM "'+name.replace('"','""')+'"')]
    state[name]=sorted(rows,key=repr)
  return state
supplier(con,"00000001",active=True,status="Зареєстровано",checked="2026-11-16T08:50:30+02:00",name="Поточна назва",manager="Старий керівник")
supplier(con,"00000002",active=True,profile=False)
supplier(con,"00000003",active=True,status="Зареєстровано",checked="2026-11-16T08:50:30+02:00")
supplier(con,"00000004",active=False,status="Припинено",checked="2026-11-16T08:50:30+02:00")
con.commit();before=logical_rows(con)
source=snapshot(
    row("00000001",name="Нова повна назва",short="НОВА КОРОТКА",manager="Нова Особа",checked="2026-11-30T08:51:48+02:00"),
    row("00000002",name="Тестова назва",short="Тестова назва",manager="ФОП Тестова Особа"),
    row("00000003",checked="2026-11-30T08:51:48+02:00"),
    row("00000004",status="Припинено",checked="2026-11-16T08:50:30+02:00"))
app=(ROOT/"app.js").read_text(encoding="utf-8")
component=app[app.index("let supplierEdrTimer=null"):app.index("function edrMonitoringParams()")]
component+=app[app.index("function supplierEdrDatesHtml("):app.index("function nazkRegistrySourceNotice(")]
prefix="""const $=s=>document.querySelector(s),API='/api';
function esc(x){return String(x??'').replace(/[&<>\\\"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','\\\"':'&quot;',\"'\":'&#39;'}[c]))}
function displayDateOnly(x){let t=String(x||'').slice(0,10);return /^\\d{4}-\\d{2}-\\d{2}$/.test(t)?t.split('-').reverse().join('.'):t}
async function request(path,options){const r=await fetch(path,options);const d=await r.json();if(!r.ok)throw new Error(d.error);return d}
function toast(message){throw new Error(message)}
function displayDate(value){return String(value||'')}
"""
base=Path(os.environ["PQM_V311_TEMP"]);component_path=base/"v312-component.js";component_path.write_text(prefix+component+"\nloadSupplierEdrStatus=async()=>({});",encoding="utf-8")
output=Path(os.environ.get("PQM_V312_OUTPUT") or base/"v312-browser");output.mkdir(parents=True,exist_ok=True)
env={**os.environ,"PQM_V312_COMPONENT":str(component_path),"PQM_V312_OUTPUT":str(output),
     "PQM_V312_URL":"","NODE_PATH":os.environ["NODE_PATH"],"PQM_CHROMIUM":os.environ["PQM_CHROMIUM"]}
try:
  with patch.dict(os.environ,{**sandbox_runtime.POLICY,"PQM_SANDBOX_LOCAL_FIXTURE":"1","RENDER_SERVICE_ID":"","RENDER_SERVICE_NAME":""}), \
       patch.object(server,"SANDBOX_MODE",True),patch.object(server,"SAFE_MODE",True), \
       patch.object(server,"IS_WEB_ENV",False),patch.object(server,"AUTH_ENABLED",False), \
       patch.object(server,"LOCAL_ROLE_IMPERSONATION",True),patch.object(server,"sandbox_runtime",sandbox_runtime,create=True), \
       patch.object(sandbox_runtime,"attest_internal_target",return_value=server.DB_PATH), \
       patch.object(server,"supplier_edr_source_snapshot",return_value=source):
    http=server.ThreadingHTTPServer(("127.0.0.1",0),server.Handler)
    threading.Thread(target=http.serve_forever,daemon=True).start();env["PQM_V312_URL"]="http://127.0.0.1:"+str(http.server_address[1])
    try:
      node=os.environ.get("PQM_NODE") or shutil.which("node") or r"C:\\Users\\User\\.cache\\codex-runtimes\\codex-primary-runtime\\dependencies\\node\\bin\\node.exe"
      result=subprocess.run([node,"validation/v31_2/browser.cjs"],env=env,cwd=ROOT)
      if result.returncode:raise SystemExit(result.returncode)
    finally:http.shutdown();http.server_close()
  after=logical_rows(con)
  if before!=after:
    changed=[name for name in before if before[name]!=after.get(name)]
    raise AssertionError(f"Preview/XLSX changed synthetic business rows: {changed}")
  print("V31.2 browser fixture DB: unchanged")
finally:con.close();gc.collect();DATA.cleanup()
