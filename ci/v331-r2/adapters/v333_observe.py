"""One-job observation only. Native values, exceptions and guards are preserved."""
from pathlib import Path
import base64,functools,hashlib,json,os,sys,threading,time,traceback

class Observation:
 def __init__(self,out):
  self.out=Path(out);self.out.mkdir(parents=True,exist_ok=True);self.lock=threading.RLock();self.seq=0;self.errors=[];self.restores=[];self.worker=None
  self.ledger=(self.out/'observation.jsonl').open('x',encoding='utf8');self.done=threading.Event()
 def failed(self,operation,error):
  self.errors.append({'operation':operation,'type':type(error).__name__,'error':str(error)})
 def save(self,name,value):
  try:
   assert '/'not in name and '\\'not in name and name.endswith('.json')
   p=self.out/name;q=p.with_suffix('.writing')
   with q.open('w',encoding='utf8')as f:json.dump(value,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
   os.replace(q,p)
  except BaseException as e:self.failed('save:'+name,e)
 def event(self,kind,**values):
  with self.lock:
   try:
    self.seq+=1;d={'seq':self.seq,'kind':kind,'ns':time.monotonic_ns(),'pid':os.getpid(),'thread':threading.get_ident(),**values}
    self.ledger.write(json.dumps(d,ensure_ascii=False)+'\n');self.ledger.flush();os.fsync(self.ledger.fileno())
   except BaseException as e:self.failed('event:'+kind,e)
 def patch(self,obj,name,replacement):
  original=getattr(obj,name);setattr(obj,name,replacement);self.restores.append((obj,name,original));return original
 @staticmethod
 def bytes_info(value):return {'bytes':len(value),'sha256':hashlib.sha256(value).hexdigest()}
 def trace(self,frame,event,arg):
  if event=='exception'and frame.f_code.co_name in('analyze_application_documents','download_document','pdf_text','pdf_ocr_text')and Path(frame.f_code.co_filename).name=='server.py':
   typ,value,tb=arg
   if typ not in(StopIteration,GeneratorExit):self.event('caught-inner-exception',function=frame.f_code.co_name,file=frame.f_code.co_filename,line=frame.f_lineno,type=typ.__name__,traceback=''.join(traceback.format_exception(typ,value,tb)))
  return self.trace
 def function(self,S,name):
  native=getattr(S,name)
  @functools.wraps(native)
  def call(*args,**kwargs):
   active=threading.get_ident()==self.worker
   if active:
    info=self.bytes_info(args[0])if args and isinstance(args[0],bytes)else{}
    self.event('call',function=name,input=info)
    if name=='document_check_technical_failure':
     self.save('ANALYSIS-BEFORE-GUARD.json',args[0])
     self.save('FILES-BEFORE-GUARD.json',{'selected_categories':args[0].get('selected_categories'),'files':[{k:item.get(k)for k in('index','document_id','url','downloaded','size','content_sha256','error','ocr_error','text_available','document_form')}for item in args[0].get('files',[])]})
   try:value=native(*args,**kwargs)
   except BaseException:
    if active:self.event('function-exception',function=name,traceback=traceback.format_exc())
    raise
   if active:
    info=self.bytes_info(value)if isinstance(value,bytes)else{'text':value,'length':len(value)}if isinstance(value,str)else{'value':value}if isinstance(value,bool)else{}
    self.event('return',function=name,output=info)
    if name=='download_document'and isinstance(value,bytes):self.save('PDF-BYTES.json',{**self.bytes_info(value),'base64':base64.b64encode(value).decode('ascii')})
    if name=='analyze_application_documents':self.save('ANALYSIS-RETURNED.json',value)
   return value
  self.patch(S,name,call)
 def install(self,S):
  # Observe the already installed mode-aware exact-URL fixture transport.
  boundary=S.sandbox_runtime if S.SANDBOX_MODE else __import__('urllib.request',fromlist=['urlopen']);name='external_read_open'if S.SANDBOX_MODE else'urlopen';opener=getattr(boundary,name)
  @functools.wraps(opener)
  def open_read(request,*args,**kw):
   active=threading.get_ident()==self.worker
   if active:self.event('opener-called',boundary=name,callable=opener.__module__+'.'+opener.__qualname__,url=getattr(request,'full_url',str(request)))
   try:return opener(request,*args,**kw)
   except BaseException:
    if active:self.event('opener-exception',traceback=traceback.format_exc())
    raise
  self.patch(boundary,name,open_read)
  for fn in('download_document','pdf_text','pdf_ocr_text','analyze_application_documents','document_check_technical_failure','_store_document_check_result'):self.function(S,fn)
  # Only a subprocess reached by this stock worker is observed; no probes.
  run=S.subprocess.run
  @functools.wraps(run)
  def process(*args,**kw):
   active=threading.get_ident()==self.worker
   if active:self.event('stock-subprocess-called',argv=list(map(str,args[0]if args else kw['args'])),options={k:kw[k]for k in('timeout','check','capture_output')if k in kw})
   try:value=run(*args,**kw)
   except BaseException as error:
    if active:self.event('stock-subprocess-exception',traceback=traceback.format_exc(),returncode=getattr(error,'returncode',None),stdout=self.tool_output(getattr(error,'stdout',None)),stderr=self.tool_output(getattr(error,'stderr',None)))
    raise
   if active:self.event('stock-subprocess-return',returncode=value.returncode,stdout=self.tool_output(getattr(value,'stdout',None)),stderr=self.tool_output(getattr(value,'stderr',None)))
   return value
  self.patch(S.subprocess,'run',process)
  worker=S.document_check_worker
  @functools.wraps(worker)
  def work(*args,**kw):
   self.worker=threading.get_ident();previous=sys.gettrace();self.event('worker-start',jobID=args[0],submissionID=args[1]);sys.settrace(self.trace)
   try:return worker(*args,**kw)
   finally:
    sys.settrace(previous);self.event('worker-return',jobID=args[0]);self.worker=None;self.done.set()
  self.patch(S,'document_check_worker',work)
 @staticmethod
 def tool_output(value):return value.decode('utf8',errors='replace')if isinstance(value,bytes)else value if isinstance(value,str)else None
 def close(self):
  for obj,name,native in reversed(self.restores):setattr(obj,name,native)
  self.restores.clear();self.event('observation-finish',diagnosticErrors=self.errors)
  try:self.ledger.close()
  except BaseException as e:self.failed('ledger-close',e)
  self.save('OBSERVATION-HEALTH.json',{'status':'FAIL'if self.errors else'PASS','errors':self.errors,'events':self.seq,'nativeResultsModified':False,'guardModified':False})
