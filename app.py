import base64
import hashlib
import io
import json
import os
import sqlite3
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, g, jsonify, render_template, request, send_file
from werkzeug.utils import secure_filename
from werkzeug.exceptions import BadRequest, Conflict, Forbidden, HTTPException, NotFound, ServiceUnavailable

from services.database import ROOT, TEMPLATES, connection, encode, ensure_tasks, migrate
from services.declaration_form import TITLES, declaration_pdf, preview_pages
from services.document_export import job_document, make_pdf, rendered_sections, report_document
from services.demo_seed import DEMO_APPLICATION_ID, DEMO_PATH, canonical_name, different_database
from services.imports import analyze, demo_marker, stage
from services.jobs import (DATES, DOCUMENT_TYPES, FIELDS, GROUPS, NUMBERS, OPERATIONS_FIELDS,
                           OPERATIONS_PRIORITIES, OPERATIONS_STATES, TRADE_STATES, display_job,
                           iso_date, job_row, number, read_upload, store_document, validate, write_job)
from services.queries import KPI_LABELS, fetch_page, options, query, summary
from services.report_service import binary_report, details
from services.transport import MASTER_FIELDS, STATES, bill_edit, bill_rows, master, save_master

OPERATIONS = {
    'Transport': (
        [('shipment','Shipment'),('delivery','D/O'),('invoice','Invoice'),('route','Route'),('carrier','Carrier'),
         ('driver','Driver'),('plate','License Plate'),('origin','Pickup Location'),('destination','Delivery Location'),
         ('productType','Cargo'),('quantity','Quantity'),('weight','Weight (kg)'),
         ('pickupDay','Pickup Date'),('deliveryDay','Delivery Date'),('due','Bill Return Due Date'),
         ('documentTerms','Document Requirements'),('owner','Responsible Person')],
        ['ตรวจสอบรายละเอียดงาน','ประสานงานรถขนส่ง','ติดตามการจัดส่ง','ตรวจสอบการคืนเอกสาร'],
        ['Verify job details','Coordinate the carrier','Track delivery','Confirm document return']),
    'Import': (
        [('invoice','Invoice'),('declaration','Declaration Number'),('originCountry','Origin'),
         ('destinationCountry','Destination'),('mode','Transport Mode'),('incoterm','Incoterms'),
         ('hawb','HAWB / HBL'),('mawb','MAWB / MBL'),('flight','Flight / Vessel'),('eta','ETA'),
         ('packages','Packages'),('weight','Gross Weight (kg)'),('duty','Import Duty'),('vat','VAT'),
         ('tax','Total Tax'),('taxCurrency','Tax Currency')],
        ['ตรวจสอบเอกสารนำเข้า','ตรวจสอบ HS Code','ประสานงานพิธีการศุลกากร','ตรวจสอบสถานะภาษี','ประสานงานส่งมอบสินค้า'],
        ['Verify import documents','Verify HS codes','Coordinate customs clearance','Check tax status','Coordinate final delivery']),
    'Export': (
        [('invoice','Invoice'),('declaration','Declaration Number'),('originCountry','Origin'),
         ('destinationCountry','Destination'),('mode','Transport Mode'),('incoterm','Incoterms'),
         ('booking','Booking Reference'),('flight','Flight / Vessel'),('etd','ETD'),('eta','ETA'),
         ('cargo','Cargo Details'),('packages','Packages'),('weight','Gross Weight (kg)')],
        ['ตรวจสอบ Booking','ตรวจสอบเอกสารส่งออก','ประสานงานขนส่ง','ติดตามสถานะส่งออก'],
        ['Confirm booking','Verify export documents','Coordinate transport','Track the export']),
    'Unclassified': (
        [('shipment','Shipment'),('delivery','D/O'),('invoice','Invoice'),('owner','Responsible Person')],
        ['ตรวจสอบข้อมูลและยืนยันประเภทงาน'],['Verify job information and confirm the service type']),
}
TASK_STATES = ('Pending','In Progress','Completed','Not Applicable')


