"""Synthetic PDF form signals and unchanged exact name matching; no personal data."""
import ast,io,re,sys,unittest
from pathlib import Path
from datetime import datetime,date
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject,NameObject,NumberObject,DecodedStreamObject,ArrayObject
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import pdf_document_form as forms

def pdf(*,image=True,text=False,small=False,unused=False,tiled=False,clipped=False):
    writer=PdfWriter();page=writer.add_blank_page(600,800)
    resources=DictionaryObject();page[NameObject('/Resources')]=resources
    content=[]
    if image:
        obj=DecodedStreamObject();obj.set_data(bytes([245,245,245])*300*300)
        for key,value in {'/Type':NameObject('/XObject'),'/Subtype':NameObject('/Image'),'/Width':NumberObject(300),'/Height':NumberObject(300),'/ColorSpace':NameObject('/DeviceRGB'),'/BitsPerComponent':NumberObject(8)}.items():obj[NameObject(key)]=value
        resources[NameObject('/XObject')]=DictionaryObject({NameObject('/Im'):writer._add_object(obj.flate_encode())})
        if clipped:content.append('0 0 30 30 re W n')
        if not unused:content.append('q '+('60 0 0 60 20 20' if small else '300 0 0 800 0 0' if tiled else '600 0 0 800 0 0')+' cm /Im Do Q')
        if tiled:content.append('q 300 0 0 800 300 0 cm /Im Do Q')
    if text:
        resources[NameObject('/Font')]=DictionaryObject({NameObject('/F1'):writer._add_object(DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')}))})
        content.append('BT /F1 12 Tf 30 700 Td (SYNTHETIC TEXT LAYER) Tj ET')
    stream=DecodedStreamObject();stream.set_data('\n'.join(content).encode());page[NameObject('/Contents')]=writer._add_object(stream)
    out=io.BytesIO();writer.write(out);return out.getvalue()

class PdfForm(unittest.TestCase):
    def test_scan_without_text(self):
        result=forms.inspect(pdf());self.assertTrue(result['scan_signs']);self.assertEqual('raster',result['kind'])
    def test_scan_with_ocr_text(self):
        result=forms.inspect(pdf(text=True));self.assertTrue(result['scan_signs']);self.assertEqual('raster_with_text',result['kind'])
    def test_small_logo_is_not_scan(self):self.assertFalse(forms.inspect(pdf(text=True,small=True))['scan_signs'])
    def test_unused_image_is_not_scan(self):self.assertFalse(forms.inspect(pdf(text=True,unused=True))['scan_signs'])
    def test_tiled_scan(self):self.assertTrue(forms.inspect(pdf(tiled=True))['scan_signs'])
    def test_clipped_images_are_indeterminate(self):self.assertEqual('unknown',forms.inspect(pdf(clipped=True))['kind'])
    def test_text_layer_is_not_authenticity(self):
        result=forms.inspect(pdf(image=False,text=True));self.assertEqual('text_layer',result['kind'])
        check=forms.check([result]);self.assertEqual('neutral',check['status']);self.assertIn('не підтверджуються',check['detail'])
    def test_blank_unknown(self):self.assertEqual('unknown',forms.inspect(pdf(image=False))['kind'])
    def test_invalid_unknown(self):self.assertEqual('unknown',forms.inspect(b'%PDF-invalid')['kind'])
    def test_no_document_neutral(self):self.assertEqual('neutral',forms.check([])['status'])
    def test_warning_independent_of_name_or_ocr(self):
        for fields in [{'person_matches_manager':True},{'person_matches_manager':False},{'ocr_used':True},{'ocr_used':False}]:
            result=forms.check([{**forms.inspect(pdf(text=True)),**fields}]);self.assertEqual('warning',result['status']);self.assertEqual(forms.SCAN_NOTICE,result['detail'])
    def test_full_page_form_wrapper(self):
        self.assertTrue(forms.inspect(self.wrapped([0,0,600,800]))['scan_signs'])
    def test_clipped_form_is_not_full_page_scan(self):
        self.assertFalse(forms.inspect(self.wrapped([0,0,60,60]))['scan_signs'])
    def test_encrypted_is_unknown(self):
        writer=PdfWriter(clone_from=io.BytesIO(pdf()));writer.encrypt('SYNTHETIC');out=io.BytesIO();writer.write(out)
        self.assertEqual('unknown',forms.inspect(out.getvalue())['kind'])
    @staticmethod
    def wrapped(bounds):
        writer=PdfWriter(clone_from=io.BytesIO(pdf(text=True)));page=writer.pages[0]
        form=DecodedStreamObject();form.set_data(page.get_contents().get_data())
        form.update({NameObject('/Type'):NameObject('/XObject'),NameObject('/Subtype'):NameObject('/Form'),NameObject('/BBox'):ArrayObject([NumberObject(x) for x in bounds]),NameObject('/Resources'):page['/Resources']})
        page[NameObject('/Resources')]=DictionaryObject({NameObject('/XObject'):DictionaryObject({NameObject('/Fm'):writer._add_object(form)})})
        stream=DecodedStreamObject();stream.set_data(b'/Fm Do');page[NameObject('/Contents')]=writer._add_object(stream)
        out=io.BytesIO();writer.write(out);return out.getvalue()
    def test_exact_names_not_weakened(self):
        source=ast.parse((ROOT/'server.py').read_text(encoding='utf-8'));nodes=[n for n in source.body if isinstance(n,ast.FunctionDef) and n.name in ['normalized_value','analyze_mvs_extract','parse_ukrainian_date']]
        ns={'re':re,'datetime':datetime,'date':date};exec(compile(ast.Module(body=nodes,type_ignores=[]),'<unchanged exact matcher>','exec'),ns)
        expected='ТЕСТЕНКО ТЕСТ ТЕСТОВИЧ';text='ГРОМАДЯНИН(КА)\n'+expected+'\n01.01.1980 РОКУ НАРОДЖЕННЯ'
        for other in [expected.replace('ТЕСТОВИЧ','ІНШОВИЧ'),expected.replace('ТЕСТЕНКО','ТЕСТЕНКА'),expected.replace('ТЕСТ ','ТЕСТІ '),expected.replace('Е','E',1),'']:
            self.assertFalse(ns['analyze_mvs_extract'](text,other,'')['person_matches_manager'])
        self.assertTrue(ns['analyze_mvs_extract'](text,expected,'')['person_matches_manager'])
if __name__=='__main__':unittest.main(verbosity=2)
