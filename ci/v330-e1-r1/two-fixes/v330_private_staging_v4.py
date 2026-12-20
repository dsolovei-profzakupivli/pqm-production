"""Owner-write only on verified private copies; source metadata never changes."""
from pathlib import Path
from contextlib import contextmanager
import hashlib,json,os,shutil,stat,tempfile,zipfile

def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()

class PrivateTree:
    def __init__(self,root,source,prefixes):
        raw=Path(root);self.source=Path(source).resolve();self.parent=Path(tempfile.gettempdir()).resolve()
        assert not raw.is_symlink(),'PRIVATE_ROOT_SYMLINK'
        self.root=raw.resolve()
        assert self.root!=self.source and not self.root.is_relative_to(self.source),'SOURCE_IS_NOT_PRIVATE'
        assert self.root.is_relative_to(self.parent)and self.root!=self.parent and self.root.name.startswith(tuple(prefixes)),'UNOWNED_PRIVATE_ROOT'
        self.guard(self.root,directory=True);self.events=[]
    def guard(self,path,*,directory=False):
        raw=Path(path);assert '..'not in raw.parts,'TRAVERSAL'
        absolute=Path(os.path.abspath(raw));assert absolute==self.root or absolute.is_relative_to(self.root),'OUTSIDE_PRIVATE_TREE'
        cursor=absolute
        while cursor!=self.root.parent:
            assert not cursor.is_symlink(),'PRIVATE_SYMLINK'
            if cursor==self.root:break
            cursor=cursor.parent
        assert absolute.resolve()==absolute,'PRIVATE_ALIAS'
        if absolute.exists():
            info=absolute.stat();assert stat.S_ISDIR(info.st_mode)if directory else stat.S_ISREG(info.st_mode),'NOT_REGULAR_PRIVATE_TARGET'
            if hasattr(os,'getuid'):assert info.st_uid==os.getuid(),'FOREIGN_PRIVATE_OWNER'
            if not directory:assert info.st_nlink==1,'SHARED_PRIVATE_FILE'
        return absolute
    def writable(self,path,*,directory=False):
        path=self.guard(path,directory=directory);info=path.stat();before=stat.S_IMODE(info.st_mode)
        before_hash=None if directory else digest(path)
        if not before&stat.S_IWUSR:path.chmod(before|stat.S_IWUSR)
        after=stat.S_IMODE(path.stat().st_mode)
        if os.name!='nt':assert after==before|stat.S_IWUSR,'UNEXPECTED_MODE_CHANGE'
        else:assert after&stat.S_IWUSR,'WINDOWS_COPY_STILL_READONLY'
        if before_hash is not None:assert digest(path)==before_hash,'COPY_CONTENT_CHANGED'
        if not directory or before!=after:
            self.events.append({'path':str(path),'before':oct(before),'after':oct(after),'uid':getattr(info,'st_uid',None),'bytesSha256':before_hash,
              'permissionsEvidence':'actual POSIX stat'if os.name!='nt'else 'Windows readonly-attribute model; not Linux permission PASS'})
        return path
    def parents(self,path):
        path=self.guard(path);relative=path.relative_to(self.root);cursor=self.root
        self.writable(cursor,directory=True)
        for part in relative.parts[:-1]:
            cursor=cursor/part
            if cursor.exists():self.writable(cursor,directory=True)
            else:cursor.mkdir();self.guard(cursor,directory=True)
    def copy(self,source,target,copy_function=shutil.copy2):
        source=Path(source);assert not source.is_symlink()and source.is_file(),'INVALID_COPY_SOURCE'
        source=source.resolve();dest=self.guard(target)
        assert source!=dest and not(dest.exists()and os.path.samefile(source,dest)),'SOURCE_DEST_IDENTITY'
        old_mode=stat.S_IMODE(source.stat().st_mode);old_hash=digest(source)
        self.parents(dest)
        if dest.exists():self.writable(dest)
        result=copy_function(source,dest)
        assert digest(source)==old_hash and stat.S_IMODE(source.stat().st_mode)==old_mode,'SOURCE_MUTATED'
        assert digest(dest)==old_hash,'COPY_BYTES_MISMATCH'
        self.writable(dest)
        assert bool(dest.stat().st_mode&0o111)==bool(source.stat().st_mode&0o111),'EXECUTABLE_BITS_CHANGED'
        return result

