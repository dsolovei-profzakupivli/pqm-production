"""Offline proof output, not a synchronization data store or runtime input."""
import gzip,hashlib,json
from pathlib import Path
import core as c

def write_rows(path,rows):
    count=0;h=hashlib.sha256()
    with gzip.open(path,'wt',encoding='utf8',compresslevel=1) as output:
        for row in rows:
            raw=c.text(row)+'\n';output.write(raw);h.update(raw.encode());count+=1
    return {'rows':count,'sha256':h.hexdigest(),'file':Path(path).name}

def db_rows(con):
    managers={r['id']:c.digest({k:r[k] for k in r.keys() if k!='id'}) for r in con.execute('SELECT * FROM supplier_managers')}
    checks={r['id']:c.digest({k:r[k] for k in r.keys() if k!='id'}) for r in con.execute('SELECT * FROM supplier_nazk_checks')}
    tables=['supplier_edr_profiles','supplier_google_receipts','supplier_edr_verification_events',
        'supplier_managers','submission_nazk_controls','supplier_manual_classifications','supplier_manual_classification_events']
    for table in tables:
        for raw in con.execute('SELECT * FROM '+table):
            row=dict(raw);code=str(row.get('supplier_code') or '')
            technical={}
            if table in {'supplier_edr_verification_events','supplier_managers','supplier_manual_classification_events'}:
                technical['id']=row.pop('id')
            if table=='supplier_google_receipts':technical['source_fingerprint']=row.pop('source_fingerprint')
            if table=='submission_nazk_controls':
                if row.get('manager_id') is not None:row['manager_id']={'manager_identity':managers[row['manager_id']]}
                if row.get('supplier_nazk_check_id') is not None:row['supplier_nazk_check_id']={'check_identity':checks[row['supplier_nazk_check_id']]}
            yield {'table':table,'supplier_code':code,'business':row,'technical':technical}

def workbook_rows(path):
    from openpyxl import load_workbook
    book=load_workbook(path,read_only=True)
    try:
        for sheet in book:
            for n,row in enumerate(sheet.iter_rows()):
                yield {'sheet':sheet.title,'header':n==0,'cells':[[cell.value,cell.data_type,cell.number_format,
                    cell.font.bold,cell.font.color.type if cell.font.color else None,
                    cell.font.color.rgb if cell.font.color and cell.font.color.type=='rgb' else None,
                    cell.fill.fgColor.rgb,cell.alignment.vertical,cell.alignment.wrap_text] for cell in row]}
    finally:book.close()

def xlsx_manifest(path):
    import xml.etree.ElementTree as ET
    from zipfile import ZipFile
    records=[]
    with ZipFile(path) as package:
        for name in sorted(n for n in package.namelist() if n.startswith('xl/worksheets/sheet') and n.endswith('.xml')):
            widths={};pane=None;filters=None
            with package.open(name) as handle:
                for event,element in ET.iterparse(handle,events=('end',)):
                    tag=element.tag.rsplit('}',1)[-1]
                    if tag=='col':widths[element.attrib['min']]=element.attrib.get('width')
                    elif tag=='pane':pane=dict(element.attrib)
                    elif tag=='autoFilter':filters=element.attrib.get('ref')
                    element.clear()
            records.append({'xml':name,'widths':widths,'pane':pane,'filter':filters})
    return records
