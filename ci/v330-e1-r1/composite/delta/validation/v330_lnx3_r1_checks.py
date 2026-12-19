"""Owned destination probes for LNX-3-R1, separate from accepted inventories."""
from pathlib import Path
from unittest.mock import patch
import argparse,hashlib,json,os,shutil,stat,subprocess,sys,tempfile,unittest
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'validation')]
from validation.v330_private_staging_v4 import historical_copies
PROBES=[]

def state(path):
    path=Path(path);s=path.stat()
    return {'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'mode':s.st_mode,
            'mtime_ns':s.st_mtime_ns,'ctime_ns':s.st_ctime_ns,'ino':s.st_ino,'dev':s.st_dev,'nlink':s.st_nlink}

class HistoricalDestinationR1(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='pqm-lnx3-r1-');self.base=Path(self.temp.name).resolve();self.aliases=[]
        self.addCleanup(self.cleanup)
        self.source=self.base/'source';self.source.mkdir();self.file=self.source/'source.txt';self.file.write_bytes(b'owned source payload');self.file.chmod(0o444)
        self.root=Path(tempfile.mkdtemp(prefix='pqm-messages-v1-history-',dir=self.base))
        self.foreign=self.base/'foreign';self.foreign.mkdir();self.victim=self.foreign/'victim.txt';self.victim.write_bytes(b'owned foreign sentinel')
    def cleanup(self):
        for link in reversed(self.aliases):
            assert link.is_relative_to(self.base),'CLEANUP_OUTSIDE_OWNED_BASE'
            if link.is_symlink():link.unlink()
            elif hasattr(link,'is_junction')and link.is_junction():os.rmdir(link)
            else:assert not os.path.lexists(link),'UNKNOWN_ALIAS_CLEANUP_STATE'
        self.temp.cleanup()
    def alias(self,link,target):
        link=Path(link);target=Path(target).resolve()
        assert link.is_relative_to(self.base)and target.is_relative_to(self.base)
        self.aliases.append(link)
        if os.name=='nt':
            def quote(p):return "'"+str(p).replace("'","''")+"'"
            command='New-Item -ItemType Junction -Path '+quote(link)+' -Target '+quote(target)+' -ErrorAction Stop | Out-Null'
            p=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',command],capture_output=True,text=True)
            assert p.returncode==0,{'aliasSetupExit':p.returncode,'stdout':p.stdout,'stderr':p.stderr}
            assert link.is_junction()
        else:link.symlink_to(target,target_is_directory=True)
        assert link.resolve()==target
        return link
    def rejected(self,label,operation,control=None,guard=None):
        control=control or self.victim;before=state(control);source_before=state(self.file)
        with self.assertRaises(AssertionError)as caught:operation()
        if guard:self.assertIn(guard,str(caught.exception))
        self.assertEqual(state(control),before);self.assertEqual(state(self.file),source_before)
        PROBES.append({'case':label,'status':'PASS','rejection':str(caught.exception),'controlUnchanged':True,'sourceUnchanged':True,
                       'controlBefore':before,'controlAfter':state(control),'actualOS':sys.platform,'actualPOSIXUID10001':os.name!='nt'and os.getuid()==10001})
    def test_01_saved_alias_copy2_rejected_without_outside_change(self):
        with historical_copies(self.source,{}):
            shutil.copytree(self.source,self.root,dirs_exist_ok=True)
            hop=self.alias(self.root/'hop',self.foreign)
            self.rejected('independent LNX-3-ALIAS copy2',lambda:shutil.copy2(self.file,hop/'victim.txt'))
    def test_02_alias_copytree_cannot_create_outside_directory(self):
        with historical_copies(self.source,{}):
            shutil.copytree(self.source,self.root,dirs_exist_ok=True)
            hop=self.alias(self.root/'hop',self.foreign)
            self.rejected('alias copytree',lambda:shutil.copytree(self.source,hop/'child',dirs_exist_ok=True))
            self.assertFalse((self.foreign/'child').exists())
    def test_03_unregistered_destinations_have_no_native_fallback(self):
        with historical_copies(self.source,{}):
            shutil.copytree(self.source,self.root,dirs_exist_ok=True)
            self.rejected('foreign copy2',lambda:shutil.copy2(self.file,self.victim),guard='UNREGISTERED_HISTORICAL_DESTINATION')
            self.rejected('foreign copytree',lambda:shutil.copytree(self.source,self.foreign,dirs_exist_ok=True),guard='UNREGISTERED_HISTORICAL_DESTINATION')
    def test_04_traversal_is_rejected_before_normalization(self):
        with historical_copies(self.source,{}):
            shutil.copytree(self.source,self.root,dirs_exist_ok=True)
            path=self.root/'..'/'foreign'/'victim.txt'
            self.rejected('copy2 traversal',lambda:shutil.copy2(self.file,path),guard='TRAVERSAL')
            self.rejected('copytree traversal',lambda:shutil.copytree(self.source,self.root/'..'/'foreign',dirs_exist_ok=True),guard='TRAVERSAL')
    def test_05_alias_root_and_copy2_registration_are_rejected(self):
        link=self.alias(self.base/'pqm-integrated-messages-v1-alias',self.foreign)
        with historical_copies(self.source,{}):
            self.rejected('aliased root registration',lambda:shutil.copytree(self.source,link,dirs_exist_ok=True),guard='PRIVATE_ALIAS')
            self.rejected('copy2 cannot register a root',lambda:shutil.copy2(self.file,self.root/'new.txt'),guard='UNREGISTERED_HISTORICAL_DESTINATION')
            self.assertFalse((self.root/'new.txt').exists())
    def test_06_reverse_alias_is_not_a_registered_destination(self):
        with historical_copies(self.source,{}):
            shutil.copytree(self.source,self.root,dirs_exist_ok=True)
            target=self.root/'victim.txt';target.write_bytes(b'private control')
            link=self.alias(self.foreign/'hop',self.root)
            self.rejected('outside spelling resolves inside root',lambda:shutil.copy2(self.file,link/'victim.txt'),target,'UNREGISTERED_HISTORICAL_DESTINATION')
    def test_07_hardlink_and_foreign_owner_guards_remain(self):
        with historical_copies(self.source,{}):
            shutil.copytree(self.source,self.root,dirs_exist_ok=True)
            target=self.root/'linked';os.link(self.victim,target)
            self.rejected('actual shared inode',lambda:shutil.copy2(self.file,target),guard='SHARED_PRIVATE_FILE')
            target.unlink();target=self.root/'source.txt';actual_uid=target.stat().st_uid
            with patch.object(os,'getuid',return_value=actual_uid+1,create=True):
                self.rejected('foreign owner model',lambda:shutil.copy2(self.file,target),guard='FOREIGN_PRIVATE_OWNER')
    def test_08_type_and_source_identity_guards_remain(self):
        with historical_copies(self.source,{}):
            shutil.copytree(self.source,self.root,dirs_exist_ok=True)
            self.rejected('directory as file destination',lambda:shutil.copy2(self.file,self.root),guard='NOT_REGULAR_PRIVATE_TARGET')
            same=self.root/'source.txt'
            self.rejected('source equals destination',lambda:shutil.copy2(same,same),same,'SOURCE_DEST_IDENTITY')
    def test_09_allowed_historical_overlays_preserve_source_and_modes(self):
        names=['.github/workflows/release-checks.yml','sandbox_runtime.py','app.js','chat_ui.js','navigation.js']
        for name in names:
            f=self.source/name;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(b'pinned source');f.chmod(0o444)
        before={str(f.relative_to(self.source)):state(f)for f in self.source.rglob('*')if f.is_file()}
        second=Path(tempfile.mkdtemp(prefix='pqm-integrated-messages-v1-',dir=self.base))
        with historical_copies(self.source,{'protocol_pdf.py':{},'validation/nested/hydrated.py':{}}):
            for root in (self.root,second):
                shutil.copytree(self.source,root,dirs_exist_ok=True)
                for name in names:(root/name).write_bytes(b'approved pinned overlay')
                for _ in range(2):shutil.copy2(self.file,root/'source.txt')
                (root/'source.txt').write_bytes(b'approved later overlay')
                (root/'protocol_pdf.py').write_bytes(b'owned hydration')
                (root/'validation/nested/hydrated.py').write_bytes(b'owned hydration')
                self.assertTrue((root/'source.txt').stat().st_mode&stat.S_IWUSR)
                self.assertEqual(bool((root/'source.txt').stat().st_mode&0o111),bool(self.file.stat().st_mode&0o111))
        self.assertEqual({str(f.relative_to(self.source)):state(f)for f in self.source.rglob('*')if f.is_file()},before)
        PROBES.append({'case':'allowed historical roots/copy/duplicate/overlay/hydrate','status':'PASS','sourceContentAndMetadataUnchanged':True})
    def test_10_wrapper_restoration_after_guard_error(self):
        copy,tree=shutil.copy2,shutil.copytree
        with self.assertRaises(AssertionError):
            with historical_copies(self.source,{}):shutil.copy2(self.file,self.victim)
        self.assertIs(shutil.copy2,copy);self.assertIs(shutil.copytree,tree)

def main():
    p=argparse.ArgumentParser();p.add_argument('--output',required=True);p.add_argument('--require-linux',action='store_true');a=p.parse_args()
    if a.require_linux:
        assert sys.platform.startswith('linux')and os.getuid()==10001,'ACTUAL_LINUX_UID10001_REQUIRED'
        assert not os.access(ROOT,os.W_OK),'SOURCE_MUST_BE_READONLY'
    output=Path(a.output).resolve();assert not output.is_relative_to(ROOT),'OUTPUT_INSIDE_SOURCE';output.parent.mkdir(parents=True,exist_ok=True)
    from validation.v330_gate_core import run,flatten
    HistoricalDestinationR1.__module__='validation.v330_lnx3_r1_checks'
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(HistoricalDestinationR1);ids=[x.id()for x in flatten(suite)];assert len(ids)==10
    result=run(suite,ids,output)
    (output.parent/'destination-probes.json').write_text(json.dumps({'actualOS':sys.platform,'actualLinuxConfirmation':bool(a.require_linux),'probes':PROBES},indent=2),encoding='utf-8')
    return 0 if result.wasSuccessful()and not result.skipped else 1
if __name__=='__main__':raise SystemExit(main())
