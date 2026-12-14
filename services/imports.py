import hashlib
import json
import uuid
from collections import defaultdict
from pathlib import PurePath

from werkzeug.exceptions import BadRequest, Conflict, NotFound

from services.database import encode, ensure_tasks
from services.excel_service import check_mapping, default_mapping, map_row, sheets, tabular
from services.jobs import identity, job_row, operations_change_error, read_upload, store_document, validate
from services.pdf_service import extract


def demo_marker(*records):
    identifiers = {'id','jobCode','job_id','customerCode','customer_id','invoice','shipment','delivery',
                   'declaration','declaration_number','carrier_id','vehicle_id','owner_id','rate_id'}
    return any(
        str(record.get('data_source','')).strip().upper() == 'DEMO'
        or any(str(record.get(key,'')).strip().upper().startswith('DEMO-') for key in identifiers)
        for record in records
    )


def stage(db, file, dataset='real', known_demo=None):
    if file is None:
        raise BadRequest('กรุณาเลือกไฟล์')
    name, content = read_upload(file)
    suffix = PurePath(name).suffix.lower()
    if suffix not in {'.xlsx', '.xls', '.csv', '.pdf'}:
        raise BadRequest('รองรับ XLSX, XLS, CSV และ PDF')
    checksum = hashlib.sha256(content).hexdigest()
    if known_demo and known_demo(name, content):
        if dataset == 'demo':
            raise Conflict('ไฟล์ชุด Demo นี้เชื่อมไว้แล้ว')
        raise BadRequest('ไฟล์ชุด Demo ใช้ได้เฉพาะ Demo Data')
    if suffix == '.pdf' and not content.startswith(b'%PDF-'):
        raise BadRequest('โครงสร้าง PDF ไม่ถูกต้อง')
    names = ['PDF'] if suffix == '.pdf' else sheets(suffix, content)
    imported = [row[0] for row in db.execute('SELECT sheet FROM import_history WHERE checksum=?', (checksum,))]
    if all(name in imported for name in names):
        raise Conflict('ไฟล์และ Sheet นี้เคยยืนยันนำเข้าแล้ว ดูผลได้ในประวัติการนำเข้าไฟล์')
    token = uuid.uuid4().hex
    db.execute("DELETE FROM import_queue WHERE created_at<datetime('now','-1 day')")
    db.execute('INSERT INTO import_queue(token,file_name,checksum,content) VALUES (?,?,?,?)',
               (token, name, checksum, content))
    choices = [name for name in names if name not in imported]
    preferred = next((name for name in choices if 'master' in name.lower()), choices[0])
    return {'token': token, 'file': name, 'sheets': choices, 'sheet': preferred, 'pdf': suffix == '.pdf'}


def keys(record):
    shipment, delivery, invoice = identity(record)
    result = [('document', shipment, delivery, invoice)] if delivery or invoice else []
    if record.get('jobCode'):
        result.append(('job', str(record['jobCode']).strip().casefold()))
    if record.get('declaration'):
        result.append(('declaration', str(record['declaration']), invoice))
    return result


def candidates(db):
    index = defaultdict(dict)
    for row in db.execute("""SELECT id,revision,archived,json_extract(data,'$.shipment') shipment,
        json_extract(data,'$.delivery') delivery,json_extract(data,'$.invoice') invoice,
        json_extract(data,'$.declaration') declaration,
        coalesce(nullif(json_extract(data,'$.jobCode'),''),id) jobCode FROM jobs"""):
        value = dict(row)
        for key in keys(value):
            index[key][row['id']] = {k: value[k] for k in ('id', 'revision', 'archived')}
    return index


def item_key(item):
    if item.get('itemNo'):
        return ('number', str(item['itemNo']))
    return ('details', item.get('hsCode'), item.get('description'), item.get('originCountry'))


def merged_items(old, new):
    rows = list(old) if isinstance(old, list) else []
    positions = {item_key(item): i for i, item in enumerate(rows) if isinstance(item, dict)}
    for item in new:
        key = item_key(item)
        if key in positions:
            index = positions[key]
            rows[index] = {**rows[index], **item}
        else:
            positions[key] = len(rows)
            rows.append(item)
    return rows


def update_fields(data, mapping, pdf):
    changes = {key: value for key, value in data.items() if value != '' and key != 'items'}
    if 'service' not in mapping and not pdf and data.get('service') == 'Unclassified':
        changes.pop('service', None)
    return changes


