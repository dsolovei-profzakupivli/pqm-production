"""Separate audit only: exercise unchanged CSV exports with a newer pending bid."""
import csv,io,json,sys
from pathlib import Path
from v330_fixture import server,seed,cleanup
try:
    with server.db() as con:
        seed(con,'00123456')
        con.execute("UPDATE submissions SET date_published='2026-12-01T12:00:00+02:00',qualification_id='v330-reviewed-q' WHERE supplier_code='00123456'")
        con.execute("INSERT INTO qualifications(id,framework_id,submission_id,status,decision_date,raw_json,synced_at) VALUES('v330-reviewed-q','v330','v330-00123456','active','2026-12-02','{}','2026-12-02')")
        raw=con.execute("SELECT raw_json FROM submissions WHERE id='v330-00123456'").fetchone()[0]
        con.execute("INSERT INTO submissions(id,framework_id,supplier_code,supplier_name,date_published,qualification_id,raw_json,synced_at) VALUES('v330-pending','v330','00123456','СИНТЕТИЧНИЙ ПОСТАЧАЛЬНИК','2026-12-16T12:00:00+02:00','v330-pending-q',?,'2026-12-16')",(raw,))
        con.execute("INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at) VALUES('v330-pending-q','v330','v330-pending','pending','{}','2026-12-16')")
        con.execute("INSERT INTO registry_contracts(id,framework_id,qualification_id,supplier_code,status,raw_json,synced_at) VALUES('v330-rc','v330','v330-reviewed-q','00123456','active','{}','2026-12-02')")
    filters={'supplier_codes':['00123456'],'selected_mode':True}
    rows=server.build_supplier_edr_export_rows('ЮО',filters=filters)
    data={'expectedLastReviewedApplicationDate':'2026-12-01','excludedPendingApplicationDate':'2026-12-16','existingSupplierCsvRows':rows}
    raw=server.edr_monitoring_export_csv(['00123456']);data['existingMonitoringCsv']=list(csv.reader(io.StringIO(raw.decode('utf-8-sig'))))
    data['supplierCsvLastApplicationDate']=rows[0]['Дата останньої заявки']
    data['monitoringCsvLastApplicationDate']=data['existingMonitoringCsv'][1][6]
    assert data['monitoringCsvLastApplicationDate']==data['expectedLastReviewedApplicationDate']
    data['status']='DISCREPANCY_CONFIRMED' if data['supplierCsvLastApplicationDate']!=data['expectedLastReviewedApplicationDate'] else 'MATCHES'
    data['productExportCodeChanged']=False
    Path(sys.argv[1]).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(data,ensure_ascii=False))
finally:cleanup()
