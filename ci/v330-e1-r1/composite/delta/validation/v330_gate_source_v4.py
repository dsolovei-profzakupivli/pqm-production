"""Exact product AS, validation delta and effective inventory; no new exceptions."""
from pathlib import Path
import base64,hashlib,json,os

def oid(kind,raw):return hashlib.sha1(kind.encode()+b' '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
def tree(entries):
    root={}
    for e in entries:
        node=root;parts=e['path'].split('/')
        assert not Path(e['path']).is_absolute()and all(p not in ('','.','..')for p in parts),'UNSAFE_SOURCE_PATH'
        for p in parts[:-1]:node=node.setdefault(p,{})
        assert parts[-1]not in node,'DUPLICATE_SOURCE_PATH'
        node[parts[-1]]=(e['mode'],e['oid'])
    def build(node):
        raw=b''
        for name,value in sorted(node.items(),key=lambda x:x[0].encode()+(b'/'if isinstance(x[1],dict)else b'')):
            mode,key=('40000',build(value))if isinstance(value,dict)else value
            raw+=mode.encode()+b' '+name.encode()+b'\0'+bytes.fromhex(key)
        return oid('tree',raw)
    return build(root)

def verify(root,manifest,expected_sha):
    root=Path(root).resolve();raw=Path(manifest).read_bytes()
    assert expected_sha and hashlib.sha256(raw).hexdigest()==expected_sha,'UNAPPROVED_VALIDATION_MANIFEST'
    data=json.loads(raw);product=data['product'];delta=data['validation']['files']
    assert product['AS']=='2a81abdde120149860c1809b115428922a703fe9'and product['tree']=='9c4be894294f607c2cb585ccdf5d0dca239a2050','PRODUCT_IDENTITY_CHANGED'
    commit=base64.b64decode(product['commitBase64'],validate=True)
    assert oid('commit',commit)==product['AS']and commit.startswith(('tree '+product['tree']+'\n').encode()),'AS_TREE_BINDING_MISMATCH'
    assert len(product['files'])==1452 and tree(product['files'])==product['tree'],'PRODUCT_FILESET_MISMATCH'
    assert delta and tree(delta)==data['validation']['tree'],'VALIDATION_DELTA_MISMATCH'
    assert all(x['path'].startswith(('validation/','docs/'))for x in delta),'VALIDATION_SCOPE'
    rows=product['files']+delta;expected={x['path']:x for x in rows}
    assert len(expected)==len(rows)and tree(rows)==data['effective']['tree'],'EFFECTIVE_TREE_MISMATCH'
    actual={p.relative_to(root).as_posix():p for p in root.rglob('*')if p.is_file()and 'node_modules'not in p.parts}
    assert set(actual)==set(expected),('SOURCE_INVENTORY_MISMATCH',sorted(set(actual)^set(expected)))
    for name,path in actual.items():
        assert not path.is_symlink()and path.resolve().is_relative_to(root),'SOURCE_ALIAS'
        body=path.read_bytes();e=expected[name]
        assert len(body)==e['bytes']and hashlib.sha256(body).hexdigest()==e['sha256']and oid('blob',body)==e['oid'],('SOURCE_BYTES_MISMATCH',name)
        if os.name!='nt':assert bool(path.stat().st_mode&0o111)==(e['mode']=='100755'),('SOURCE_EXECUTABLE_MODE',name)
    for pin in ('v330_gate_input_pins.json','v330_gate_predecessor_pins_v3.json'):
        files=json.loads((root/'validation'/pin).read_bytes())['files']
        for name,e in files.items():assert name in expected and expected[name]['oid']==e['oid']and expected[name]['mode']==e['mode'],('INHERITED_INPUT_CHANGED',name)
    return {'productAS':product['AS'],'productTree':product['tree'],'productFiles':1452,
      'validationTree':data['validation']['tree'],'validationFiles':len(delta),'effectiveTree':data['effective']['tree'],
      'effectiveFiles':len(rows),'manifestSha256':expected_sha,'sourceInventoryComplete':True}