def analyze(db, token, settings, commit=False, dataset='real'):
    if not isinstance(settings, dict):
        raise BadRequest('ข้อมูลตรวจสอบไฟล์ไม่ถูกต้อง')
    pending = db.execute('SELECT * FROM import_queue WHERE token=?', (token,)).fetchone()
    if pending is None:
        raise NotFound('ไม่พบไฟล์รอตรวจสอบ กรุณาเลือกไฟล์อีกครั้ง')
    name, content, checksum = (pending[key] for key in ('file_name', 'content', 'checksum'))
    extension = PurePath(name).suffix.lower()
    pdf = extension == '.pdf'
    sheet = str(settings.get('sheet') or ('PDF' if pdf else 'CSV'))
    if (pdf and sheet != 'PDF') or (extension == '.csv' and sheet != 'CSV'):
        raise BadRequest('Sheet ไม่ถูกต้อง')
    if db.execute('SELECT 1 FROM import_history WHERE checksum=? AND sheet=?', (checksum, sheet)).fetchone():
        raise Conflict('ไฟล์และ Sheet นี้เคยยืนยันนำเข้าแล้ว')
    patch = settings.get('edits', {})
    choices = settings.get('choices', {})
    if not isinstance(patch, dict) or not isinstance(choices, dict) or len(patch) > 1000 or len(choices) > 1000:
        raise BadRequest('ข้อมูลแก้ไขแถวไม่ถูกต้อง หรือเกิน 1,000 แถวต่อครั้ง')
    try:
        header_at = int(settings['header']) if settings.get('header') else None
        page = max(1, min(10000, int(settings.get('page', 1))))
    except (TypeError, ValueError) as exc:
        raise BadRequest('แถวหัวตารางหรือหน้าไม่ถูกต้อง') from exc
    text = ''
    pdf_details = None
    if pdf:
        data, text, pdf_details = extract(content)
        if 'draft' in name.casefold():
            pdf_details['warnings'].append('ชื่อไฟล์ระบุว่าเป็นฉบับร่าง กรุณาตรวจสอบก่อนยืนยัน')
        if dataset == 'real' and 'DEMO DATA' in text.upper():
            raise BadRequest('เอกสารตัวอย่างใช้ได้เฉพาะ Demo Data')
        header, headers, mapping = 0, [], {}
        rows = [(1, data, {})]
    else:
        table = tabular(extension, content, sheet, header_at)
        header_data = next(table)
        header, headers = header_data
        mapping = check_mapping(settings.get('mapping', default_mapping(headers)), headers)
        eec = 'master' in sheet.lower() and 'Distribution Channel' in headers
        rows = ((row, *map_row(cells, headers, mapping, sheet, eec)) for row, cells in table)
    index = candidates(db)
    result = {key: 0 for key in ('total', 'inserted', 'updated', 'duplicates', 'invalid', 'skipped', 'grouped')}
    visible, errors, plans = [], [], {}
    aliases = {}
    batch = hashlib.sha256()
    for row, data, raw in rows:
        result['total'] += 1
        review = {}
        try:
            override = patch.get(str(row), {})
            if not isinstance(override, dict):
                raise BadRequest('รูปแบบข้อมูลแก้ไขไม่ถูกต้อง')
            proposed = {**data, **override}
            if pdf_details and pdf_details['blocked']:
                raise BadRequest('พบหลายใบขนหรือหลายประเภทงาน กรุณาแยก PDF ก่อนบันทึก')
            if dataset == 'real' and demo_marker(raw, data, proposed):
                raise BadRequest('แถวตัวอย่างใช้ได้เฉพาะ Demo Data')
            if not any(proposed.get(k) for k in ('shipment','invoice','delivery','declaration','customer')):
                raise BadRequest('ขาดเลขเอกสาร Shipment หรือชื่อลูกค้า')
            clean = validate(proposed, strict=False)
            if not any(clean.get(k) for k in ('shipment','invoice','delivery','declaration')):
                if not clean.get('day') or not clean.get('customer'):
                    raise BadRequest('กรุณาระบุเลขอ้างอิง หรือชื่อลูกค้าพร้อมวันที่รับงาน')
            identifiers = keys(clean)
            matched = {job_id: value for key in identifiers for job_id, value in index.get(key, {}).items()}
            seen = {aliases[k] for k in identifiers if k in aliases}
            choice = choices.get(str(row), settings.get('duplicate', 'skip'))
            if choice not in ('skip', 'update'):
                raise BadRequest('ตัวเลือกข้อมูลซ้ำไม่ถูกต้อง')
            job_id, revision = None, None
            review = {'status': 'ready', 'matches': list(matched.values())}
            if len(seen) == 1 and clean.get('items'):
                existing = plans[next(iter(seen))]
                same = all(not value or not existing['data'].get(key) or existing['data'][key] == value
                           for key, value in clean.items() if key != 'items')
                old_items = {item_key(item) for item in existing['data'].get('items', [])}
                if same and all(item_key(item) not in old_items for item in clean['items']):
                    existing['data']['items'] = merged_items(existing['data'].get('items', []), clean['items'])
                    existing['raw'].append(raw)
                    result['grouped'] += 1
                    review['status'] = 'grouped'
            if review['status'] != 'grouped':
                if matched or seen:
                    result['duplicates'] += 1
                    review['status'] = 'duplicate'
                    if len(matched) == 1 and not seen and choice == 'update':
                        match = next(iter(matched.values()))
                        if not match['archived']:
                            job_id, revision = match['id'], match['revision']
                            previous = json.loads(job_row(db, job_id)['data'])
                            error = operations_change_error(previous, update_fields(clean, mapping, pdf))
                            if error:
                                raise BadRequest(error)
                            review['status'] = 'update'
                if review['status'] in ('ready', 'update'):
                    plans[row] = {'data': clean, 'raw': [raw], 'id': job_id, 'revision': revision}
                    for identity in identifiers:
                        aliases[identity] = row
                    result['updated' if job_id else 'inserted'] += 1
                else:
                    result['skipped'] += 1
            row_data = clean
        except BadRequest as exc:
            row_data = data
            result['invalid'] += 1
            result['skipped'] += 1
            review = {'status': 'invalid', 'error': exc.description}
            if len(errors) < 200:
                errors.append({'row': row, 'error': exc.description})
        batch.update(encode([row, row_data, review]).encode())
        if (page-1)*25 < result['total'] <= page*25:
            visible.append({'row': row, 'data': row_data, **review})
    digest = batch.hexdigest()
    result.update(file=name, sheet=sheet, header=header, headers=headers, mapping=mapping, page=page,
                  rows=visible, errors=errors, digest=digest, pdf=pdf,
                  scan=pdf and not text.strip(), excerpt=text[:6000] if pdf else '', pdf_details=pdf_details)
    if not commit:
        return result
    if settings.get('digest') != digest:
        raise Conflict('ชุดข้อมูลเปลี่ยน กรุณาตรวจสอบตัวอย่างล่าสุดก่อนยืนยัน')
    if not plans:
        raise BadRequest('ไม่มีรายการที่บันทึกได้')
    inserts, updates, activity = [], [], []
    for plan in plans.values():
        job_id = plan['id'] or f'JOB-{uuid.uuid4().hex[:16].upper()}'
        data = plan['data']
        source = {'file': name, 'sheet': sheet, 'rows': plan['raw']}
        if plan['id']:
            previous = job_row(db, job_id)
            existing = json.loads(previous['data'])
            # Blank cells in an update leave the existing value intact.
            changes = update_fields(data, mapping, pdf)
            if data.get('items'):
                changes['items'] = merged_items(existing.get('items'), data['items'])
            existing.update(changes, rawSource=source)
            if pdf:
                existing['rawText'] = text
            updates.append((encode(existing), job_id, plan['revision']))
            activity.append((job_id, 'import_update', previous['data']))
        else:
            data.update(id=job_id, source=sheet, rawSource=source)
            if data.get('service') == 'Transport':
                data['transportStatus'] = 'Pending'
            if pdf:
                data['rawText'] = text
            inserts.append((job_id, encode(data)))
            activity.append((job_id, 'import_create', None))
    db.executemany('INSERT INTO jobs(id,data) VALUES (?,?)', inserts)
    updated = db.executemany('UPDATE jobs SET data=?, revision=revision+1 WHERE id=? AND revision=?', updates)
    if updated.rowcount != len(updates):
        raise Conflict('งานที่จะแก้ไขเปลี่ยนแปลง กรุณาตรวจสอบไฟล์อีกครั้ง')
    db.executemany('INSERT INTO job_activity(job_id,action,previous) VALUES (?,?,?)', activity)
    if pdf:
        for job_id, _, _ in activity:
            store_document(db, job_id, name, 'Customs Declaration', content)
            service = json.loads(job_row(db,job_id)['data']).get('service')
            if service in ('Import','Export'):
                ensure_tasks(db,job_id,service)
    result['job_ids'] = [activity[0][0]]
    db.execute("""INSERT INTO import_history(file_name,checksum,sheet,total,inserted,updated,
        duplicates,invalid,skipped,errors) VALUES (?,?,?,?,?,?,?,?,?,?)""",
               (name, checksum, sheet, result['total'], result['inserted'], result['updated'],
                result['duplicates'], result['invalid'], result['skipped'], encode(errors)))
    fields = ('file','sheet','total','inserted','updated','duplicates','invalid','skipped','grouped','errors')
    return {key: result[key] for key in (*fields, 'job_ids') if key in result}

