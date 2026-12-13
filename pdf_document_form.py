"""Conservative structural PDF signals, independent of OCR/name/signature checks.

A page covered >=82% by substantial raster images is a scan signal, including
when searchable text is present. This is never authenticity/signature evidence.
Small logos, image resources not drawn on the page, and unreadable PDFs do not
establish a scanned copy. No extracted text or personal values leave this module.
"""
from io import BytesIO
from pypdf import PdfReader
from pypdf.generic import ContentStream

SCAN_NOTICE = 'Ознаки сканованої копії. Очікується оригінальний електронний документ'

def _multiply(a, b):
    return (a[0]*b[0]+a[1]*b[2], a[0]*b[1]+a[1]*b[3],
            a[2]*b[0]+a[3]*b[2], a[2]*b[1]+a[3]*b[3],
            a[4]*b[0]+a[5]*b[2]+b[4], a[4]*b[1]+a[5]*b[3]+b[5])

def inspect(data):
    result={'kind':'unknown','scan_signs':False,'pages':[],'method':'raster-page-coverage-v1'}
    try:
        reader=PdfReader(BytesIO(data));identity=(1,0,0,1,0,0)
        if reader.is_encrypted or not reader.pages:return result
        if len(reader.pages)>30:return result
        for page in reader.pages:
            box=page.cropbox;x0,y0,x1,y1=map(float,box)
            width,height=x1-x0,y1-y0
            if width<=0 or height<=0:return result
            covered=set();image_count=0;operations=0
            def walk(stream,resources,matrix,depth=0,ancestors=(),clip=None):
                nonlocal image_count,operations
                if depth>8:raise ValueError('PDF nesting limit')
                clip=clip or (x0,y0,x1,y1)
                stack=[];resources=resources.get_object() if resources else {}
                objects=resources.get('/XObject',{});objects=objects.get_object() if hasattr(objects,'get_object') else objects
                for operands,operator in ContentStream(stream,reader).operations:
                    operations+=1
                    if operations>50000:raise ValueError('PDF operation limit')
                    if operator in (b'W',b'W*'):raise ValueError('Clipped image coverage is indeterminate')
                    if operator==b'q':stack.append(matrix)
                    elif operator==b'Q':
                        if stack:matrix=stack.pop()
                    elif operator==b'cm' and len(operands)==6:matrix=_multiply(tuple(map(float,operands)),matrix)
                    elif operator==b'Do' and operands and operands[0] in objects:
                        obj=objects[operands[0]].get_object()
                        if obj.get('/Subtype')=='/Form':
                            marker=id(obj)
                            if marker in ancestors:raise ValueError('Recursive PDF form')
                            transform=_multiply(tuple(map(float,obj.get('/Matrix',identity))),matrix)
                            bounds=obj.get('/BBox')
                            if not bounds or len(bounds)!=4:raise ValueError('Unknown form bounds')
                            a,b,c,d,e,f=transform
                            if not ((abs(b)<1e-5 and abs(c)<1e-5) or (abs(a)<1e-5 and abs(d)<1e-5)):raise ValueError('Unknown form transform')
                            l,bt,r,t=map(float,bounds);points=[(a*x+c*y+e,b*x+d*y+f) for x,y in [(l,bt),(l,t),(r,bt),(r,t)]]
                            roi=(max(clip[0],min(p[0] for p in points)),max(clip[1],min(p[1] for p in points)),min(clip[2],max(p[0] for p in points)),min(clip[3],max(p[1] for p in points)))
                            walk(obj,obj.get('/Resources',resources),transform,depth+1,(*ancestors,marker),roi)
                        elif obj.get('/Subtype')=='/Image' and obj.get('/ImageMask',False)!=True:
                            if min(int(obj.get('/Width',0)),int(obj.get('/Height',0)))<256:continue
                            a,b,c,d,e,f=matrix
                            # Avoid speculative coverage for skewed/rotated rectangles.
                            if not ((abs(b)<1e-5 and abs(c)<1e-5) or (abs(a)<1e-5 and abs(d)<1e-5)):continue
                            points=[(e,f),(a+e,b+f),(c+e,d+f),(a+c+e,b+d+f)]
                            left=max(clip[0],min(p[0] for p in points));right=min(clip[2],max(p[0] for p in points))
                            bottom=max(clip[1],min(p[1] for p in points));top=min(clip[3],max(p[1] for p in points))
                            if max(0,right-left)*max(0,top-bottom)<width*height*.1:continue
                            image_count+=1
                            if image_count>256:raise ValueError('PDF image limit')
                            for row in range(32):
                                for col in range(32):
                                    x=x0+width*(col+.5)/32;y=y0+height*(row+.5)/32
                                    if left<=x<=right and bottom<=y<=top:covered.add((row,col))
            contents=page.get_contents()
            if contents is not None:walk(contents,page.get('/Resources',{}),identity)
            ratio=len(covered)/1024
            result['pages'].append({'raster_coverage':round(ratio,4),'substantial_images':image_count,
                                    'text_layer':bool((page.extract_text() or '').strip()),'scan_signs':ratio>=.82})
        result['scan_signs']=any(p['scan_signs'] for p in result['pages'])
        if result['scan_signs']:
            scanned=[p for p in result['pages'] if p['scan_signs']]
            result['kind']='mixed' if len(scanned)<len(result['pages']) else 'raster_with_text' if any(p['text_layer'] for p in scanned) else 'raster'
        elif all(p['text_layer'] for p in result['pages']):result['kind']='text_layer'
        return result
    except Exception:
        # Partial/invalid inspection must never establish scan/authenticity status.
        return {'kind':'unknown','scan_signs':False,'pages':[],'method':result['method']}

def check(forms):
    signs=any(form.get('scan_signs') for form in forms)
    known=bool(forms) and all(form.get('kind')=='text_layer' for form in forms)
    detail=SCAN_NOTICE if signs else ('Виявлено текстовий шар; оригінальність документа та чинність КЕП цим не підтверджуються.' if known else 'Недостатньо технічних ознак для визначення форми документа.')
    return {'key':'mvs_document_form','label':'Форма документа','status':'warning' if signs else 'neutral','detail':detail}
