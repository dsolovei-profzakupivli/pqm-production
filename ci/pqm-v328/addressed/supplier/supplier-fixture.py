from pathlib import Path
import sys, tempfile

root=Path.cwd()
data=Path(sys.argv[1]).resolve()
lab=Path(__file__).resolve().parent
synthetic=lab/"synthetic-data"
assert data!=synthetic and data.is_relative_to(synthetic)
tempfile.tempdir=str(synthetic)
sys.path.insert(0,str(root))
fixture=root/"validation"/"edr_classification_browser_fixture.py"
source=fixture.read_text(encoding="utf-8").split("if __name__ == '__main__':",1)[0]
source=source.replace("from test_production_supplier_classification import PASSWORD, request",
                      "PASSWORD = 'Pqm-local-only-supplier-fixture'")
exec(compile(source,str(fixture),"exec"),globals())
original=prepare_database

def prepare_database(server, root, data, sandbox):
    original(server,root,data,sandbox)
    full='Товариство з обмеженою відповідальністю «Тестове підприємство з постачання обладнання, матеріалів і технічного обслуговування»'
    with server.db() as con:
        con.execute("UPDATE supplier_edr_profiles SET full_name=?,short_name=? WHERE supplier_code='00000012'",
                    (full,'ТОВ «Тестове підприємство»'))
        con.execute("UPDATE supplier_registry_summary SET supplier_name=? WHERE supplier_code='00000012'",(full,))
        con.execute("UPDATE submissions SET supplier_name=? WHERE supplier_code='00000012'",(full,))
        con.execute("""INSERT INTO auth_users(username,password_hash,role,created_at,updated_at,created_by)
            VALUES('fixture-viewer',?,'viewer','fixture','fixture','fixture')""",(server.hash_password(PASSWORD),))
        def seed(sid,code,name,form,country):
            raw=json.dumps({'tenderers':[{'identifier':{'id':code},'legalForm':form,'address':{'countryCode':country}}]})
            con.execute("""INSERT INTO submissions(id,framework_id,supplier_name,supplier_code,date_published,qualification_id,raw_json,synced_at)
                VALUES(?,'f',?,?,?,?,?,?)""",(sid,name,code,APPLICATION_DATE,sid,raw,APPLICATION_DATE))
            con.execute("""INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at)
                VALUES(?,'f',?,'active','{}',?)""",(sid,sid,APPLICATION_DATE))
            con.execute("INSERT INTO supplier_registry_summary(supplier_code,supplier_name,refreshed_at) VALUES(?,?,?)",
                        (code,name,APPLICATION_DATE))
        seed('foreign','00000025','Baltic Test Supplier','legal_entity','PL')
        for i in range(1,101):
            seed(f'scroll-{i}',f'ТТ0099{i:04d}',f'Контрольний постачальник {i:03d}','legal_entity','UA')

serve(data,"start-addressed")
