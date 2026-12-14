"""PDF layouts and source-to-export checks on copies of the two workspaces."""
import io
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from urllib.parse import quote

import pymupdf
from openpyxl import load_workbook

from app import create_app
from services.database import ROOT
from services.document_export import DRAFT, SAMPLE
from services.pdf_service import extract

TRENDLINK = sorted(Path(os.environ.get('LOGISTICS_TRENDLINK_DIR',Path.home()/'Downloads')).glob('3-DRAFT*TRENDLINK*.pdf'))


class PDFExportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        folder = Path(cls.tmp.name)
        paths = []
        for name in ('jobs','demo'):
            paths.append(folder/(name+'.db'))
            backups = sorted((ROOT/'backups').glob(name+'-pre-pdf-export-*.db'))
            shutil.copyfile(backups[0] if backups else ROOT/(name+'.db'),paths[-1])
        cls.client = create_app(*paths).test_client()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def request(self,path,dataset='demo',status=200,method='GET',**kw):
        response = self.client.open(path+('&' if '?' in path else '?')+'dataset='+dataset,method=method,**kw)
        self.assertEqual(response.status_code,status,response.get_json(silent=True))
        return response

    def pdf(self,path,dataset='demo',landscape=False):
        response = self.request(path,dataset)
        self.assertEqual(response.mimetype,'application/pdf')
        self.assertIn('inline' if 'preview' in path else 'attachment',response.headers['Content-Disposition'])
        with pymupdf.open(stream=response.data,filetype='pdf') as document:
            self.assertGreater(len(document),0)
            fonts = {font[0] for page in document for font in page.get_fonts()}
            self.assertTrue(any(document.extract_font(x)[3] for x in fonts))
            texts = []
            for i,page in enumerate(document,1):
                size = (842,595) if landscape else (595,842)
                self.assertAlmostEqual(page.rect.width,size[0],delta=1)
                self.assertAlmostEqual(page.rect.height,size[1],delta=1)
                text = page.get_text()
                self.assertIn(f'Page {i}',text)
                if dataset=='demo':
                    self.assertIn(SAMPLE,text)
                else:
                    self.assertNotIn(SAMPLE,text)
                for block in page.get_text('blocks'):
                    self.assertTrue(page.rect.contains(pymupdf.Rect(block[:4])),block[:5])
                texts.append(text)
        return texts

    def test_a_six_templates_and_preview_print(self):
        paths = {
            'import-declaration':('DEMO-J0101','Import Declaration Draft'),
            'export-declaration':('DEMO-J0151','Export Declaration Draft'),
            'operations':('DEMO-J0101','Operations Job Order'),
            'sop':('DEMO-J0101','SOP Checklist Report'),
        }
        for kind,(job_id,title) in paths.items():
            with self.subTest(kind=kind):
                base = '/reports/jobs/'+job_id+'/'+kind
                pages = self.pdf(base)
                body = '\n'.join(pages)
                self.assertIn(title,body)
                self.assertIn(job_id,body)
                self.assertEqual(DRAFT in body,kind.endswith('declaration'))
                if kind=='operations':
                    self.assertIn('ใบสั่งงานฝ่ายปฏิบัติการ',body)
                if kind=='sop':
                    self.assertIn('รายงานขั้นตอน',body)
                if kind=='import-declaration':
                    self.assertIn('4,163.19',body)
                self.pdf(base+'?view=preview')
                printed = self.request(base+'?view=print').get_data(as_text=True)
                self.assertIn(title,printed)
                self.assertIn(SAMPLE,printed)
                self.assertIn('id="print-report"',printed)
        for scope,title in [('sales','Sales Report'),('transport','Transportation Report')]:
            pages = self.pdf('/reports/pdf?scope='+scope,landscape=True)
            self.assertGreater(len(pages),3)
            self.assertIn(title,pages[0])
            self.assertTrue(all('งาน / Job' in page for page in pages if 'รายการงาน / Jobs' in page))
        self.request('/reports/jobs/DEMO-J0151/import-declaration',status=400)
        self.request('/reports/jobs/DEMO-J0151/export-declaration','real',status=404)

    def test_b_selected_and_filtered_exports_beyond_one_list_page(self):
        base = '?scope=sales&service=Import&size=25&page=2'
        filtered = self.request('/reports/xlsx'+base)
        with io.BytesIO(filtered.data) as content:
            book = load_workbook(content,read_only=True)
            self.assertEqual(sum(1 for _ in book['Data'].values),51)
            book.close()
        selection = base+'&job=DEMO-J0101&job=DEMO-J0102&job=DEMO-J0102&job=DEMO-J0151'
        body = '\n'.join(self.pdf('/reports/pdf'+selection,landscape=True))
        csv = self.request('/reports/csv'+selection).data.decode('utf-8-sig')
        for output in (body,csv):
            self.assertIn('DEMO-J0101',output)
            self.assertIn('DEMO-J0102',output)
            self.assertNotIn('DEMO-J0151',output)
            self.assertNotIn('DEMO-J0103',output)
        self.assertIn('3 requested / 2 matching jobs',csv)

    @unittest.skipUnless(TRENDLINK,'Requires the local multi-page TRENDLINK draft')
    def test_c_real_upload_preview_save_and_generate(self):
        path = TRENDLINK[0]
        original = path.read_bytes()
        source,_,meta = extract(original)
        self.assertEqual((meta['pages'],len(source['items'])),(5,27))
        stage = self.request('/api/preview','real',method='POST',data={'file':(io.BytesIO(original),path.name)}).json
        url = '/api/imports/'+stage['token']
        options = {'sheet':'PDF','edits':{'1':{'day':source['customsDay']}}}
        review = self.request(url+'/preview','real',method='POST',json=options).json
        self.assertEqual(review['rows'][0]['data']['items'],source['items'])
        if review['duplicates']:
            options['choices']={'1':'update'}
            review = self.request(url+'/preview','real',method='POST',json=options).json
        result = self.request(url+'/commit','real',method='POST',json=options|{'digest':review['digest']}).json
        job_id = quote(result['job_ids'][0],safe='')
        saved = self.request('/api/jobs/'+job_id,'real').json
        self.assertEqual(saved['data']['tax'],source['tax'])
        self.assertEqual(saved['data']['items'],source['items'])
        original_link = '/api/documents/'+str(saved['documents'][0]['document_id'])
        self.assertEqual(self.request(original_link,'real').data,original)
        pages = self.pdf('/reports/jobs/'+job_id+'/import-declaration','real')
        item_pages = [page for page in pages if 'รายการสินค้า / Items' in page]
        self.assertGreater(len(item_pages),1)
        self.assertTrue(all(DRAFT in page and 'HS Code' in page for page in item_pages))
        total = '\n'.join(pages)
        for actual in (source['invoice'],source['declaration'],'292,723','3,802,802.71','PLASTIC HOOK','แผ่นรองเม้าส์'):
            self.assertIn(actual,total)
        self.assertEqual(len(re.findall(r'\b\d{4}\.\d{2}\.\d{2}\b', total)),27)


if __name__ == '__main__':
    unittest.main()