def install_current(source):
    """Patch only the inherited dynamic-staging function in this process."""
    import validation.release_test_package as package
    native=package.stage_dynamic_package_files
    def stage(source_root,staging_root,infrastructure_root,manifest=None):
        assert Path(source_root).resolve()==Path(source).resolve(),'CURRENT_SOURCE_IDENTITY'
        private=PrivateTree(staging_root,source,('pqm-local-suite-',))
        manifest=manifest or package.load_package_manifest(source_root)
        for src,relative in package._dynamic_copy_pairs(Path(source_root),Path(infrastructure_root),manifest):
            private.copy(src,private.root/relative)
        return None
    package.stage_dynamic_package_files=stage
    # The legacy runner supports both explicit package and historical flat import.
    import sys
    flat=sys.modules.get('release_test_package')
    if flat is None:
        # The inherited runner executes without a package and imports this name
        # later. Bind its explicit legacy namespace before that first import.
        sys.modules['release_test_package']=package
    else:
        assert Path(flat.__file__).resolve()==Path(package.__file__).resolve(),'UNEXPECTED_CURRENT_STAGING_MODULE'
        flat.stage_dynamic_package_files=stage
    return native

@contextmanager
def historical_copies(source,hydrated_paths):
    """Only Messages branches; normalize copies before every subsequent overlay."""
    native_tree=shutil.copytree;native_copy=shutil.copy2;roots={}
    prefixes=('pqm-messages-v1-history-','pqm-integrated-messages-v1-')
    def owner(target,*,register=False,directory=False):
        # Select by the original lexical destination. Resolving first could
        # hide an escaping alias and previously enabled an unguarded fallback.
        raw=Path(target);assert '..'not in raw.parts,'TRAVERSAL'
        path=Path(os.path.abspath(raw))
        for root,private in roots.items():
            if path==root or path.is_relative_to(root):
                private.guard(raw,directory=directory);return private
        assert register and path.name.startswith(prefixes)and path.is_dir(),'UNREGISTERED_HISTORICAL_DESTINATION'
        assert path.resolve()==path,'PRIVATE_ALIAS'
        private=PrivateTree(path,source,prefixes)
        private.guard(raw,directory=True);roots[private.root]=private;return private
    def copy(src,dst,*args,**kwargs):
        private=owner(dst)
        return private.copy(src,dst,lambda a,b:native_copy(a,b,*args,**kwargs))
    def tree(src,dst,symlinks=False,ignore=None,copy_function=native_copy,ignore_dangling_symlinks=False,dirs_exist_ok=False):
        private=owner(dst,register=True,directory=True)
        private.guard(dst,directory=True)
        assert not symlinks,'PRIVATE_SYMLINK_COPY_NOT_SUPPORTED'
        result=native_tree(src,dst,symlinks,ignore,copy,ignore_dangling_symlinks,dirs_exist_ok)
        # Required hydrate/overlay directories only; never chmod source or peers.
        for name in {*hydrated_paths,'.github/workflows/release-checks.yml','sandbox_runtime.py','app.js'}:
            private.parents(private.root/name)
        return result
    shutil.copy2=copy;shutil.copytree=tree
    try:yield roots
    finally:shutil.copytree=native_tree;shutil.copy2=native_copy


TAXONOMY_TARGET='test_v330_taxonomy.V330Taxonomy.test_all_subject_types_route_only_to_supported_internal_groups'
CLARITY_OVERLAYS=('server.py','validation/run_local_release.py','validation/release_test_package.py')