def operations_message(job, language):
    service = job.get('service','Unclassified')
    pairs, th, en = OPERATIONS.get(service, OPERATIONS['Unclassified'])
    thai = language == 'th'
    labels = {key: value for group in GROUPS.values() for key, value in group.items()}
    missing = 'ยังไม่ระบุ' if thai else 'Unspecified'
    items = job.get('items')
    cargo = ', '.join(str(item.get('description','')) for item in items if isinstance(item, dict)) if isinstance(items,list) else ''
    prepared = dict(job, cargo=cargo)
    if prepared.get('routeName'):
        prepared['route'] = ' / '.join(filter(None, (prepared.get('route'),prepared['routeName'])))
    if prepared.get('namedPlace') and prepared.get('incoterm'):
        prepared['incoterm'] += ' / ' + prepared['namedPlace']
    if prepared.get('packages') not in (None,'') and prepared.get('packageUnit'):
        prepared['packages'] = f"{prepared['packages']} {prepared['packageUnit']}"
    fields = [('jobCode','Job ID'),('customer','Customer'),*pairs,('note','Remarks')]
    if service in ('Import', 'Export'):
        for field, english, thai_label in (
                ('shipmentStatus', 'Shipment Status', 'สถานะการขนส่งระหว่างประเทศ'),
                ('customsStatus', 'Customs Status', 'สถานะพิธีการศุลกากร')):
            value = prepared.get(field)
            if isinstance(value, str) and value in TRADE_STATES[field]:
                fields.append((field, thai_label if thai else english))
                if thai:
                    prepared[field] = TRADE_STATES[field][value]
    title = 'ใบสั่งงานขนส่ง / Transport Job Order' if service == 'Transport' and thai else f'{service.upper()} JOB — OPERATIONS'
    if job.get('operations_owner'):
        if service != 'Transport':
            fields.append(('owner', 'Responsible Person'))
        prepared['owner'] = job['operations_owner']
    for field, label, thai_label in (
            ('operations_due', 'Operations Due Date', 'กำหนดเสร็จ Operations'),
            ('operations_priority', 'Operations Priority', 'ความสำคัญ Operations')):
        if job.get(field):
            fields.append((field, thai_label if thai else label))
    lines = [title,'']
    for key, english in fields:
        value = prepared.get(key)
        label = labels.get(key,english) if thai else english
        lines.append(f'{label}: {value if value is not None and value != "" else missing}')
    lines.extend(['','สิ่งที่ต้องดำเนินการ' if thai else 'Required Actions', *(f'- {step}' for step in (th if thai else en))])
    return '\n'.join(lines)


