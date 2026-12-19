"""External acceptance: exact actual multisets, statuses and routed receipts."""
from pathlib import Path
from collections import Counter
import hashlib,json
ROOT=Path(__file__).resolve().parents[1]
RETIRED={
 'validation.v329_current_contracts.complete_current.<locals>.RetiredConversion.test_protocol_pdf':'N/A V32.9: local DOCX-to-PDF conversion retired; stored-PDF/real-DOCX contracts run separately',
 'validation.v329_current_contracts.complete_current.<locals>.RetiredConversion.test_pdf_conversion_preserves_decision_link_annotations':'N/A V32.9: current DOCX-to-PDF conversion retired; DOCX hyperlinks and stored PDFs checked separately'}

def load(path):return json.loads(Path(path).read_bytes())

def actual(data,required,exit_code=0,allowed_skips=None):
    allowed_skips=allowed_skips or {}
    assert required and all(isinstance(x,str)for x in required),'ZERO_OR_INVALID_REQUIRED_IDS'
    wanted=Counter(required)
    assert data.get('status')=='PASS'and exit_code==0,'STATUS_EXIT_CONTRADICTION'
    assert type(data.get('testsRun'))is int and data['testsRun']==len(required),'ACTUAL_COUNT_MISMATCH'
    assert data.get('complete') is True,'INCOMPLETE'
    assert data.get('expectedCount',len(required))==len(required),'EXPECTED_COUNT_MISMATCH'
    for key in ('expectedIds','collectedIds'):
        values=data.get(key)
        assert isinstance(values,list)and all(isinstance(x,str)for x in values)and Counter(values)==wanted,key.upper()+'_MULTISET_MISMATCH'
    rows=data.get('outcomes');assert isinstance(rows,list),'MISSING_ACTUAL_OUTCOMES'
    assert all(isinstance(x,dict)and isinstance(x.get('id'),str)for x in rows),'INVALID_ACTUAL_OUTCOME'
    assert Counter(x['id']for x in rows)==wanted,'ACTUAL_OUTCOME_MULTISET_MISMATCH'
    for row in rows:
        status=row.get('status')
        if status=='SKIP':
            assert row['id']in allowed_skips and row.get('detail')==allowed_skips[row['id']],'UNAPPROVED_SKIP'
        else:assert status=='PASS','NONPASS_ACTUAL_OUTCOME'
    if 'counts'in data:assert data['counts']==dict(Counter(x['status']for x in rows)),'STATUS_COUNTS_CONTRADICTION'
    return {'actualCases':len(rows),'uniqueIds':len(wanted),'allowedHistoricalSkips':sum(x['status']=='SKIP'for x in rows)}

def receipt_path(folder,old):
    if old=='test_supplier_classification_http.SupplierClassificationHttpTests.test_13_preserves_existing_integration_semantics_after_manual_override':
        return Path(folder)/'manual-priority-current-v2.json'
    return Path(folder)/('slot-'+hashlib.sha256(old.encode()).hexdigest()[:16]+'.json')

def regression(data,folder,exit_code=0):
    required=load(ROOT/'validation/v330_gate_prior_ids.json')['ids']
    result=actual(data,required,exit_code,RETIRED)
    mapping=load(ROOT/'validation/v330_gate_mapping_v3.json')['slots']
    routed=load(Path(folder)/'routing-v3.json')
    assert routed.get('mapped')==mapping,'ROUTING_RECEIPT_MISMATCH'
    assert routed.get('actualCount')==len(required)and routed.get('expectedPriorCount')==len(required),'ROUTING_COUNT_MISMATCH'
    assert not routed.get('unresolvedUnchanged'),'UNRESOLVED_ROUTE'
    outcomes={row['id']:row for row in data['outcomes']}
    for old,entry in mapping.items():
        assert outcomes[old]['status']=='PASS','ROUTED_PARENT_NOT_PASS'
        path=receipt_path(folder,old);assert path.is_file(),('MISSING_CHILD_RECEIPT',old)
        child=load(path);actual(child,[entry['target']],0)
    return {**result,'routedReceipts':len(mapping)}