class CSVSourceRegistry:
    """Current-scope capabilities from the unchanged pinned native producer."""
    COMMIT='6a5cd4536ef7d2ef9e724ed3cb85140ea270e7c2'
    TREE='9d02a8d21a72d15f727b40d0ca5bf5da86e3541d'
    def __init__(self,source,csv):
        self.source=Path(source).resolve();self.csv=csv;self.native=csv.baseline_root
        assert digest(csv.__file__)==digest(self.source/'validation/csv_ui_history.py'),'CSV_PRODUCER_MODULE_IDENTITY'
        self.rows={};self.pins=None;self.raw_pins=None
    def expected(self):
        if self.pins is None:
            from validation.v32_historical_blobs import HistoricalBlobs
            ref=HistoricalBlobs().references[self.COMMIT]
            assert ref['tree']==self.TREE,'CSV_SOURCE_TREE_PIN'
            archive=self.source/self.csv.ARCHIVE
            assert digest(archive)==self.csv.PIN,'CSV_SOURCE_ARCHIVE_PIN'
            with zipfile.ZipFile(archive)as z:index=json.loads(z.read('INDEX.json'))
            assert index['sha']==self.COMMIT and index['tree']==self.TREE,'CSV_SOURCE_ARCHIVE_TREE'
            self.raw_pins=index['files']
            self.pins=ref['files']
        return self.pins
    def verify(self,root,identity=None):
        raw=Path(root);path=Path(os.path.abspath(raw))
        assert path.resolve()==path and not raw.is_symlink(),'CSV_SOURCE_ALIAS'
        private=PrivateTree(path,self.source,('pqm-csv-ui-history-',))
        info=private.root.stat();actual=(info.st_dev,info.st_ino)
        if identity is not None:assert actual==identity,'CSV_SOURCE_DEVICE_INODE'
        found=set();modes={};directories={'.'}
        for name in self.expected():directories.update(p.as_posix()for p in Path(name).parents)
        for folder,dirs,files in os.walk(path,followlinks=False):
            private.guard(folder,directory=True)
            assert Path(folder).relative_to(path).as_posix()in directories,'CSV_SOURCE_EXTRA_DIRECTORY'
            for name in dirs:private.guard(Path(folder)/name,directory=True)
            for name in files:
                file=private.guard(Path(folder)/name);relative=file.relative_to(path).as_posix()
                assert relative in self.expected(),'CSV_SOURCE_EXTRA_FILE'
                entry=self.expected()[relative];body=file.read_bytes()
                from validation.v32_historical_blobs import git_bytes
                assert git_bytes(body,entry['oid'])is not None,'CSV_SOURCE_BLOB_PIN'
                if relative in self.raw_pins:assert hashlib.sha256(body).hexdigest()==self.raw_pins[relative],'CSV_SOURCE_RAW_ARCHIVE_BYTES'
                else:assert hashlib.sha1(b'blob '+str(len(body)).encode()+b'\0'+body).hexdigest()==entry['oid'],'CSV_SOURCE_EXACT_BLOB_BYTES'
                mode=stat.S_IMODE(file.stat().st_mode)
                if os.name!='nt':assert bool(mode&0o111)==(entry['mode']=='100755'),'CSV_SOURCE_EXEC_MODE'
                found.add(relative);modes[relative]=mode
        assert found==set(self.expected()),'CSV_SOURCE_EXACT_INVENTORY'
        return actual,modes
    def produced(self,origin):
        root=self.native(origin)
        key=Path(origin).resolve();cached=self.csv._ROOTS.get(key)
        assert cached is not None and Path(cached[0])==Path(root),'CSV_NATIVE_CACHE_RETURN'
        identity,modes=self.verify(root)
        self.rows[Path(root)]=(identity,modes,key)
        return root
    def select(self,raw):
        assert '..'not in Path(raw).parts,'CLARITY_SOURCE_TRAVERSAL'
        absolute=Path(os.path.abspath(Path(raw)))
        assert absolute.resolve()==absolute and not Path(raw).is_symlink(),'CLARITY_SOURCE_ALIAS'
        if absolute==self.source:return absolute,None
        assert absolute in self.rows,'CLARITY_COPY_SOURCE'
        identity,modes,origin=self.rows[absolute]
        actual,now=self.verify(absolute,identity)
        assert now==modes,'CSV_SOURCE_MODES_CHANGED'
        return absolute,{'source':str(absolute),'producerSource':str(origin),'commit':self.COMMIT,'tree':self.TREE,'device':actual[0],'inode':actual[1],'files':len(modes)}


