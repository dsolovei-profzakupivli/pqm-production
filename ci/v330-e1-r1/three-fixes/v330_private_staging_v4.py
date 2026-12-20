"""Owner-write only on verified private copies; source metadata never changes."""
from pathlib import Path
from contextlib import contextmanager
import hashlib,os,shutil,stat,tempfile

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

@contextmanager
def clarity_copies(module,source):
    """Module-local copytree completion for the exact private Clarity baseline."""
    source=Path(source).resolve()
    assert digest(module.__file__)==digest(source/'validation/sandbox_clarity_history.py'),'CLARITY_MODULE_IDENTITY'
    native=module.shutil;events=[]
    class Proxy:
        def __getattr__(self,key):return getattr(native,key)
        def copytree(self,src,dst,*args,**kwargs):
            assert Path(src).resolve()==source,'CLARITY_COPY_SOURCE'
            private=PrivateTree(dst,source,('pqm-clarity-parent-',))
            assert not kwargs.get('symlinks',False),'PRIVATE_SYMLINK_COPY_NOT_SUPPORTED'
            before={n:(digest(source/n),(source/n).stat().st_mode)for n in CLARITY_OVERLAYS}
            result=native.copytree(src,dst,*args,**kwargs)
            for name in CLARITY_OVERLAYS:
                target=private.root/name
                private.parents(target);private.writable(target)
            assert before=={n:(digest(source/n),(source/n).stat().st_mode)for n in CLARITY_OVERLAYS},'SOURCE_MUTATED'
            events.extend(private.events)
            return result
    proxy=Proxy();module.shutil=proxy
    try:yield events
    finally:module.shutil=native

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