def document_ids():
    from validation.v330_gate_document_history import METHODS
    replacements={'test_text_newlines_are_portable_and_binary_is_byte_exact','test_github_and_render_require_current_and_historical_checks'}
    return [('validation.v329_completed_test_document_release_integrity_v1'if n in replacements else 'test_document_release_integrity_v1')+'.DocumentReleaseIntegrity.'+n for n in METHODS]

def check(job,data,exit_code,strict_linux=False):
    kind=job['kind'];path=Path(job['result'])
    if kind=='negative':
        fault=job['expected'];guard={'empty':'ZERO_TESTS','missing':'CASE_INVENTORY_MISMATCH','not-executed':'EXECUTION_LOSS'}[fault]
        assert exit_code!=0 and data.get('status')=='FAIL'and data.get('fault')==fault and guard in data.get('guard',''),'NEGATIVE_CONTROL_NOT_REJECTED'
        return {'negativeGuard':guard}
    if kind=='regression':return regression(data,path.parent,exit_code)
    if kind=='unittest':return actual(data,job['expected'],exit_code)
    if kind=='document':return actual(data,document_ids(),exit_code)
    if kind=='history':
        child=path.parent/'child-results.json'
        assert child.is_file(),'MISSING_HISTORY_CHILD_RECEIPT'
        assert Path(data.get('actualChildReport','')).resolve()==child.resolve(),'WRONG_HISTORY_CHILD_RECEIPT'
        assert data.get('ids')==job['expected']and data.get('testsRun')==len(job['expected']),'HISTORY_SUMMARY_MISMATCH'
        assert data.get('status')=='PASS'and exit_code==0,'STATUS_EXIT_CONTRADICTION'
        return actual(load(child),job['expected'],0)
    assert data.get('status')=='PASS'and exit_code==0,'STATUS_EXIT_CONTRADICTION'
    if kind=='resource':assert data.get('actualOfficerHTTPWrites',{}).get('status')=='PASS','OFFICER_HTTP_PROOF_MISSING'
    if kind=='preview':
        assert data.get('rows')==10000 and data.get('visibleRows')==20 and data.get('backendExit')==0,'PREVIEW_PROOF_MISSING'
        assert (path.parent/'large-preview.png').is_file()and (path.parent/'large-preview.png').stat().st_size>0,'PREVIEW_SCREENSHOT_MISSING'
        if strict_linux:assert data.get('memory',{}).get('browserAndDriverSummedRSS',0)>0,'PREVIEW_MEMORY_MISSING'
    if job['name']=='notice-process-restart':
        assert data.get('actualProcesses')==2 and data.get('sameOwnedDatabase')is True and data.get('tasksUnchanged')is True,'RESTART_PROOF_MISSING'
        assert data.get('noticeBefore')==data.get('noticeAfter')and data.get('noticeBefore',{}).get('required'),'RESTART_NOTICE_MISMATCH'
    if job['name'].startswith('browser-'):
        assert data.get('fixtureExit')==0 and not data.get('pageErrors'),'BROWSER_PROOF_MISSING'
        names=({f'{kind}-{theme}.png'for kind in ('reader','admin')for theme in ('light','dark')}
               if job['name']=='browser-reader'else {f'coverage-{theme}-{winter}.png'for theme in ('light','dark')for winter in (0,1)})
        assert all((path.parent/name).is_file()and (path.parent/name).stat().st_size>0 for name in names),'SCREENSHOTS_MISSING'
        if job['name']=='browser-reader':assert set(data.get('themes',{}))=={'light','dark'},'BROWSER_THEME_PROOF_MISSING'
        else:assert len(data.get('matrix',[]))==4 and data.get('pdf'),'BROWSER_MATRIX_PDF_MISSING'
    return {'semanticReceiptChecked':kind}