def create_app(database_path=None, demo_database_path=None):
    app = Flask(__name__)
    app.json.ensure_ascii = False
    path = Path(database_path or os.environ.get('LOGISTICS_DB', ROOT / 'jobs.db')).resolve()
    demo = Path(demo_database_path or DEMO_PATH).resolve()
    if not different_database(path, demo):
        raise RuntimeError('Real and demo databases must be separate files')
    with connection(path) as c:
        if c.execute('PRAGMA application_id').fetchone()[0] == DEMO_APPLICATION_ID:
            raise RuntimeError('Demo database cannot be configured as real data')
    app.config.update(MAX_CONTENT_LENGTH=60*1024*1024, DATABASE=path, DEMO_DATABASE=demo,
                      TRUSTED_HOSTS=['localhost','127.0.0.1','[::1]'])
    migration = migrate(path)
    if migration:
        app.logger.warning('Database migration %s', migration)

    def demo_available():
        if not demo.is_file():
            return False
        with connection(demo) as c:
            return (c.execute('PRAGMA application_id').fetchone()[0] == DEMO_APPLICATION_ID
                    and c.execute('PRAGMA user_version').fetchone()[0] == 2)

    transport_schema = (ROOT / 'migrations' / '003_transport.sql').read_text(encoding='utf-8')
    for database in (path, demo) if demo_available() else (path,):
        with connection(database) as c:
            c.execute(transport_schema)

    def db(write=False):
        if g.dataset == 'demo' and not demo_available():
            raise ServiceUnavailable('ยังไม่มีฐานข้อมูล Demo กรุณา Seed ชุดข้อมูลก่อน')
        return connection(demo if g.dataset == 'demo' else path, write=write)

    def demo_upload(name, content):
        if not demo_available():
            return False
        checksum = hashlib.sha256(content).hexdigest()
        with connection(demo) as c:
            return c.execute("""SELECT 1 FROM demo_seed_files
                WHERE checksum=? OR (canonical=? AND (?='demo' OR canonical LIKE '%_sample.pdf')) LIMIT 1""",
                (checksum, canonical_name(name), g.dataset)).fetchone() is not None

    def payload():
        data = request.get_json()
        if not isinstance(data, dict):
            raise BadRequest('ข้อมูลต้องเป็น JSON object')
        return data

    def docs(connection, job_id):
        return [dict(row) for row in connection.execute(
            'SELECT document_id,name,category,length(content) size,created_at FROM job_documents WHERE job_id=? ORDER BY document_id',
            (job_id,))]

    @app.before_request
    def local_origin():
        datasets = request.args.getlist('dataset')
        if len(datasets) > 1 or (datasets and datasets[0] not in ('real','demo')):
            raise BadRequest('โหมดข้อมูลไม่ถูกต้อง')
        g.dataset = datasets[0] if datasets else 'real'
        if request.method in {'POST','PUT','PATCH','DELETE'}:
            origin = request.headers.get('Origin')
            if ((origin and urlsplit(origin).netloc != request.host)
                    or request.headers.get('Sec-Fetch-Site') == 'cross-site'):
                raise Forbidden('คำขอมาจากภายนอกแอป')
        if request.path.startswith('/api/') and len(request.query_string)>8192:
            raise BadRequest('ตัวกรองยาวเกินกำหนด')

    @app.after_request
    def protect(response):
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['Content-Security-Policy'] = (
            "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        if request.endpoint=='export_job' and request.args.get('view') in ('paper','print'):
            response.headers['Content-Security-Policy'] += "; img-src 'self' data:"
        if request.path.startswith(('/api/','/reports/')):
            response.headers['Cache-Control'] = 'no-store'
        return response

    @app.errorhandler(HTTPException)
    def http_error(error):
        if request.path.startswith(('/api/','/reports/')):
            return jsonify(error=error.description), error.code
        return error

    @app.errorhandler(Exception)
    def unexpected(error):
        app.logger.exception('Request failed')
        if isinstance(error, sqlite3.OperationalError) and 'locked' in str(error).lower():
            return jsonify(error='ฐานข้อมูลกำลังทำงาน กรุณาลองใหม่'), 503
        return jsonify(error='เกิดข้อผิดพลาดในระบบ'), 500

    @app.get('/')
    def home():
        return render_template('index.html', dataset=g.dataset, demo_ready=demo_available())

    @app.get('/api/config')
    def config():
        return jsonify(groups=GROUPS, dates=sorted(DATES), numbers=sorted(NUMBERS),
                       documentTypes=DOCUMENT_TYPES, billLabels=KPI_LABELS, taskStates=TASK_STATES,
                       dataset=g.dataset, transportStates=STATES, transportMaster=MASTER_FIELDS,
                       tradeStates=TRADE_STATES, operationsStates=OPERATIONS_STATES,
                       operationsPriorities=OPERATIONS_PRIORITIES)

    @app.get('/api/transport/master')
    def transport_master():
        kind = request.args.get('kind')
        with db() as c:
            return jsonify(master(c, kind, g.dataset == 'demo') if kind else {
                name: master(c, name, g.dataset == 'demo') for name in MASTER_FIELDS})

    @app.put('/api/transport/master/<kind>')
    def update_transport_master(kind):
        with db(write=True) as c:
            save_master(c, kind, payload())
        return jsonify(ok=True)

    @app.get('/api/options')
    def filter_values():
        with db() as c:
            return jsonify(options(c))

    @app.get('/api/summary')
    def metrics():
        with db() as c:
            c.create_function('num',1,number,deterministic=True)
            stats = summary(c,request.args,charts=request.args.get('charts')=='1')
            if g.dataset == 'demo' and request.args.get('scope') == 'dashboard':
                stats['demo_master'] = dict(c.execute('SELECT collection,count(*) FROM demo_master GROUP BY collection'))
            return jsonify(stats)

    @app.get('/api/jobs')
    def jobs():
        with db() as c:
            c.create_function('num',1,number,deterministic=True)
            return jsonify(fetch_page(c,request.args))

    @app.get('/api/jobs/<path:job_id>')
    def job(job_id):
        with db() as c:
            row = job_row(c,job_id)
            data = display_job(row['data'],job_id)
            legacy = {key:value for key,value in json.loads(row['data']).items()
                      if key not in FIELDS | TRADE_STATES.keys() | OPERATIONS_FIELDS | {'id','service','items','checks','source',
                          'rawText','rawSource','source_items','linkedTransportId'}}
            events = [dict(event) for event in c.execute("""SELECT action,at,
                CASE WHEN action IN ('transport_status','transport_assignment','operations_received',
                    'operations_updated','operations_closed') THEN json(previous) END detail
                FROM job_activity WHERE job_id=? ORDER BY event_id DESC LIMIT 30""", (job_id,))]
            for event in events:
                if event['detail']:
                    event['detail'] = json.loads(event['detail'])
            linked_transport = None
            if data['service'] in ('Import', 'Export') and data.get('linkedTransportId'):
                linked = c.execute('SELECT id,data,archived FROM jobs WHERE id=?',
                                   (data['linkedTransportId'],)).fetchone()
                if linked:
                    transport = display_job(linked['data'], linked['id'])
                    if transport['service'] == 'Transport':
                        linked_transport = {'id': linked['id'], 'code': transport['jobCode'],
                                            'archived': bool(linked['archived'])}
            bill = None
            if data['service'] == 'Transport':
                c.create_function('num', 1, number, deterministic=True)
                cte, params = query({'scope': 'transport', 'archived': str(row['archived']),
                                     'reference': request.args.get('reference')}, (job_id,))
                result = dict(c.execute(cte + """SELECT transportStatus,bill_status,delay,overdue_days,
                    :reference AS reference FROM selected""", params).fetchone())
                data['transportStatus'] = result.pop('transportStatus')
                bill = result
                bill['edit'] = None if row['archived'] else bill_edit(bill_rows(c, job_id))
            return jsonify(data=data,legacy=legacy,revision=row['revision'],archived=bool(row['archived']),
                           documents=docs(c,job_id),activity=events,bill=bill,linkedTransport=linked_transport)

    @app.put('/api/jobs/<path:job_id>/international')
    def update_international(job_id):
        data = payload()
        changes = {}
        for field, states in TRADE_STATES.items():
            if field in data:
                value = data[field]
                if not isinstance(value, str) or (value and value not in states):
                    raise BadRequest('สถานะงานนำเข้า–ส่งออกไม่ถูกต้อง')
                changes[field] = value
        if 'linkedTransportId' in data:
            value = data['linkedTransportId']
            if not isinstance(value, str) or len(value) > 200:
                raise BadRequest('รหัสงานขนส่งไม่ถูกต้อง')
            changes['linkedTransportId'] = value.strip()
        if not changes:
            raise BadRequest('กรุณาระบุข้อมูลที่ต้องการบันทึก')
        with db(write=True) as c:
            row = job_row(c, job_id)
            job = display_job(row['data'], job_id)
            if job['service'] not in ('Import', 'Export'):
                raise Conflict('บันทึกสถานะได้เฉพาะงานนำเข้าและส่งออก')
            transport_id = changes.get('linkedTransportId')
            if transport_id and transport_id != job.get('linkedTransportId'):
                linked = job_row(c, transport_id)
                if linked['archived'] or display_job(linked['data'], transport_id)['service'] != 'Transport':
                    raise Conflict('กรุณาเลือกงานขนส่งที่ใช้งานอยู่')
            write_job(c, changes, job_id, data.get('revision'), action='international_update')
        return jsonify(ok=True)

    @app.put('/api/jobs/<path:job_id>/transport/bill')
    def update_transport_bill(job_id):
        data = payload()
        changes = validate({field: data[field] for field in ('due', 'returned') if field in data}, strict=False)
        if not changes:
            raise BadRequest('กรุณาระบุวันกำหนดคืนบิลหรือวันที่รับบิล')
        with db(write=True) as c:
            row = job_row(c, job_id)
            if row['archived'] or display_job(row['data'], job_id)['service'] != 'Transport':
                raise Conflict('บันทึกคืนบิลได้เฉพาะงานขนส่งที่ใช้งานอยู่')
            rows = bill_rows(c, job_id)
            edit = bill_edit(rows)
            if not edit:
                raise BadRequest('กรุณาบันทึกเลข Invoice ก่อน')
            if data.get('version') != edit['version']:
                raise Conflict('ข้อมูลบิลเปลี่ยนแปลงแล้ว กรุณาเปิดข้อมูลล่าสุด')
            updated = 0
            for entry in rows:
                if any((entry[field] or '') != value for field, value in changes.items()):
                    write_job(c, changes, entry['id'], entry['revision'], action='transport_bill')
                    updated += 1
        return jsonify(ok=True, updated=updated)

    @app.post('/api/jobs')
    @app.put('/api/jobs/<path:job_id>')
    def save_job(job_id=None):
        files = []
        if request.mimetype == 'multipart/form-data':
            try:
                input_data = json.loads(request.form.get('job','{}'))
            except ValueError as exc:
                raise BadRequest('ข้อมูลฟอร์มไม่ถูกต้อง') from exc
            for category in DOCUMENT_TYPES:
                for upload in request.files.getlist(category):
                    if upload.filename:
                        name, content = read_upload(upload)
                        files.append((name,category,content))
            if sum(bool(upload.filename) for _,upload in request.files.items(multi=True)) != len(files):
                raise BadRequest('หมวดเอกสารแนบไม่ถูกต้อง')
        else:
            input_data = payload()
        data = validate(input_data,strict=job_id is None)
        if g.dataset == 'real' and (demo_marker(input_data, data) or any(demo_upload(name,content) for name,_,content in files)):
            raise Forbidden('ข้อมูลตัวอย่างใช้ได้เฉพาะ Demo Data')
        if job_id and 'revision' not in input_data:
            raise BadRequest('กรุณาเปิดข้อมูลล่าสุดก่อนบันทึก')
        with db(write=True) as c:
            if job_id is None and data.get('service') == 'Transport':
                data['transportStatus'] = 'Pending'
            if input_data.get('receiveOperations') is True:
                previous = display_job(job_row(c, job_id)['data'], job_id) if job_id else {}
                if data.get('service', previous.get('service')) not in TEMPLATES:
                    raise BadRequest('กรุณาเลือกประเภทงานขนส่ง นำเข้า หรือส่งออก')
                if not previous.get('operations_received') and not previous.get('operations_closed_at'):
                    data.update(operations_received=True,
                                operations_status=previous.get('operations_status') or 'Received',
                                handover_date=previous.get('handover_date') or date.today().isoformat())
            job_id = write_job(c,data,job_id,input_data.get('revision'))
            if input_data.get('receiveOperations') is True:
                ensure_tasks(c, job_id, display_job(job_row(c, job_id)['data'], job_id)['service'])
                if data.get('operations_received'):
                    c.execute('INSERT INTO job_activity(job_id,action,previous) VALUES (?,?,?)',
                              (job_id,'operations_received',encode({'to':data['operations_status']})))
            for name,category,content in files:
                store_document(c,job_id,name,category,content)
            return jsonify(ok=True,id=job_id,revision=job_row(c,job_id)['revision'])

    @app.put('/api/jobs/<path:job_id>/transport')
    def update_transport(job_id):
        data = payload()
        state = data.get('status')
        actor, note = data.get('actor', ''), data.get('note', '')
        if (state not in STATES or not isinstance(actor, str) or not actor.strip() or len(actor) > 250
                or not isinstance(note, str) or len(note) > 2000):
            raise BadRequest('กรุณาระบุสถานะและชื่อผู้ดำเนินการ')
        with db(write=True) as c:
            row = job_row(c, job_id)
            job = display_job(row['data'], job_id)
            if job['service'] != 'Transport':
                raise Conflict('งานนี้ไม่ใช่งานขนส่ง')
            changes = {'transportStatus': state}
            if state == 'Picked Up' and data.get('actual'):
                changes.update(validate({'pickedUpDay': data['actual']}, strict=False))
            if state == 'Delivered' and data.get('actual'):
                changes.update(validate({'deliveredDay': data['actual']}, strict=False))
            write_job(c, changes, job_id, data.get('revision'), action='transport_status')
            c.execute('''UPDATE job_activity SET previous=? WHERE event_id=last_insert_rowid()''',
                      (encode({'from': job.get('transportStatus'), 'to': state,
                               'actor': actor.strip(), 'note': note.strip()}),))
        return jsonify(ok=True)

    @app.delete('/api/jobs/<path:job_id>')
    @app.post('/api/jobs/<path:job_id>/restore')
    def archive_job(job_id):
        archived = request.method == 'DELETE'
        with db(write=True) as c:
            row = job_row(c,job_id)
            if bool(row['archived']) != archived:
                c.execute('UPDATE jobs SET archived=?,revision=revision+1 WHERE id=?',(int(archived),job_id))
                c.execute('INSERT INTO job_activity(job_id,action) VALUES (?,?)',
                          (job_id,'archive' if archived else 'restore'))
        return jsonify(ok=True)

    @app.get('/api/documents/<int:document_id>')
    def download(document_id):
        with db() as c:
            row = c.execute('SELECT name,content FROM job_documents WHERE document_id=?',(document_id,)).fetchone()
            if row is None:
                raise NotFound('ไม่พบเอกสาร')
            return send_file(io.BytesIO(row['content']),mimetype='application/octet-stream',as_attachment=True,
                             download_name=row['name'])

    @app.get('/api/jobs/<path:job_id>/documents')
    def download_all(job_id):
        with db() as c:
            job_row(c,job_id)
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer,'w',zipfile.ZIP_DEFLATED) as archive:
                found = False
                for row in c.execute('SELECT document_id,name,content FROM job_documents WHERE job_id=?',(job_id,)):
                    archive.writestr(f'{row["document_id"]}-{row["name"]}',row['content'])
                    found = True
            if not found:
                raise NotFound('งานนี้ยังไม่มีเอกสารแนบ')
        buffer.seek(0)
        return send_file(buffer,mimetype='application/zip',as_attachment=True,download_name='job-documents.zip')

    @app.get('/api/jobs/<path:job_id>/operations')
    def operation(job_id):
        language = request.args.get('language','th')
        if language not in ('th','en'):
            raise BadRequest('ภาษาไม่ถูกต้อง')
        with db() as c:
            row = job_row(c,job_id)
            saved = c.execute('SELECT sent_at,message,language FROM job_operations WHERE job_id=?',(job_id,)).fetchone()
            data = display_job(row['data'],job_id)
            handover = ({'owner':data.get('operations_owner'), 'status':data.get('operations_status'),
                         'date':data.get('handover_date'), 'due':data.get('operations_due'),
                         'priority':data.get('operations_priority'), 'closed_at':data.get('operations_closed_at')}
                        if any(data.get(field) for field in OPERATIONS_FIELDS) else None)
            snapshot = sop_snapshot(c, job_id, data['service'])
            history = [dict(event) for event in c.execute("""SELECT action,at,
                CASE WHEN action IN ('operations_received','operations_updated','operations_closed','transport_assignment') THEN previous END detail
                FROM job_activity WHERE job_id=? AND action IN
                ('operations_received','operations_updated','operations_closed','operations_confirmed','transport_assignment')
                ORDER BY event_id DESC LIMIT 30""", (job_id,))]
            for event in history:
                if event['detail']:
                    event['detail'] = json.loads(event['detail'])
            return jsonify(message=operations_message(data,language), handover=handover,
                           sent=dict(saved) if saved else None, service=data['service'],
                           archived=bool(row['archived']), revision=row['revision'], history=history,
                           checklist={key: snapshot[key] for key in ('done','related','progress','ready')})

    @app.put('/api/jobs/<path:job_id>/operations')
    def assign_operation(job_id):
        data = payload()
        owner, status = data.get('owner', ''), data.get('status', 'Assigned')
        due, priority = data.get('due', ''), data.get('priority', '')
        if (not isinstance(owner, str) or len(owner) > 250 or status not in OPERATIONS_STATES
                or not isinstance(due, str) or (due and not iso_date(due))
                or not isinstance(priority, str) or (priority and priority not in OPERATIONS_PRIORITIES)):
            raise BadRequest('ข้อมูลการมอบหมาย Operations ไม่ถูกต้อง')
        if status in ('Assigned','In Progress','Completed') and not owner.strip():
            raise BadRequest('กรุณาระบุผู้รับผิดชอบ Operations')
        with db(write=True) as c:
            row = job_row(c, job_id)
            job = display_job(row['data'], job_id)
            service = job['service']
            if service not in TEMPLATES or row['archived'] or job.get('operations_closed_at'):
                raise Conflict('บันทึก Operations ได้เฉพาะงานที่เปิดอยู่และระบุประเภทแล้ว')
            changes = {'operations_owner': owner.strip(), 'operations_status': status}
            action = 'operations_updated'
            if 'status' in data:
                changes.update(operations_received=True, operations_due=iso_date(due) if due else '',
                               operations_priority=priority, handover_date=job.get('handover_date') or date.today().isoformat())
                ensure_tasks(c, job_id, service)
            if status == 'Completed':
                snapshot = sop_snapshot(c, job_id, service)
                if not snapshot['ready']:
                    raise Conflict(f"กรุณาทำ SOP ให้ครบก่อนปิดงาน ({snapshot['done']}/{snapshot['related']})")
                changes.update(status='COMPLETED', operations_closed_at=datetime.now(timezone.utc).isoformat(timespec='seconds'))
                if service == 'Transport':
                    changes['transportStatus'] = 'Completed'
                action = 'operations_closed'
            write_job(c, changes, job_id, data.get('revision'), action=action)
            c.execute('UPDATE job_activity SET previous=? WHERE event_id=last_insert_rowid()',
                      (encode({'from': job.get('operations_status'), 'to': status, 'actor': owner.strip(),
                               'due': changes.get('operations_due'), 'priority': changes.get('operations_priority')}),))
        return jsonify(ok=True)

    @app.post('/api/jobs/<path:job_id>/operations')
    def confirm_operation(job_id):
        data = payload()
        message, language = data.get('message'), data.get('language')
        if language not in ('th','en') or not isinstance(message,str) or not message.strip() or len(message)>24000:
            raise BadRequest('ข้อความหรือภาษาไม่ถูกต้อง')
        with db(write=True) as c:
            row = job_row(c,job_id)
            if row['archived'] or display_job(row['data'],job_id).get('operations_closed_at'):
                raise Conflict('บันทึกการส่งได้เฉพาะงานที่เปิดอยู่')
            c.execute("""INSERT INTO job_operations(job_id,message,language) VALUES (?,?,?)
                ON CONFLICT(job_id) DO UPDATE SET message=excluded.message,language=excluded.language,sent_at=CURRENT_TIMESTAMP""",
                      (job_id,message,language))
            c.execute('INSERT INTO job_activity(job_id,action,previous) VALUES (?,?,?)',
                      (job_id,'operations_confirmed',encode({'message':message,'language':language})))
        return jsonify(ok=True)

    def sop_snapshot(c, job_id, service):
        tasks = [dict(task) for task in c.execute(
            """SELECT t.*,d.name evidence FROM sop_tasks t
               LEFT JOIN job_documents d ON d.document_id=t.document_id AND d.job_id=t.job_id
               WHERE t.job_id=? AND t.service=? ORDER BY t.step""",(job_id,service))]
        if not tasks:
            tasks = [dict(task,status='Pending',owner='',task_date='',note='',document_id=None)
                     for task in c.execute('SELECT step,label FROM sop_templates WHERE service=? ORDER BY step',(service,))]
        related = sum(task['status'] != 'Not Applicable' for task in tasks)
        done = sum(task['status'] == 'Completed' for task in tasks)
        return {'tasks':tasks,'done':done,'related':related,'ready':bool(tasks) and done==related,
                'progress':(200*done+related)//(2*related) if related else None}

    @app.get('/api/jobs/<path:job_id>/sop')
    def sop(job_id):
        with db() as c:
            row = job_row(c,job_id)
            job = display_job(row['data'],job_id)
            service = job['service']
            return jsonify(**sop_snapshot(c,job_id,service),service=service,
                           archived=bool(row['archived']),closed=bool(job.get('operations_closed_at')),
                           documents=docs(c,job_id))

    @app.put('/api/jobs/<path:job_id>/sop/<int:step>')
    def update_task(job_id,step):
        data = payload()
        state, owner, task_date, note = (data.get(key,'') for key in ('status','owner','task_date','note'))
        document_id = data.get('document_id') or None
        if state not in TASK_STATES or not isinstance(owner,str) or not isinstance(note,str) or len(owner)>250 or len(note)>5000:
            raise BadRequest('ข้อมูลขั้นตอน SOP ไม่ถูกต้อง')
        if task_date and not iso_date(task_date):
            raise BadRequest('วันที่ดำเนินการไม่ถูกต้อง')
        with db(write=True) as c:
            row = job_row(c,job_id)
            job = display_job(row['data'],job_id)
            service = job['service']
            if row['archived'] or job.get('operations_closed_at') or data.get('service') != service:
                raise Conflict('ประเภทงานหรือสถานะเปลี่ยน กรุณาเปิด SOP ใหม่')
            if document_id and not c.execute('SELECT 1 FROM job_documents WHERE job_id=? AND document_id=?',
                                            (job_id,document_id)).fetchone():
                raise BadRequest('เอกสารแนบต้องเป็นของงานนี้')
            ensure_tasks(c,job_id,service)
            prior = c.execute('SELECT * FROM sop_tasks WHERE job_id=? AND service=? AND step=?',
                              (job_id,service,step)).fetchone()
            if prior is None:
                raise NotFound('ไม่พบขั้นตอน')
            c.execute("""UPDATE sop_tasks SET status=?,owner=?,task_date=?,note=?,document_id=?
                WHERE job_id=? AND service=? AND step=?""",
                      (state,owner.strip(),iso_date(task_date) if task_date else '',note,document_id,job_id,service,step))
            c.execute('INSERT INTO job_activity(job_id,action,previous) VALUES (?,?,?)',
                      (job_id,'sop_updated',encode(dict(prior))))
        return jsonify(ok=True)

    @app.get('/api/sop/templates')
    def templates():
        with db() as c:
            return jsonify({key:[row[0] for row in c.execute(
                'SELECT label FROM sop_templates WHERE service=? ORDER BY step',(key,))]
                for key in TEMPLATES})

    @app.put('/api/sop/templates/<service>')
    def change_template(service):
        labels = payload().get('steps')
        if (service not in TEMPLATES or not isinstance(labels,list) or not 1<=len(labels)<=30
                or any(not isinstance(label,str) or not label.strip() or len(label)>250 for label in labels)):
            raise BadRequest('แม่แบบต้องมี 1–30 ขั้นตอน')
        with db(write=True) as c:
            c.execute('DELETE FROM sop_templates WHERE service=?',(service,))
            c.executemany('INSERT INTO sop_templates(service,step,label) VALUES (?,?,?)',
                          ((service,index,label.strip()) for index,label in enumerate(labels,1)))
        return jsonify(ok=True)

    @app.post('/api/preview')
    def import_file():
        with db(write=True) as c:
            return jsonify(stage(c,request.files.get('file'),dataset=g.dataset,known_demo=demo_upload))

    @app.post('/api/imports/<token>/preview')
    def review_file(token):
        with db() as c:
            return jsonify(analyze(c,token,payload(),dataset=g.dataset))

    @app.post('/api/imports/<token>/commit')
    def commit_file(token):
        with db(write=True) as c:
            return jsonify(analyze(c,token,payload(),commit=True,dataset=g.dataset))

    @app.get('/api/imports')
    def history():
        try:
            page = max(1,min(100000,int(request.args.get('page','1'))))
        except ValueError as exc:
            raise BadRequest('เลขหน้าไม่ถูกต้อง') from exc
        with db() as c:
            total = c.execute('SELECT count(*) FROM import_history').fetchone()[0]
            page = min(page,max(1,(total+24)//25))
            rows = []
            for row in c.execute("""SELECT import_id,file_name,sheet,total,inserted,updated,duplicates,
                invalid,skipped,errors,created_at FROM import_history ORDER BY import_id DESC LIMIT 25 OFFSET ?""",((page-1)*25,)):
                item = dict(row)
                item['errors'] = json.loads(row['errors'])
                rows.append(item)
            return jsonify(rows=rows,total=total,page=page,size=25)

    def present_document(document, view, file_name):
        if view=='print':
            return render_template('report.html',document=document,sections=rendered_sections(document))
        if view not in ('preview','pdf'):
            raise BadRequest('รูปแบบเอกสารไม่ถูกต้อง')
        return send_file(io.BytesIO(make_pdf(document)),mimetype='application/pdf',
                         as_attachment=view=='pdf',download_name=file_name+'.pdf')

    @app.get('/reports/jobs/<path:job_id>/<kind>')
    def export_job(job_id,kind):
        with db() as c:
            row = job_row(c,job_id)
            job = display_job(row['data'],job_id)
            service = job['service']
            options = {}
            if kind=='sop':
                options['sop'] = sop_snapshot(c,job_id,service)
            elif kind=='operations':
                fields, thai, english = OPERATIONS.get(service,OPERATIONS['Unclassified'])
                labels = {key:label for group,fields_map in GROUPS.items() if group!='item'
                          for key,label in fields_map.items()}
                if service in ('Import','Export'):
                    job['cargo'] = ', '.join(item['description'] for item in (job.get('items') or [])
                                              if isinstance(item,dict) and item.get('description'))
                options['assignments'] = [(key,labels.get(key,label)) for key,label in fields
                                          if key not in ('shipment','invoice')]
                if job.get('operations_owner') or job.get('operations_id'):
                    options['assignments'] += [('operations_owner','ผู้รับงาน Operations'),
                                               ('operations_status','สถานะ Operations'),('handover_date','วันที่รับงาน'),
                                               ('operations_due','กำหนดเสร็จ'),('operations_priority','ความสำคัญ'),
                                               ('operations_closed_at','วันที่ปิดงาน UTC')]
                options['actions'] = list(zip(thai,english))
                options['sent'] = c.execute('SELECT sent_at,message FROM job_operations WHERE job_id=?',(job_id,)).fetchone()
            if kind not in TITLES:
                document = job_document(kind,job,g.dataset,**options)
        view = request.args.get('view','pdf')
        filename = kind+'-'+secure_filename(job_id)
        if kind not in TITLES:
            return present_document(document,view,filename)
        if view not in ('paper','print','preview','pdf'):
            raise BadRequest('รูปแบบเอกสารไม่ถูกต้อง')
        pdf = declaration_pdf(kind,job,g.dataset)
        if view in ('paper','print'):
            return render_template('declaration_preview.html',title=TITLES[kind][2],pages=list(preview_pages(pdf)),
                                   notices=([ 'SAMPLE — FOR DEMONSTRATION ONLY' ] if g.dataset=='demo' else [])+
                                           ['DRAFT — NOT AN OFFICIAL CUSTOMS DECLARATION'],
                                   filename=filename+'.pdf',encoded=base64.b64encode(pdf).decode('ascii'))
        return send_file(io.BytesIO(pdf),mimetype='application/pdf',as_attachment=view=='pdf',
                         download_name=filename+'.pdf')

    @app.get('/reports/<format>')
    def report(format):
        with db() as c:
            c.create_function('num',1,number,deterministic=True)
            name, meta, headers, records = details(c,request.args,request.args.getlist('job'))
        filename = secure_filename(name.lower().replace(' ','-'))
        if format in ('pdf','preview','print'):
            scope = request.args.get('scope','sales')
            document = report_document(scope,name,meta,headers,records,g.dataset)
            return present_document(document,format,filename)
        content, mime = binary_report(format,name,meta,headers,records)
        return send_file(io.BytesIO(content),mimetype=mime,as_attachment=True,
                         download_name=f'{filename}.{format}')

    return app


if __name__ == '__main__':
    create_app().run(host='127.0.0.1',port=int(os.environ.get('LOGISTICS_PORT','5500')),debug=False)

