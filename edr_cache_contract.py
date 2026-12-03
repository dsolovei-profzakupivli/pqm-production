"""V31.4 durable revision reads. Schema verification only: never installs objects."""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
import hashlib,json,os,sqlite3,threading,time
from pathlib import Path
from edr_cache_migration import Migration, VERSION, TABLE, DOMAINS
PLAN_SHA256='c1b18eb9c1b3ee1023758bcbe4939c5571605755bf73367868f7c2e9bd47c3a6'
_raw=Path(__file__).with_name('edr_cache_v314.json').read_bytes().replace(b'\r\n',b'\n')
if hashlib.sha256(_raw).hexdigest()!=PLAN_SHA256:raise RuntimeError('EDR cache contract identity mismatch')
PLAN=json.loads(_raw);MIGRATION=Migration(PLAN)
_guard_lock=threading.Lock();_validated=None
class Unavailable(RuntimeError):
    """Retryable inability to establish a current, coherent registry generation."""
    public_message="Не вдалося перевірити актуальність реєстру ЄДР. Повторіть запит."
class Superseded(Unavailable):pass

def identity(path):
    p=Path(path).resolve();s=p.stat();return (str(p),s.st_dev,s.st_ino)

def config_digest():
    from supplier_classification import VERSION as classification_version
    values=(os.getenv('PQM_SANDBOX',''),os.getenv('PQM_ENV',''),os.getenv('PQM_GOOGLE_REGISTRY_SPREADSHEET_ID',''),classification_version)
    return hashlib.sha256(json.dumps(values,ensure_ascii=False).encode()).hexdigest()

@dataclass(frozen=True)
class State:
    identity:tuple
    schema_version:int
    version:str
    epoch:str
    revisions:tuple
    calendar:tuple
    config:str
    @property
    def key(self):return (self.identity,self.schema_version,self.version,self.epoch,self.revisions,self.calendar,self.config)
    def class_key(self,scope,engine):return (self.identity,self.schema_version,self.version,self.epoch,self.revisions[1],scope,engine)

def read_state(con, db_identity):
    global _validated
    if not con.in_transaction:raise Unavailable('EDR revision read requires a snapshot')
    schema_version=con.execute('PRAGMA schema_version').fetchone()[0]
    signature=(db_identity,schema_version)
    with _guard_lock:validated=_validated==signature
    if not validated:
        MIGRATION.check(con)
        with _guard_lock:_validated=signature
    row=con.execute('SELECT singleton,contract_version,epoch,'+','.join(DOMAINS)+',pending_json FROM '+TABLE).fetchall()
    if len(row)!=1 or row[0][0]!=1 or row[0][1]!=VERSION or not isinstance(row[0][2],str) or not row[0][2]:raise Unavailable('Invalid EDR revision metadata')
    values=tuple(row[0][3:7]);pending=row[0][7]
    if any(type(x) is not int or x<0 for x in values):raise Unavailable('Invalid EDR revision counters')
    if not isinstance(pending,str) or len(pending.encode())>2048:raise Unavailable('Invalid EDR witness size')
    data=json.loads(pending);allowed=PLAN['contract']['constraint_guards']['tables']
    if not isinstance(data,dict) or not set(data)<=set(allowed) or any(not isinstance(v,list) or len(v)!=2 or type(v[0]) is not int or type(v[1]) is not int or v[1] not in (0,1) for v in data.values()):raise Unavailable('Invalid EDR witness')
    calendar=(date.today().isoformat(),con.execute("SELECT date('now')").fetchone()[0])
    return State(db_identity,schema_version,VERSION,row[0][2],values,calendar,config_digest())

@contextmanager
def snapshot(path,setup=None,deadline=None):
    con=None
    try:
        before=identity(path);remaining=(deadline-time.monotonic()) if deadline is not None else 5
        if remaining<=0:raise Unavailable('EDR cache deadline exceeded')
        con=sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True,timeout=min(5,remaining))
        con.row_factory=sqlite3.Row;con.execute('PRAGMA query_only=ON')
        if setup:setup(con)
        if deadline is not None:con.set_progress_handler(lambda: int(time.monotonic()>=deadline),10000)
        con.execute('BEGIN');state=read_state(con,before)
        if identity(path)!=before:raise Superseded('Database replaced during read')
        yield con,state
    except (sqlite3.Error,ValueError,OSError) as e:raise Unavailable('Не вдалося перевірити актуальність реєстру ЄДР. Повторіть запит.') from e
    finally:
        if con is not None:
            con.set_progress_handler(None,0)
            if con.in_transaction:con.rollback()
            con.close()

def current(path,setup=None,deadline=None):
    with snapshot(path,setup,deadline) as (_,state):return state
