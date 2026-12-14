import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from app import create_app


class InternationalWorkflowTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / 'jobs.db'
        with closing(sqlite3.connect(path)) as db, db:
            db.execute('CREATE TABLE jobs (id TEXT PRIMARY KEY, data TEXT NOT NULL)')
        self.client = create_app(path, path.with_name('unused-demo.db')).test_client()

    def create(self, service, **fields):
        response = self.client.post('/api/jobs', json={
            'service': service, 'customer': 'QA Customer', 'day': '2026-12-01', **fields,
        })
        self.assertEqual(response.status_code, 200, response.json)
        return response.json['id']

    def test_status_and_transport_link_guardrails(self):
        import_id = self.create('Import', invoice='IMP-1')
        export_id = self.create('Export', invoice='EXP-1')
        transport_id = self.create('Transport', invoice='TR-1')
        job = '/api/jobs/' + import_id
        endpoint = job + '/international'
        response = self.client.put(endpoint, json={
            'revision': 0, 'shipmentStatus': 'Arrived', 'customsStatus': 'Released',
            'linkedTransportId': transport_id,
        })
        self.assertEqual(response.status_code, 200, response.json)
        detail = self.client.get(job).json
        self.assertEqual(detail['linkedTransport']['id'], transport_id)
        self.assertEqual(detail['data']['customsStatus'], 'Released')
        self.assertEqual(detail['activity'][0]['action'], 'international_update')
        for fields, status in [
            ({'revision': 0, 'shipmentStatus': 'Booked'}, 409),
            ({'revision': 1, 'customsStatus': []}, 400),
            ({'revision': 1, 'linkedTransportId': export_id}, 409),
        ]:
            self.assertEqual(self.client.put(endpoint, json=fields).status_code, status)
        self.assertEqual(self.client.put('/api/jobs/' + transport_id + '/international',
                                        json={'revision': 0, 'shipmentStatus': 'Arrived'}).status_code, 409)
        self.assertEqual(self.client.delete('/api/jobs/' + transport_id).status_code, 200)
        self.assertTrue(self.client.get(job).json['linkedTransport']['archived'])
        self.assertEqual(self.client.put(endpoint, json={'revision': 1, 'linkedTransportId': ''}).status_code, 200)
        self.assertIsNone(self.client.get(job).json['linkedTransport'])
        self.assertEqual(self.client.delete(job).status_code, 200)
        self.assertEqual(self.client.put(endpoint, json={'revision': 3, 'customsStatus': 'Released'}).status_code, 409)

    def test_filtered_dashboard_reports_and_shared_workflows(self):
        job_id = self.create('Export', shipment='SHIP-EXP', invoice='EXP-2', declaration='DEC-2',
                             items=[{'hsCode': '090121', 'quantity': 5, 'weight': 20}],
                             packages=5, weight=20, netWeight=19, tax=25, taxCurrency='THB')
        self.create('Import', invoice='IMP-2')
        job = '/api/jobs/' + job_id
        self.assertEqual(self.client.put(job + '/international', json={
            'revision': 0, 'shipmentStatus': 'Departed', 'customsStatus': 'Submitted',
        }).status_code, 200)
        query = '?scope=international&service=Export&shipmentStatus=Departed&customsStatus=Submitted&hs=090121'
        rows = self.client.get('/api/jobs' + query).json
        self.assertEqual([row['id'] for row in rows['rows']], [job_id])
        stats = self.client.get('/api/summary' + query + '&group=customsStatus').json
        self.assertEqual((stats['exports'], stats['weight'], stats['customs'][0]['tax']), (1, 20, 25))
        self.assertEqual(stats['trade_states']['customsStatus'], [{'state': 'Submitted', 'total': 1}])
        self.assertEqual(stats['grouping']['records'][0]['label'], 'Submitted')
        for output in ('csv', 'xlsx', 'pdf', 'print'):
            with self.client.get('/reports/' + output + query) as response:
                self.assertEqual(response.status_code, 200, response.data[:200])
                if output == 'csv':
                    self.assertIn(b'090121', response.data)
                    self.assertIn(b'Submitted', response.data)
        self.assertEqual(self.client.get('/api/jobs?scope=sales&invoice=EXP-2').json['total'], 1)
        self.assertIn('DEC-2', self.client.get(job + '/operations?language=en').json['message'])
        self.assertEqual(len(self.client.get(job + '/sop').json['tasks']), 9)
