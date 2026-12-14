"""Exercise local customs samples using independent SQLite copies."""
import io
import os
import re
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import pymupdf

from app import create_app
from services.database import ROOT
from services.demo_seed import DEMO_FILES, seed
from services.pdf_service import extract

TRENDLINK_DIR = Path(os.environ.get('LOGISTICS_TRENDLINK_DIR',Path.home()/'Downloads'))
TRENDLINK = sorted(TRENDLINK_DIR.glob('*DRAFT*TRENDLINK*.pdf'))


class CustomsImportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        folder = Path(cls.temp.name)
        cls.real = folder/'real.db'
        cls.demo = folder/'demo.db'
        shutil.copyfile(ROOT/'backups'/'jobs-pre-demo-20261214-230121-854459.db', cls.real)
        fixtures = folder/'fixtures'
        shutil.copytree(DEMO_FILES, fixtures, ignore=shutil.ignore_patterns('*.pdf'))
        seed(fixtures,cls.demo,cls.real)
        cls.client = create_app(cls.real,cls.demo).test_client()

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def request(self, path, dataset, status=200, method='GET', **kwargs):
        glue = '&' if '?' in path else '?'
        response = self.client.open(path+glue+'dataset='+dataset,method=method,**kwargs)
        self.assertEqual(response.status_code,status,response.get_json(silent=True))
        return response

    def stage(self, path, dataset):
        result = self.request('/api/preview',dataset,method='POST',
                              data={'file':(io.BytesIO(path.read_bytes()),path.name)})
        return '/api/imports/'+result.json['token']

    def preview(self, base, dataset, **overrides):
        options = {'sheet':'PDF',**overrides}
        response = self.request(base+'/preview',dataset,method='POST',json=options).json
        return response, options|{'digest':response['digest']}

    def verify_saved(self, path, dataset, job_id, service, count):
        job_path = '/api/jobs/'+job_id
        payload = self.request(job_path,dataset).json
        self.assertEqual(len(payload['data']['items']),count)
        self.assertEqual(payload['data']['service'],service)
        document = payload['documents'][0]
        self.assertEqual(self.request('/api/documents/'+str(document['document_id']),dataset).data,path.read_bytes())
        self.assertIn(payload['data']['invoice'],self.request(job_path+'/operations',dataset).json['message'])
        db_file = self.real if dataset=='real' else self.demo
        with closing(sqlite3.connect(db_file)) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM sop_tasks WHERE job_id=? AND service=?',
                                        (job_id,service)).fetchone()[0],9)
        self.assertEqual(len(self.request(job_path+'/sop',dataset).json['tasks']),9)

    @unittest.skipUnless(len(TRENDLINK)>=2,'Place the two TRENDLINK drafts in LOGISTICS_TRENDLINK_DIR')
    def test_a_real_declarations_and_every_continuation(self):
        expected = {3:(10,22,283.0,718615.93,50303.0),5:(27,135,1238.0,3802802.71,292723.0)}
        for path in TRENDLINK:
            row,_,meta = extract(path.read_bytes())
            if meta['pages'] not in expected:
                continue
            with self.subTest(pages=meta['pages']):
                count, packages, weight, customs, tax = expected[meta['pages']]
                self.assertEqual(meta['profile'],'trendlink')
                self.assertFalse(meta['blocked'])
                self.assertEqual((row['service'],row['customer'],row['packages'],row['weight'],row['customsValue'],row['tax']),
                                 ('Import','TRENDLINK CORPORATION COMPANY LIMITED',packages,weight,customs,tax))
                self.assertIn(row['invoice'],path.name)
                self.assertRegex(row['declaration'],r'^DTCA\d+$')
                self.assertNotIn('day',row)
                self.assertEqual([item['itemNo'] for item in row['items']],list(map(str,range(1,count+1))))
                self.assertEqual(round(sum(item['value'] for item in row['items']),2),row['goodsValue'])
                self.assertEqual(round(sum(item['netWeight'] for item in row['items']),3),row['netWeight'])
                self.assertTrue(all(re.search(r'[\u0e00-\u0e7f]',item['description']) for item in row['items']))
                base = self.stage(path,'real')
                self.request(base+'/preview','demo',404,'POST',json={'sheet':'PDF'})
                before, _ = self.preview(base,'real')
                self.assertEqual(len(before['rows'][0]['data']['items']),count)
                item_edit = row['items'][0]|{'description':'Reviewed in preview'}
                _, options = self.preview(base,'real',edits={'1':{'day':row['customsDay'],'items':[item_edit,*row['items'][1:]]}})
                result = self.request(base+'/commit','real',method='POST',json=options).json
                job_id = result['job_ids'][0]
                self.verify_saved(path,'real',job_id,'Import',count)
                saved = self.request('/api/jobs/'+job_id,'real').json
                self.assertEqual(saved['data']['items'][0]['description'],'Reviewed in preview')
                self.request('/api/jobs/'+job_id,'demo',404)
                report = self.request('/reports/csv?scope=international&service=Import','real').data
                self.assertIn(row['invoice'].encode(),report)
        stats = self.request('/api/summary?scope=dashboard','real').json
        self.assertEqual((stats['documents'],stats['imports']),(18816,2))

    def test_b_demo_import_and_export_tables(self):
        for path in sorted(DEMO_FILES.glob('*.pdf')):
            with self.subTest(file=path.name):
                row,_,meta = extract(path.read_bytes())
                self.assertEqual(meta['profile'],'table')
                self.assertEqual((meta['pages'],len(row['items'])),(1,2))
                service = path.name.split('_')[0]
                self.assertEqual(row['service'],service)
                self.assertEqual(sum(item['packages'] for item in row['items']),row['packages'])
                self.assertEqual(sum(item['weight'] for item in row['items']),row['weight'])
                base = self.stage(path,'demo')
                preview,_ = self.preview(base,'demo')
                self.assertEqual(preview['duplicates'],1)
                _,options = self.preview(base,'demo',choices={'1':'update'})
                result = self.request(base+'/commit','demo',method='POST',json=options).json
                self.verify_saved(path,'demo',result['job_ids'][0],service,2)
        self.assertEqual(self.request('/api/summary?scope=dashboard','demo').json['documents'],200)

    @unittest.skipUnless(len(TRENDLINK)>=2,'Requires two local TRENDLINK drafts')
    def test_c_two_declarations_cannot_be_accidentally_committed_as_one(self):
        with pymupdf.open() as combined:
            for path in TRENDLINK[:2]:
                with pymupdf.open(path) as source:
                    combined.insert_pdf(source)
            data = combined.tobytes()
        response = self.request('/api/preview','real',method='POST',data={'file':(io.BytesIO(data),'two-declarations.pdf')})
        base = '/api/imports/'+response.json['token']
        review,options = self.preview(base,'real')
        self.assertTrue(review['pdf_details']['blocked'])
        self.assertEqual((review['inserted'],review['invalid']),(0,1))
        self.request(base+'/commit','real',400,'POST',json=options)


if __name__ == '__main__':
    unittest.main()

