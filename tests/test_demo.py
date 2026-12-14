"""Regression tests that use temporary copies of both workspaces."""
import io
import json
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from openpyxl import load_workbook

from app import create_app
from services.database import ROOT, fingerprint
from services.demo_seed import DEMO_FILES, seed


class DemoWorkspaceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        folder = Path(cls.tmp.name)
        cls.real = folder/'test-real.db'
        cls.demo = folder/'test-demo.db'
        cls.files = folder/'fixtures'
        # The pre-demo backup includes the verified V2 schema.
        backups = sorted((ROOT/'backups').glob('jobs-pre-demo-*.db'))
        shutil.copyfile(backups[0] if backups else ROOT/'jobs.db', cls.real)
        shutil.copytree(DEMO_FILES, cls.files)
        shutil.copyfile(cls.files/'Sales_Orders.xlsx', cls.files/'Sales_Orders (1).xlsx')
        pdf = cls.files/'Import_DEMO-J0101_SAMPLE.pdf'
        shutil.copyfile(pdf, pdf.with_stem(pdf.stem+' (1)'))
        cls.first = seed(cls.files,cls.demo,cls.real)
        cls.app = create_app(cls.real,cls.demo)
        cls.client = cls.app.test_client()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def request(self, path, dataset='demo', status=200, method='GET', **args):
        suffix = '&' if '?' in path else '?'
        response = self.client.open(path+suffix+'dataset='+dataset,method=method,**args)
        self.assertEqual(response.status_code,status,response.get_json(silent=True))
        return response

    def test_a_seed_counts_switch_and_pdf(self):
        self.assertEqual((self.first['before'],self.first['new_jobs'],self.first['after']),(0,200,200))
        self.assertEqual(self.first['master'],{'Customers':25,'Carriers':10,'Vehicles':30,'Employees':12,'Service_Rates':30})
        self.assertEqual((self.first['pdfs'],self.first['sop']),(4,1800))
        real = self.request('/api/summary?scope=dashboard','real').json
        demo = self.request('/api/summary?scope=dashboard&charts=1&reference=2026-12-14').json
        self.assertEqual((real['documents'],real['shipments']),(18814,1951))
        self.assertEqual((demo['documents'],demo['shipments'],demo['transport'],demo['imports'],demo['exports']),(200,200,100,50,50))
        self.assertEqual((demo['open'],demo['completed_jobs']),(85,115))
        self.assertEqual((demo['bills'],demo['on_time'],demo['late'],demo['overdue'],demo['rate']),(100,18,34,48,34.62))
        self.assertEqual(sum(bar['value'] for bar in demo['charts']['bills']),100)
        self.assertEqual(demo['demo_master'],self.first['master'])
        self.assertIn('Demo Mode',self.request('/').get_data(as_text=True))
        self.assertNotIn('Demo Mode',self.request('/','real').get_data(as_text=True))
        job = self.request('/api/jobs/DEMO-J0101').json
        self.request('/api/jobs/DEMO-J0101','real',status=404)
        content = self.request('/api/documents/'+str(job['documents'][0]['document_id'])).data
        self.assertEqual(content,(self.files/'Import_DEMO-J0101_SAMPLE.pdf').read_bytes())
        self.request('/api/documents/'+str(job['documents'][0]['document_id']),'real',status=404)
        report = self.request('/reports/csv?scope=transport&reference=2026-12-14').data.decode('utf-8-sig')
        self.assertIn('Data source,Demo Mode',report)
        self.assertIn('Distinct transport invoices,100',report)
        filtered = self.request('/api/jobs?scope=international&mode=Sea').json
        self.assertTrue(filtered['total'])
        self.assertTrue(all(row['mode']=='Sea' for row in filtered['rows']))
        self.request('/api/summary','invalid',status=400)
        with closing(sqlite3.connect(self.real)) as db:
            self.assertEqual(fingerprint(db)['rows'],18814)
        with self.assertRaises(ValueError):
            seed(self.files,self.real,self.real)

    def test_b_edit_operation_sop_import_and_repeat_seed(self):
        job = self.request('/api/jobs/DEMO-J0001').json
        self.request('/api/jobs/DEMO-J0001',method='PUT',json={'revision':job['revision'],'note':'Preserve this edit'})
        operations = self.request('/api/jobs/DEMO-J0001/operations?language=en').json
        self.assertIn('DEMO-J0001',operations['message'])
        self.assertIn('DEMO-DO0001',operations['message'])
        self.assertIsNotNone(operations['handover']['owner'])
        self.request('/api/jobs/DEMO-J0001/operations',method='POST',json={'language':'en','message':operations['message']})
        self.assertIsNotNone(self.request('/api/jobs/DEMO-J0001/operations').json['sent'])
        self.request('/api/jobs/DEMO-J0001/sop/1',method='PUT',json={'service':'Transport','status':'Pending','owner':'Test owner'})
        sop = self.request('/api/jobs/DEMO-J0001/sop').json
        self.assertEqual(sop['tasks'][0]['owner'],'Test owner')
        self.assertEqual(sop['progress'],round(100*sop['done']/sop['related']))
        manual = self.request('/api/jobs',method='POST',json={'service':'Transport','customer':'Added manually',
                              'day':'2026-12-01','invoice':'SANDBOX-A','shipment':'SANDBOX-S'}).json['id']
        self.request('/api/jobs/'+manual,'real',status=404)
        csv = b'Invoice Number,Customer,Job Date,Job Type\nSANDBOX-B,Added by CSV,2026-12-01,Export\n'
        stage = self.request('/api/preview',method='POST',data={'file':(io.BytesIO(csv),'extra.csv')}).json
        path='/api/imports/'+stage['token']
        self.request(path+'/preview','real',status=404,method='POST',json={'sheet':'CSV'})
        preview = self.request(path+'/preview',method='POST',json={'sheet':'CSV'}).json
        self.request(path+'/commit',method='POST',json={'sheet':'CSV','digest':preview['digest']})
        self.request('/api/preview',method='POST',status=409,data={'file':(io.BytesIO(csv),'extra (1).csv')})
        order = self.files/'Sales_Orders (1).xlsx'
        self.request('/api/preview',method='POST',status=409,data={'file':(io.BytesIO(order.read_bytes()),order.name)})
        self.request('/api/preview','real',method='POST',status=400,data={'file':(io.BytesIO(order.read_bytes()),'renamed.xlsx')})
        self.request('/api/jobs','real',method='POST',status=403,json={'service':'Import','customer':'Demo Customer',
                     'day':'2026-12-01','invoice':'DEMO-INV0001'})
        # A re-saved workbook with a new name still carries the row-level demo marker.
        book = load_workbook(order)
        copy = io.BytesIO()
        book.properties.title = 'Re-saved demo'
        book.save(copy)
        book.close()
        copy.seek(0)
        stage = self.request('/api/preview','real',method='POST',data={'file':(copy,'renamed.xlsx')}).json
        preview = self.request('/api/imports/'+stage['token']+'/preview','real',method='POST',json={'sheet':stage['sheet']}).json
        self.assertEqual((preview['inserted'],preview['invalid']),(0,200))
        repeat = seed(self.files,self.demo,self.real,use_json=True)
        self.assertEqual((repeat['after'],repeat['new_jobs'],repeat['source']),(202,0,'demo_jobs.json'))
        self.assertEqual(self.request('/api/jobs/DEMO-J0001').json['data']['note'],'Preserve this edit')
        self.assertEqual(self.request('/api/jobs/DEMO-J0001/sop').json['tasks'][0]['owner'],'Test owner')
        self.assertEqual(self.request('/api/jobs?invoice=SANDBOX-B','real').json['total'],0)
        self.assertEqual(self.request('/api/summary','real').json['documents'],18814)
        with closing(sqlite3.connect(self.demo)) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM sop_tasks').fetchone()[0],1800)
            self.assertEqual(db.execute('SELECT count(*) FROM job_documents').fetchone()[0],4)
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')

    def test_c_invoice_counts_once_and_conflicts_excluded(self):
        base = {'service':'Transport','customer':'KPI test','day':'2026-12-01','invoice':'RETURN-1',
                'due':'2026-12-04','returned':'2026-12-05'}
        for delivery in ('DO-1','DO-2'):
            self.request('/api/jobs',method='POST',json=base|{'delivery':delivery})
        self.request('/api/jobs',method='POST',json=base|{'invoice':'','delivery':'DO-3'})
        url='/api/summary?scope=transport&customer=KPI+test&reference=2026-12-14'
        stats=self.request(url).json
        self.assertEqual((stats['documents'],stats['bills'],stats['late'],stats['unidentified_bill_rows']),(3,1,1,1))
        self.assertEqual(stats['rate'],0)
        self.request('/api/jobs',method='POST',json=base|{'due':'2026-12-07','delivery':'DO-4'})
        stats=self.request(url).json
        self.assertEqual((stats['documents'],stats['bills'],stats['late'],stats['missing'],stats['rate']),(4,1,0,1,None))


    def test_d_json_provisions_an_empty_demo_database(self):
        folder = Path(self.tmp.name)
        fallback = folder/'fallback-files'
        shutil.copytree(self.files,fallback,ignore=shutil.ignore_patterns('Sales_Orders*.xlsx'))
        result = seed(fallback,folder/'fallback-demo.db',self.real)
        self.assertEqual((result['source'],result['new_jobs'],result['sop'],result['pdfs']),('demo_jobs.json',200,1800,4))


if __name__ == '__main__':
    unittest.main()

