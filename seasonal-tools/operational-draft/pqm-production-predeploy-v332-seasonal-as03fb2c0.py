"""Operational Pre-Deploy: exact source + accepted Linux evidence + storage boundaries.
Does not recreate or waive the ordinary Linux Gate. Never opens the working DB.
"""
from pathlib import Path
import json,os
from pqm_prod_ops_v332_seasonal import environment,authorization,verify_product,_storage_mounts,_storage_profile
def main():
 environment()
 data=Path('/var/data');s=data.lstat();root=Path('/').stat();parent=data.parent.stat()
 assert not data.is_symlink()and data.is_dir(),'PQM_STOP unsafe data alias'
 meta={'exists':True,'is_dir':True,'is_symlink':False,'resolved':str(data.resolve()),'device':s.st_dev,'device_identity':f'{os.major(s.st_dev)}:{os.minor(s.st_dev)}','inode':s.st_ino,'parent_device':parent.st_dev,'parent_inode':parent.st_ino,'root_device':root.st_dev,'nonempty':next(data.iterdir(),None)is not None}
 mounts=_storage_mounts(Path('/proc/self/mountinfo').read_text());profile=_storage_profile(meta,mounts)
 print('PQM_PREDEPLOY_STORAGE='+json.dumps({'Metadata':meta,'Mounts':[m for m in mounts if m['mountpoint']in('/','/var/data','/tmp')],'Profile':profile}),flush=True)
 c,a,approval_sha=authorization();identity=verify_product(c)
 print(json.dumps({'Result':'PQM_PREDEPLOY_OPERATIONAL_PASS','Source':identity,'ApprovedReleaseSHA256':approval_sha,'WorkingDBIO':0,'Network':0,'ApplicationImports':0,'FullLinuxGate':'Separately accepted primary evidence bound; not rerun or waived'}),flush=True)
if __name__=='__main__':main()
