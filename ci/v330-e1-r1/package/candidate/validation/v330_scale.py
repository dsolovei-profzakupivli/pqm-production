"""Synthetic whole-sheet resource probes, no network or operational DB."""
import json,sys,time,re
from pathlib import Path
from v330_fixture import server,reader,memory,seed,cells,source,ready,CALLBACKS,cleanup
results=[]
try:
    for size in (100,107,428,1000,5000,7000,10000):
        con=memory();start=time.perf_counter()
        for i in range(size):seed(con,f'{20000000+i:08}')
        seeded=time.perf_counter()-start
        src=source(*[cells(f'{20000000+i:08}',I='2026-12-16T12:00:00.123+02:00',M='Оновлений текст') for i in range(size)])
        counts={'sql':0,'rankQueries':0,'unscopedRankQueries':0};rank_samples=[]
        def trace(sql):
            counts['sql']+=1
            if 'ROW_NUMBER() OVER(PARTITION BY supplier_code' in sql:
                counts['rankQueries']+=1
                if len(rank_samples)<2:rank_samples.append(sql)
                if not re.search(r'\b(?:WHERE|AND)\s+(?:\w+\.)?supplier_code\s+IN\s*\(',sql,re.I):counts['unscopedRankQueries']+=1
        con.set_trace_callback(trace)
        start=time.perf_counter();cycle,state=ready(con,src);preview=time.perf_counter()-start
        assert state['summary']['update']==size,state['summary']
        assert reader.claim(con,'ЮО',cycle,state['revision'],'v330.admin');con.commit()
        start=time.perf_counter();r=reader.execute(con,'ЮО',cycle,src,CALLBACKS);applied=time.perf_counter()-start
        assert r['successful']==size and r['updated']==size and r['errors']==0,r
        assert con.execute('SELECT COUNT(*) FROM supplier_edr_verification_events').fetchone()[0]==size
        assert con.execute('SELECT COUNT(*) FROM supplier_edr_profiles WHERE last_google_received_at<>?',('2026-12-15T13:00:00+02:00',)).fetchone()[0]==size
        payload,plan=con.execute('SELECT LENGTH(CAST(payload AS BLOB)),LENGTH(CAST(plan_json AS BLOB)) FROM google_reader_current').fetchone()
        entry={'rows':size,'seedSeconds':round(seeded,3),'previewSeconds':round(preview,3),'applySeconds':round(applied,3),'stateBytes':payload,'planBytes':plan,'sqliteBytes':con.execute('PRAGMA page_count').fetchone()[0]*con.execute('PRAGMA page_size').fetchone()[0],**counts,'rankQuerySamples':rank_samples,'result':r}
        results.append(entry);print(json.dumps({k:v for k,v in entry.items() if k not in ('result','rankQuerySamples')}),flush=True)
        con.close()
finally:
    Path(sys.argv[1]).write_text(json.dumps({'boundary':'synthetic in-memory full shipped schema; real planner/SQLite/events; no external transport','runs':results},ensure_ascii=False,indent=2),encoding='utf-8')
    cleanup()
