"""Pure Git object/tree hashing, never writes Git objects."""
import hashlib
def sha(raw):return hashlib.sha256(raw).hexdigest()
def oid(kind,raw):return hashlib.sha1(kind.encode()+b' '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
def tree(entries):
    nodes={}
    for entry in entries:
        node=nodes;parts=entry['path'].split('/')
        for part in parts[:-1]:node=node.setdefault(part,{})
        node[parts[-1]]=(entry['mode'],entry['oid'])
    def build(node):
        raw=b''
        for name,value in sorted(node.items(),key=lambda item:item[0].encode()+(b'/' if isinstance(item[1],dict) else b'')):
            mode,digest=('40000',build(value)) if isinstance(value,dict) else value
            raw+=mode.encode()+b' '+name.encode()+b'\0'+bytes.fromhex(digest)
        return oid('tree',raw)
    return build(nodes)
