import io
import json
import os
import shutil
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path
from contextlib import closing
from urllib.parse import quote

import pymupdf
from openpyxl import Workbook, load_workbook

from app import create_app
from services.database import ROOT, connection, fingerprint, migrate


def url(job_id):
    return '/api/jobs/' + quote(job_id, safe='')


def xlsx(rows):
    book = Workbook()
    book.active.title = 'EEC-Master'
    for row in rows:
        book.active.append(row)
    book.active['A2'].number_format = '000000'
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def pdf(lines=()):
    with pymupdf.open() as document:
        page = document.new_page()
        if lines:
            page.insert_text((60,70),'\n'.join(lines))
        return document.tobytes()


class WorkspaceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        backups = sorted((ROOT / 'backups').glob('jobs-pre-v2-*.db'))
        cls.original = Path(os.environ.get('LOGISTICS_TEST_SOURCE',backups[0] if backups else ROOT/'jobs.db'))
        cls.temp = tempfile.TemporaryDirectory()
        cls.db_path = Path(cls.temp.name) / 'acceptance.db'
        shutil.copyfile(cls.original, cls.db_path)
        cls.app = create_app(cls.db_path)
        cls.app.testing = True
        cls.client = cls.app.test_client()

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def body(self, response, expected=200):
        self.assertEqual(response.status_code,expected,response.get_data(as_text=True)[:1500] if response.is_json else '')
        return response.get_json()

    def stage(self, name, content):
        return self.body(self.client.post('/api/preview', data={'file':(io.BytesIO(content),name)}))

    def preview(self, stage, **overrides):
        options={'sheet':stage['sheet'], **overrides}
        base='/api/imports/'+stage['token']
        data=self.body(self.client.post(base+'/preview',json=options))
        return base,options,data

    def test_01_migration_and_read_views(self):
        with closing(sqlite3.connect(self.original.as_uri()+'?mode=ro',uri=True)) as source:
            before=fingerprint(source)
        with connection(self.db_path) as current:
            self.assertEqual(before,fingerprint(current))
            self.assertEqual(current.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertIsNone(current.execute('PRAGMA foreign_key_check').fetchone())
        self.assertIsNone(migrate(self.db_path))
        stats=self.body(self.client.get('/api/summary?scope=dashboard&charts=1'))
        for key,value in {'documents':18814,'shipments':1951,'transport':18732,'imports':0,'exports':0,'unclassified':82}.items():
            self.assertEqual(stats[key],value)
        self.assertIsNone(stats['revenue'])
        self.assertIsNone(stats['cost'])
        self.assertGreater(stats['kpi_mismatch'],0)
        history=self.body(self.client.get('/api/summary?scope=transport&reference=2023-09-30'))
        self.assertEqual(history['on_time']+history['late'],0)
        self.assertGreater(history['waiting'],0)
        page=self.body(self.client.get('/api/jobs?scope=transport&size=50&page=2&sort=shipment&dir=asc'))
        self.assertEqual((page['page'],len(page['rows']),page['total']),(2,50,18732))
        ship=next(row['shipment'] for row in self.body(self.client.get('/api/jobs?scope=transport&sort=day'))['rows'] if row['shipment'])
        filtered=self.body(self.client.get('/api/jobs',query_string={'shipment':ship,'q':ship}))
        self.assertGreater(filtered['total'],0)
        self.assertTrue(all(row['shipment']==ship for row in filtered['rows']))
        self.assertIn(b'Logistics Workspace',self.client.get('/').data)
        self.assertEqual(self.body(self.client.get('/api/jobs?scope=international&service=Export'))['total'],0)

    def test_02_manual_edit_operations_sop_archive_and_documents(self):
        content=pdf(['INVOICE'])
        job={'service':'Transport','jobCode':'TEST-01','shipment':'TEST-SHIP-01','invoice':'TEST-INV-01',
             'customer':'Test Customer','day':'2025-06-01','delivery':'TEST-DO-01','due':'2025-06-03',
             'returned':'2025-06-05','price':'4500','cost':'3000','note':'Verify address',
             'items':[{'itemNo':'0001','description':'Box','quantity':3,'unitPrice':5}]}
        result=self.body(self.client.post('/api/jobs',data={'job':json.dumps(job),'Invoice':(io.BytesIO(content),'scan.pdf')}))
        path=url(result['id'])
        saved=self.body(self.client.get(path))
        self.assertEqual(saved['data']['items'][0]['value'],15)
        self.assertEqual(saved['data']['items'][0]['itemNo'],'0001')
        self.assertEqual(self.client.get('/api/documents/'+str(saved['documents'][0]['document_id'])).data,content)
        with zipfile.ZipFile(io.BytesIO(self.client.get(path+'/documents').data)) as archive:
            self.assertEqual(len(archive.namelist()),1)
        self.body(self.client.post('/api/jobs',json=job),409)
        self.body(self.client.put(path,json={'revision':0,'price':5000}))
        self.body(self.client.put(path,json={'revision':0,'price':9999}),409)
        metrics=self.body(self.client.get('/api/summary?scope=transport&shipment=TEST-SHIP-01&reference=2025-06-04'))
        self.assertEqual((metrics['overdue'],metrics['late'],metrics['profit']),(1,0,2000))
        metrics=self.body(self.client.get('/api/summary?scope=transport&shipment=TEST-SHIP-01&reference=2025-06-06'))
        self.assertEqual((metrics['overdue'],metrics['late'],metrics['rate']),(0,1,0))
        ops=self.body(self.client.get(path+'/operations?language=en'))
        self.assertIn('TRANSPORT JOB',ops['message'])
        self.assertNotIn('3000',ops['message'])
        self.assertIsNone(ops['sent'])
        self.body(self.client.post(path+'/operations',json={'language':'en','message':ops['message']}))
        sop=self.body(self.client.get(path+'/sop'))
        self.assertEqual((len(sop['tasks']),sop['progress']),(9,0))
        for step,status in ((1,'Completed'),(2,'Not Applicable')):
            self.body(self.client.put(path+f'/sop/{step}',json={'service':'Transport','status':status,
                      'owner':'Tester','task_date':'2025-06-05','note':'Reviewed','document_id':saved['documents'][0]['document_id']}))
        self.assertEqual(self.body(self.client.get(path+'/sop'))['progress'],13)
        self.body(self.client.put('/api/sop/templates/Transport',json={'steps':['New template']}))
        self.assertEqual(len(self.body(self.client.get(path+'/sop'))['tasks']),9)
        restarted=create_app(self.db_path).test_client()
        self.assertIsNotNone(self.body(restarted.get(path+'/operations'))['sent'])
        self.assertEqual(self.body(restarted.get(path+'/sop'))['done'],1)
        self.body(self.client.delete(path))
        self.assertEqual(self.body(restarted.get('/api/jobs?shipment=TEST-SHIP-01'))['total'],0)
        self.assertTrue(self.body(restarted.get(path))['archived'])
        self.body(self.client.post(path+'/restore'))
        self.assertFalse(self.body(self.client.get(path))['archived'])

    def test_03_excel_pdf_csv_preview_commit_and_reports(self):
        sheet=[['Shipment','Invoice Number','Customer','Job Date','Job Type','Item No.','HS Code','Product Description'],
               [42,'TEST-XLS-01','Test Customer','2025-09-13','Import','01','001101','Part A'],
               ['000042','TEST-XLS-01','Test Customer','2025-09-13','Import','02','001102','Part B'],
               ['000042','TEST-XLS-01','Test Customer','2025-09-13','Import','02','001102','Part B'],
               ['','TEST-XLS-BAD','Test Customer','invalid','Import','','','']]
        content=xlsx(sheet)
        stage=self.stage('rows.xlsx',content)
        base, opts, result=self.preview(stage)
        self.assertEqual(result['rows'][0]['data']['shipment'],'000042')
        self.assertEqual((result['inserted'],result['grouped'],result['duplicates'],result['invalid']),(1,1,1,1))
        self.body(self.client.post(base+'/commit',json={**opts,'digest':'stale'}),409)
        saved_job = self.body(self.client.post(base+'/commit',json={**opts,'digest':result['digest']}))['job_ids'][0]
        self.body(self.client.post('/api/preview',data={'file':(io.BytesIO(content),'renamed.xlsx')}),409)
        saved=self.body(self.client.get('/api/jobs?hs=001102&scope=international'))['rows'][0]
        self.assertEqual(saved['id'],saved_job)
        self.assertEqual(len(self.body(self.client.get(url(saved['id'])))['data']['items']),2)
        changed=[sheet[0],[42,'TEST-XLS-01','Updated Customer','2025-09-13','Import','02','001102','Updated B']]
        base,opts,result=self.preview(self.stage('updated.xlsx',xlsx(changed)),choices={'2':'update'})
        self.assertEqual(result['updated'],1)
        self.body(self.client.post(base+'/commit',json={**opts,'digest':result['digest']}))
        updated=self.body(self.client.get(url(saved['id'])))['data']
        self.assertEqual(updated['customer'],'Updated Customer')
        self.assertEqual(updated['items'][1]['description'],'Updated B')
        content=pdf(['Import Customs Declaration','Invoice No: TEST-PDF-001','Declaration No: DTCA12345678',
                     'Importer: TRENDLINK CORPORATION COMPANY LIMITED','Gross Weight: 120 kg','VAT: 75 THB',
                     'Tax Currency: THB','HS Code: 440011','Product Description: Part C'])
        base,opts,result=self.preview(self.stage('declaration.pdf',content))
        parsed=result['rows'][0]['data']
        self.assertEqual((parsed['service'],parsed['invoice'],parsed['weight']),('Import','TEST-PDF-001',120))
        self.assertNotIn('etd',parsed)
        base,opts,result=self.preview(self.stage('corrected.pdf',content),edits={'1':{'day':'2025-09-13','tax':75}})
        self.body(self.client.post(base+'/commit',json={**opts,'digest':result['digest']}))
        pdf_id=self.body(self.client.get('/api/jobs?invoice=TEST-PDF-001'))['rows'][0]['id']
        self.assertEqual(len(self.body(self.client.get(url(pdf_id)))['documents']),1)
        _,_,scanned=self.preview(self.stage('scanned.pdf',pdf()))
        self.assertTrue(scanned['scan'])
        self.assertEqual(scanned['inserted'],0)
        csvdata='Invoice Number,Customer,Job Date,Job Type\nTEST-CSV-001,Test Customer,2025-09-13,Export\n'.encode()
        base,opts,result=self.preview(self.stage('jobs.csv',csvdata))
        self.assertEqual(result['inserted'],1)
        self.body(self.client.post(base+'/commit',json={**opts,'digest':result['digest']}))
        stats=self.body(self.client.get('/api/summary?scope=international&from=2025-09-13&to=2025-09-13'))
        self.assertEqual((stats['imports'],stats['exports'],stats['customs'][0]['tax']),(2,1,75))
        for kind in ('csv','xlsx','pdf','print'):
            response=self.client.get('/reports/'+kind+'?scope=international&from=2025-09-13&to=2025-09-13')
            self.assertEqual(response.status_code,200)
            if kind=='xlsx':
                book=load_workbook(io.BytesIO(response.data),read_only=True)
                self.assertEqual(sum(1 for _ in book['Data'].values),4)
                book.close()
            if kind=='pdf':
                with pymupdf.open(stream=response.data,filetype='pdf') as rendered:
                    self.assertIn('TEST-CSV-001','\n'.join(page.get_text() for page in rendered))
        self.assertEqual(self.body(self.client.get('/api/imports'))['total'],4)

    def test_04_transport_export_includes_all_filtered_rows(self):
        query='scope=transport&from=2023-10-10&to=2023-10-10&reference=2023-10-10'
        rows=self.body(self.client.get('/api/jobs?'+query))['total']
        self.assertGreater(rows,25)
        response=self.client.get('/reports/xlsx?'+query)
        self.assertEqual(response.status_code,200)
        book=load_workbook(io.BytesIO(response.data),read_only=True)
        self.assertEqual(sum(1 for _ in book['Data'].values),rows+1)
        book.close()

    @unittest.skipUnless(os.environ.get('LOGISTICS_TEST_LARGE')=='1','Enable LOGISTICS_TEST_LARGE=1')
    def test_05_eec_full_volume(self):
        with closing(sqlite3.connect(self.original.as_uri()+'?mode=ro',uri=True)) as c:
            raw=[json.loads(row[0]) for row in c.execute('SELECT data FROM jobs')]
        columns=['Shipment','เลขที่ D/O','เลขที่บิล','ชื่อลูกค้า','วันที่ Inv.','Distribution Channel','สุทธิรวมภาษี']
        content=xlsx([columns,*([row.get(key,'') for key in columns] for row in raw)])
        stage=self.stage('EEC-Master-check.xlsx',content)
        _,_,result=self.preview(stage)
        self.assertEqual((result['total'],result['duplicates'],result['inserted'],result['invalid']),(18814,18814,0,0))


if __name__=='__main__':
    unittest.main()

