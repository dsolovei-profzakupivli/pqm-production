"""Local adapter reusing the attested, joining/cleaning SQLite HTTP fixture."""
import importlib.util,json,os,sys
from pathlib import Path
path=Path(os.environ['PQM_V329_ACCEPTED_FIXTURE']).resolve(strict=True)
spec=importlib.util.spec_from_file_location('accepted_v328_fixture',path);f=importlib.util.module_from_spec(spec);spec.loader.exec_module(f)
original=f.seed
def seed(server,secret,theme):
    original(server,secret,theme)
    from contextlib import closing
    with closing(server.db()) as con:
        for role in ['officer','viewer']:
            con.execute("INSERT INTO auth_users(username,password_hash,role,active,created_at,updated_at,created_by) VALUES (?,?,?,1,'fixture','fixture','fixture')",('sandbox.'+role,server.hash_password(secret),role))
        for role in ['admin','officer','viewer']:
            oid=con.execute("INSERT INTO authorized_officers(full_name,role,active,created_at,updated_at) VALUES (?,'УО',1,'fixture','fixture')",('Тестова '+role,)).lastrowid
            con.execute('UPDATE auth_users SET officer_id=? WHERE username=?',(oid,'sandbox.'+role))
        con.commit()
    (Path(sys.argv[2])/'storage.json').write_text(json.dumps({'path':str(server.DATA_DIR),'owned':True}),encoding='utf-8')
f.seed=seed
if __name__=='__main__':f.main()
