"""Composite pins, exact inventories and unchanged host schema3 interface."""
from pathlib import Path
from unittest.mock import patch
import ast,hashlib,json,os,shutil,sys,tempfile,types,unittest
from validation.v330_gate_source_v4 import verify
ROOT=Path(__file__).resolve().parents[1]

class Binding(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='pqm-v4-binding-');self.addCleanup(self.temp.cleanup);self.base=Path(self.temp.name)
        self.manifest=Path(os.environ['PQM_V330_VALIDATION_MANIFEST']);self.sha=os.environ['PQM_V330_VALIDATION_MANIFEST_SHA256']
    def altered(self,change):
        data=json.loads(self.manifest.read_bytes());change(data);path=self.base/'negative-manifest.json'
        raw=json.dumps(data).encode();path.write_bytes(raw);return path,hashlib.sha256(raw).hexdigest()
    def test_exact_product_delta_and_effective_inventory(self):
        proof=verify(ROOT,self.manifest,self.sha);self.assertEqual(proof['productFiles'],1452)
        self.assertNotEqual(proof['productTree'],proof['effectiveTree']);self.assertGreater(proof['validationFiles'],0)
        data=json.loads(self.manifest.read_bytes());recipe=(ROOT/'validation/Dockerfile.v330-gate-v4').read_text()
        lines=[line for line in recipe.splitlines()if line.startswith('COPY ')]
        actual=[json.loads(line[line.index('['):])for line in lines if '['in line]
        self.assertEqual(actual,[['delta/'+x['path'],'/app/'+x['path']]for x in sorted(data['validation']['files'],key=lambda x:x['path'])])
        self.assertTrue(all('--chmod=0444'in line for line in lines))
        self.assertIn('org.opencontainers.image.revision="validation-v4:${PQM_VALIDATION_MANIFEST_SHA256}"',recipe)
        self.assertIn('pqm.source.tree=${PQM_EFFECTIVE_SOURCE_TREE}',recipe)
        self.assertIn('pqm.package.manifest=""',recipe)
    def test_bad_pin_product_binding_and_validation_bytes_fail(self):
        with self.assertRaisesRegex(AssertionError,'UNAPPROVED_VALIDATION'):verify(ROOT,self.manifest,'0'*64)
        path,digest=self.altered(lambda x:x['product'].update(AS='0'*40))
        with self.assertRaisesRegex(AssertionError,'PRODUCT_IDENTITY'):verify(ROOT,path,digest)
        path,digest=self.altered(lambda x:x['validation']['files'][0].update(sha256='0'*64))
        with self.assertRaisesRegex(AssertionError,'SOURCE_BYTES'):verify(ROOT,path,digest)
    def test_extra_source_log_and_changed_file_rejected_on_owned_clone(self):
        clone=self.base/'source';shutil.copytree(ROOT,clone)
        log=clone/'logs/server.log';log.parent.mkdir();log.write_bytes(b'')
        with self.assertRaisesRegex(AssertionError,'SOURCE_INVENTORY'):verify(clone,self.manifest,self.sha)
        log.unlink();log.parent.rmdir()
        target=clone/'validation/v330_gate_child_v4.py';target.write_bytes(target.read_bytes()+b'\n# controlled mutation\n')
        with self.assertRaisesRegex(AssertionError,'SOURCE_BYTES'):verify(clone,self.manifest,self.sha)
    def collect_jobs(self,name,output):
        path=ROOT/'validation'/name;tree=ast.parse(path.read_bytes())
        main=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='main')
        stop=next(i for i,n in enumerate(main.body)if isinstance(n,ast.Assert)and isinstance(n.msg,ast.Constant)and n.msg.value=='ZERO_JOBS')
        main.body=main.body[:stop+1]+[ast.Return(ast.Name('jobs',ast.Load()))]
        tree=ast.fix_missing_locations(tree)
        scope={'__file__':str(path),'__name__':'_collection_only_fixture'}
        with patch.object(sys,'argv',[str(path),'--scope','all','--output',str(output)]):
            exec(compile(tree,str(path),'exec'),scope);return scope['main']()
    def test_same_57_jobs_ids_and_only_explicit_selectors_change(self):
        old=self.collect_jobs('docker_release_gate_v330_v3.py',self.base/'old')
        new=self.collect_jobs('docker_release_gate_v330_v4.py',self.base/'new')
        self.assertEqual(len(old),57);self.assertEqual(len(new),57)
        self.assertEqual([(x['name'],x['kind'],x['expected'])for x in old],[(x['name'],x['kind'],x['expected'])for x in new])
        current=json.loads((ROOT/'validation/v330_gate_current_ids_v3.json').read_bytes())
        history=json.loads((ROOT/'validation/v330_gate_history_ids.json').read_bytes())
        self.assertEqual(sum(len(x['ids'])for x in current.values()),142);self.assertEqual(sum(len(x['ids'])for x in history.values()),84);self.assertEqual(len(history),25)
        prior=json.loads((ROOT/'validation/v330_gate_prior_ids.json').read_bytes())['ids'];self.assertEqual(len(prior),2565)
        self.assertEqual(len(json.loads((ROOT/'validation/v330_gate_mapping_v3.json').read_bytes())['slots']),16)
    def test_frozen_host_accepts_schema3_receipt_with_composite_metadata(self):
        from validation.v330_ci_driver_v4 import verify as host_verify
        from validation.v330_gate_artifacts_v3 import atomic_json,persist
        folder=self.base/'gate';folder.mkdir();ids=['controlled.actual'];job={'name':'controlled','kind':'unittest','result':str(folder/'case.json'),'relativeResult':'case.json','expected':ids}
        atomic_json(folder/'PLAN.json',{'schema':3,'jobs':[job],'strictLinux':False,'sourceIdentity':{'productAS':'controlled'}})
        atomic_json(folder/'case.json',{'status':'PASS','complete':True,'testsRun':1,'expectedCount':1,'expectedIds':ids,'collectedIds':ids,'outcomes':[{'id':ids[0],'status':'PASS'}]})
        (folder/'controlled.log').write_text('fixture',encoding='utf-8')
        persist(folder,{'status':'PASS','sourceUnchanged':True,'jobs':[{**job,'status':'PASS','exitCode':0}],'sourceIdentity':{'productAS':'controlled'}})
        self.assertEqual(host_verify(folder)['status'],'PASS')
        data=json.loads(self.manifest.read_bytes());entry=next(x for x in data['product']['files']if x['path']=='validation/v330_ci_driver_v4.py')
        self.assertEqual(hashlib.sha256((ROOT/entry['path']).read_bytes()).hexdigest(),entry['sha256'])