@contextmanager
def clarity_copies(module,source):
    """Canonical and native-verified CSV copies; only owned overlay targets gain write."""
    from validation import csv_ui_history as csv
    source=Path(source).resolve()
    assert digest(module.__file__)==digest(source/'validation/sandbox_clarity_history.py'),'CLARITY_MODULE_IDENTITY'
    registry=CSVSourceRegistry(source,csv);native=module.shutil;events=[]
    class Proxy:
        def __getattr__(self,key):return getattr(native,key)
        def copytree(self,src,dst,*args,**kwargs):
            selected,proof=registry.select(src)
            private=PrivateTree(dst,selected,('pqm-clarity-parent-',))
            assert not kwargs.get('symlinks',False),'PRIVATE_SYMLINK_COPY_NOT_SUPPORTED'
            before={n:(digest(selected/n),(selected/n).stat().st_mode)for n in CLARITY_OVERLAYS}
            result=native.copytree(src,dst,*args,**kwargs)
            for name in CLARITY_OVERLAYS:
                target=private.root/name;private.parents(target);private.writable(target)
            assert before=={n:(digest(selected/n),(selected/n).stat().st_mode)for n in CLARITY_OVERLAYS},'SOURCE_MUTATED'
            if proof is not None:registry.select(selected)
            events.append({'sourceClass':'canonical'if proof is None else'verified-csv6a5','selectedSource':str(selected),'origin':proof,'destination':str(private.root),'status':'PASS','changes':private.events})
            output=os.environ.get('PQM_V330_GATE_OUTPUT')
            if output:
                out=Path(output);absolute=Path(os.path.abspath(out))
                assert out.resolve()==absolute and not out.is_symlink()and not absolute.is_relative_to(source),'CLARITY_RECEIPT_OUTSIDE_SOURCE'
                (out/'clarity-source-receipts.json').write_text(json.dumps(events,indent=2),encoding='utf-8')
            return result
    proxy=Proxy()
    try:
        # Re-entering an already materialized native cache is a supported path;
        # cache membership never substitutes for full pinned content verification.
        for key in list(csv._ROOTS):registry.produced(key)
        csv.baseline_root=registry.produced;module.shutil=proxy
        yield events
    finally:
        module.shutil=native;csv.baseline_root=registry.native


@contextmanager
def routed_taxonomy(module,source):
    """Only this route module's exact existing child; no global subprocess patch."""
    source=Path(source).resolve();native=module.subprocess;events=[]
    class Proxy:
        def __getattr__(self,key):return getattr(native,key)
        def run(self,command,*args,**kwargs):
            match=(isinstance(command,(list,tuple))and len(command)==7 and
                   list(command[1:4])==['-X','utf8','-B']and
                   str(command[4])==str(source/'validation/v330_gate_case.py')and command[5]==TAXONOMY_TARGET)
            if not match:return native.run(command,*args,**kwargs)
            assert Path(kwargs['cwd']).resolve()==source,'ROUTED_TAXONOMY_SOURCE_CWD'
            target=[*command[:4],str(source/'validation/v330_gate_suite_v4.py'),'test_v330_taxonomy',command[6],'--taxonomy-routed-case']
            events.append({'original':list(command),'transported':target,'target':TAXONOMY_TARGET,'receipt':str(command[6]),'timeout':kwargs.get('timeout')})
            return native.run(target,*args,**kwargs)
    proxy=Proxy();module.subprocess=proxy
    try:yield events
    finally:module.subprocess=native
