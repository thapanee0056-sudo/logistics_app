import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from app import create_app


class OperationsLifecycleTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / 'jobs.db'
        with closing(sqlite3.connect(path)) as db, db:
            db.execute('CREATE TABLE jobs (id TEXT PRIMARY KEY, data TEXT NOT NULL)')
        self.client = create_app(path, path.with_name('unused-demo.db')).test_client()

    def test_receive_assign_verify_and_close_all_services(self):
        for service in ('Transport', 'Import', 'Export'):
            with self.subTest(service=service):
                created = self.client.post('/api/jobs', data={
                    'job': json.dumps({'service': service, 'customer': 'Lifecycle QA', 'day': '2026-12-01',
                                       'invoice': service+'-QA', 'receiveOperations': True, 'status': 'PENDING'}),
                    'SOP Evidence': (io.BytesIO(b'QA evidence'), service+'-evidence.csv'),
                })
                self.assertEqual(created.status_code, 200, created.json)
                url = '/api/jobs/'+created.json['id']
                operations = url+'/operations'
                sop = url+'/sop'
                received = self.client.get(operations).json
                self.assertEqual(received['handover']['status'], 'Received')
                self.assertEqual(received['history'][0]['action'], 'operations_received')
                self.assertEqual(received['checklist']['related'], 9)
                if service == 'Transport':
                    csv = b'Invoice Number,Customer,Job Date,Job Type,Job Status\nTransport-QA,Lifecycle QA,2026-12-01,Transport,COMPLETED\n'
                    stage = self.client.post('/api/preview', data={'file':(io.BytesIO(csv),'managed-status.csv')})
                    self.assertEqual(stage.status_code, 200, stage.json)
                    preview = self.client.post('/api/imports/'+stage.json['token']+'/preview',
                                               json={'sheet':stage.json['sheet'],'duplicate':'update'})
                    self.assertEqual(preview.status_code, 200, preview.json)
                    self.assertEqual((preview.json['updated'],preview.json['invalid']),(0,1))
                    self.assertIn('SOP',preview.json['rows'][0]['error'])
                assignment = {'owner':'Dispatcher', 'due':'2026-12-10', 'priority':'High'}
                response = self.client.put(operations, json=dict(assignment,status='Assigned',revision=0))
                self.assertEqual(response.status_code, 200, response.json)
                response = self.client.put(operations, json=dict(assignment,status='In Progress',revision=1))
                self.assertEqual(response.status_code, 200, response.json)
                preview = self.client.get(operations+'?language=en').json
                self.assertIn('Dispatcher', preview['message'])
                self.assertIn('2026-12-10', preview['message'])
                sent = self.client.post(operations, json={'message':preview['message']+'\nQA edited', 'language':'en'})
                self.assertEqual(sent.status_code, 200, sent.json)
                close = dict(assignment,status='Completed',revision=2)
                self.assertEqual(self.client.put(operations, json=close).status_code, 409)
                self.assertEqual(self.client.put(url, json={'status':'COMPLETED','revision':2}).status_code, 409)
                if service == 'Transport':
                    self.assertEqual(self.client.put(url+'/transport', json={
                        'status':'Completed','actor':'Dispatcher','revision':2,
                    }).status_code, 409)
                checklist = self.client.get(sop).json
                evidence = checklist['documents'][0]['document_id']
                for task in checklist['tasks']:
                    response = self.client.put(sop+'/'+str(task['step']), json={
                        'service':service, 'status':'Not Applicable' if task['step']==2 else 'Completed',
                        'owner':'Dispatcher','task_date':'2026-12-09','note':'Reviewed','document_id':evidence,
                    })
                    self.assertEqual(response.status_code, 200, response.json)
                    if task['step'] == 2:
                        detail_progress = self.client.get(sop).json['progress']
                        listing = self.client.get('/api/jobs?scope=operations&service='+service).json
                        self.assertEqual(detail_progress, 13)
                        self.assertEqual(listing['rows'][0]['progress'], detail_progress)
                ready = self.client.get(sop).json
                self.assertEqual((ready['done'],ready['related'],ready['progress'],ready['ready']), (8,8,100,True))
                self.assertEqual(self.client.put(operations,json=close | {'revision':1}).status_code, 409)
                response = self.client.put(operations,json=close)
                self.assertEqual(response.status_code, 200, response.json)
                closed = self.client.get(operations).json
                self.assertEqual(closed['handover']['status'], 'Completed')
                self.assertEqual(closed['history'][0]['action'], 'operations_closed')
                self.assertTrue(closed['sent']['message'].endswith('QA edited'))
                shared = self.client.get(url).json['data']
                self.assertEqual(shared['status'], 'COMPLETED')
                if service == 'Transport':
                    self.assertEqual(shared['transportStatus'], 'Completed')
                self.assertEqual(self.client.put(sop+'/1',json={'service':service,'status':'Pending'}).status_code, 409)
                for kind in ('operations','sop'):
                    pdf = self.client.get('/reports/jobs/'+created.json['id']+'/'+kind+'?view=pdf')
                    self.assertEqual(pdf.status_code, 200, pdf.data[:300])
                    self.assertTrue(pdf.data.startswith(b'%PDF'))
                    pdf.close()

        query = '?scope=operations&operations_status=Completed'
        stats = self.client.get('/api/summary'+query).json
        self.assertEqual((stats['operations']['closed'],stats['sop']['done'],stats['sop']['applicable']), (3,24,24))
        dashboard = self.client.get('/api/summary?scope=dashboard').json
        self.assertEqual(dashboard['operations']['received'], 3)
        for output in ('csv','xlsx','pdf','print'):
            with self.client.get('/reports/'+output+query) as report:
                self.assertEqual(report.status_code, 200, report.data[:300])
