import io
import sqlite3
import tempfile
import unittest
from pathlib import Path

from app import create_app


class TransportWorkflowTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / 'jobs.db'
        with sqlite3.connect(path) as db:
            db.execute('CREATE TABLE jobs (id TEXT PRIMARY KEY, data TEXT NOT NULL)')
        self.client = create_app(path, path.with_name('unused-demo.db')).test_client()

    def new_job(self, **changes):
        data = dict(service='Transport', customer='Transport test', day='2026-12-01',
                    amount=10000, **changes)
        response = self.client.post('/api/jobs', json=data)
        self.assertEqual(response.status_code, 200, response.json)
        return '/api/jobs/' + response.json['id']

    def test_plan_status_activity_and_operations(self):
        url = self.new_job(invoice='INV-1', pickupDay='2026-12-02', deliveryDay='2026-12-03',
                           plate='TRUCK-1', carrier='Carrier', driver='Driver')
        data = dict(service='Transport', customer='Other job', day='2026-12-01',
                    pickupDay='2026-12-03', deliveryDay='2026-12-04', plate='truck-1')
        self.assertEqual(self.client.post('/api/jobs', json=data).status_code, 409)
        self.assertEqual(self.client.post('/api/jobs', json=data | dict(
            plate='', carrier='Carrier', driver='Driver')).status_code, 409)
        self.assertEqual(self.client.post('/api/jobs', json=data | dict(deliveryDay='2026-12-02')).status_code, 400)
        reference = self.client.get('/api/jobs?scope=transport&plan_day=2026-12-03&transportStatus=Pending').json
        self.assertEqual(reference['total'], 1)
        result = self.client.put(url + '/operations', json=dict(owner='Dispatcher', revision=0))
        self.assertEqual(result.status_code, 200, result.json)
        operation = self.client.get(url + '/operations').json
        self.assertIn('Dispatcher', operation['message'])
        self.assertIsNone(operation['sent'])
        self.assertEqual(self.client.post(url + '/operations', json=dict(language='th', message=operation['message'])).status_code, 200)
        for revision, state in enumerate(('Confirmed', 'Assigned', 'Scheduled', 'Picked Up', 'In Transit',
                                          'Delivered', 'Awaiting Documents', 'Completed'), 1):
            actual = {'Picked Up': '2026-12-02', 'Delivered': '2026-12-03'}.get(state)
            result = self.client.put(url + '/transport', json=dict(
                status=state, revision=revision, actor='Dispatcher', note='Workflow test', actual=actual))
            self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(self.client.put(url + '/transport', json=dict(
            status='Cancelled', revision=0, actor='Dispatcher')).status_code, 409)
        job = self.client.get(url).json
        self.assertEqual(job['data']['pickedUpDay'], '2026-12-02')
        self.assertEqual(job['data']['deliveredDay'], '2026-12-03')
        self.assertEqual(job['activity'][0]['detail']['to'], 'Completed')
        self.assertEqual(job['activity'][0]['detail']['actor'], 'Dispatcher')
        self.assertEqual(self.client.post('/api/jobs', json=data).status_code, 200)

    def test_master_pod_and_sop(self):
        for kind, field in [('carriers','carrier'), ('vehicles','plate'), ('drivers','driver'), ('routes','route')]:
            endpoint = '/api/transport/master/' + kind
            self.assertEqual(self.client.put(endpoint,json={field:'Test'}).status_code, 200)
            self.assertEqual(self.client.put(endpoint,json={field:'test','status':'Active'}).status_code, 200)
            rows = self.client.get('/api/transport/master?kind='+kind).json
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]['status'], 'Active')
        self.assertEqual(self.client.get('/api/transport/master?kind=invalid').status_code, 400)
        url = self.new_job()
        result = self.client.put(url, data=dict(job='{"revision":0}', POD=(io.BytesIO(b'%PDF-1.4'), 'pod.pdf')))
        self.assertEqual(result.status_code, 200, result.json)
        document = self.client.get(url).json['documents'][0]
        self.assertEqual(document['category'], 'POD')
        self.assertEqual(self.client.get('/api/documents/'+str(document['document_id'])).data, b'%PDF-1.4')
        response = self.client.put(url+'/sop/1',json=dict(service='Transport',status='Completed',
            owner='Dispatcher',task_date='2026-12-03',note='Verified',document_id=document['document_id']))
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(self.client.get(url+'/sop').json['done'], 1)

    def test_invoice_kpi_consistent_across_filters_and_exports(self):
        first = self.new_job(invoice='BILL-1', delivery='D1', carrier='X', due='2026-12-03', penalty=25)
        self.new_job(invoice='BILL-1', delivery='D2', carrier='Y', returned='2026-12-04')
        base='/api/summary?scope=transport&carrier=X&charts=1'
        before=self.client.get(base+'&reference=2026-12-03').json
        after=self.client.get(base+'&reference=2026-12-04').json
        self.assertEqual((before['waiting'],after['late'],after['bills'],after['rate']),(1,1,1,0))
        self.assertEqual(after['penalty'],25)
        self.assertIsNone(after['revenue'])
        self.assertEqual(after['charts']['carrier_kpi'][0]['value'],0)
        self.assertEqual(self.client.get(first+'?reference=2026-12-04').json['bill']['delay'],1)
        for format in ('csv','xlsx','pdf','print'):
            response=self.client.get('/reports/'+format+'?scope=transport&carrier=X&reference=2026-12-04')
            self.assertEqual(response.status_code,200,response.data[:500])

