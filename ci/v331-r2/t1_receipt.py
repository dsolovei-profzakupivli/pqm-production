"""Separate practical evidence verification from mandatory actual Linux binding."""
from collections import Counter
def practical(d):
 assert d['status']in('PASS_ADDRESSED_LOCAL_PRACTICAL_ACCESSIBILITY','PASS_F21_CURRENT_PRACTICAL_ACCESS_V1'),'T1_PRIMARY_STATUS'
 assert type(d['fixtureExit'])is int and d['fixtureExit']==0 and not d['scriptErrors'],'T1_PRIMARY_EXIT_ERRORS'
 assert d['stableAfterResize']is True and len(d['samples'])>=4 and d['retiredToleranceChanged']is False and d['productBytesChanged']is False,'T1_STABILITY_BOUNDARIES'
 snapshots=[]
 for s in d['samples']:
  c=s['content'];assert c['viewport']==[1280,720] and c['windowY']==0 and c['allVisibleTextUnclipped']is True and c['allControlsAvailable']is True,'T1_VIEWPORT_CONTENT'
  assert c['texts'] and all(t['rects'] and all(r['inside']is True and r['hit']is True and r['box']['bottom']<=c['limit'] and r['box']['top']>=0 and r['box']['left']>=0 and r['box']['right']<=1280 for r in t['rects'])for t in c['texts']),'T1_TEXT_BOXES'
  assert Counter(x['id']for x in c['controls'])==Counter(['historyPrev','historyNext']) and all(x['inside']is True and x['hit']is True and x['focusable']is True and x['box']['bottom']<=c['limit'] and x['box']['top']>=0 for x in c['controls']),'T1_CONTROL_BOXES'
  assert c['controls'][0]['disabled']is True and c['controls'][1]['disabled']is False,'T1_INITIAL_BUTTON_SEMANTICS'
  legacy=s['legacy'];overflow=legacy['scrollHeight']>legacy['clientHeight']+1
  assert legacy['underNav']==0 and legacy['contextCount']<=1 and legacy['windowY']==0 and legacy['root']['bottom']<=720+.5 and legacy['style']['headerBackground']not in('transparent','rgba(0, 0, 0, 0)'),'T1_UNCHANGED_ROOT_HEADER_CRITERIA'
  assert not overflow or(legacy['sticky']and legacy['allHeadersPinned']and legacy['rowMoved']and legacy['scroller']['bottom']-legacy['headerAfter']['bottom']>=16),'T1_UNCHANGED_ALL_HEADERS_MIN_AREA'
  assert legacy['scrollWidth']<=legacy['clientWidth']+1 or legacy['actualX']>0,'T1_UNCHANGED_INTERNAL_X'
  assert c['activeView']=='history' and c['theme']=='light' and c['winter']=='on' and 'заявок'in c['text']and 'сторінка 1 із'in c['text'],'T1_EXACT_HISTORY_RENDERED_STATE'
  snapshots.append({**{k:c[k]for k in('footer','banner','contentBottom','viewport')},'textRects':[[r['box']for r in t['rects']]for t in c['texts']],'controlRects':[x['box']for x in c['controls']]})
 assert all(s==snapshots[0]for s in snapshots),'T1_RECOMPUTED_STABILITY'
 a=d['actions'];assert [x['action']for x in a]==['mouseNext','keyboardPrevious'] and [x['page']for x in a]==[2,1] and all(type(x['HTTP'])is int and x['HTTP']==200 and x['request'].startswith('/api/application-history?')and x['content']['allControlsAvailable']is True and x['content']['allVisibleTextUnclipped']is True for x in a) and a[0]['firstID']!=a[1]['firstID'],'T1_ACTUAL_PAGINATION'
 s=d['scroll'];assert s['afterVertical']['top']>s['before']['top'] and s['afterHorizontal']['left']>s['afterVertical']['left'] and abs(s['headBefore']['y']-s['headAfter']['y'])<2 and s['originalStickyThresholdUnchanged']==2 and s['windowY']==0,'T1_INTERNAL_SCROLL_STICKY'
 return {'type':'T1_PRACTICAL_CONTENT_RECEIPT_V1','status':'PASS_PRACTICAL_RECEIPT_ONLY','actualLinuxAdmission':False,'originalGeometry':'SEPARATE_PRESERVED'}

def linux(d,owner,source_hashes,source_proof):
 practical(d)
 assert d['status']=='PASS_F21_CURRENT_PRACTICAL_ACCESS_V1' and d['actualLinux']is True and type(d['uid'])is int and d['uid']==d['gid']==10001,'T1_FRESH_ACTUAL_LINUX_UID'
 assert d['owner']==owner and d['source']==d['sourceAfter']==source_proof and d['sourceBinding']==source_hashes,'T1_FRESH_OWNER_SOURCE'
 assert d['fontsReady']is True and d['consecutiveRelevantFramesStable']is True,'T1_FRESH_LAYOUT_STABILITY'
 original=[{'footer':s['legacy']['footer'],'banner':s['legacy']['banner'],'limit':s['legacy']['bottom'],'withinOriginalFooterTolerance':s['legacy']['footer']['bottom']<=s['legacy']['bottom']+.5,'originalFooterHit':s['legacy']['footerFullyVisible']}for s in d['samples']]
 return {'type':'F21_CURRENT_PRACTICAL_ACCESS_V1','status':'PASS','ID':'sandbox|r1_browser|transition:history-resize','occurrence':1,'owner':owner,'source':source_proof,'originalGeometryRelabeled':False,'currentOriginalFooterMeasurements':original}
