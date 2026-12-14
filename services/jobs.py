import hashlib
import json
import math
import re
import uuid
from datetime import date, datetime
from pathlib import PurePath

from werkzeug.exceptions import BadRequest, Conflict, NotFound, RequestEntityTooLarge

from services.database import TYPES, encode

GROUPS = {
    'general': {
        'jobCode': 'Job ID', 'day': 'วันที่รับงาน', 'customerCode': 'รหัสลูกค้า', 'customer': 'ชื่อลูกค้า',
        'companyName': 'บริษัทผู้ออกเอกสาร', 'contact': 'ผู้ติดต่อ', 'phone': 'เบอร์โทรศัพท์', 'email': 'Email', 'shipment': 'Shipment Number',
        'invoice': 'Invoice Number', 'invoiceDay': 'วันที่ Invoice', 'po': 'PO Number', 'owner': 'ผู้รับผิดชอบ', 'status': 'สถานะงาน',
    },
    'transport': {
        'delivery': 'D/O Number', 'route': 'Route Code', 'routeName': 'Route Name', 'carrier': 'บริษัทขนส่ง / สายส่ง',
        'origin': 'ต้นทาง', 'destination': 'ปลายทาง', 'plate': 'ทะเบียนรถ', 'driver': 'พนักงานขับรถ',
        'driverCode': 'รหัสคนขับ',
        'productType': 'ประเภทสินค้า', 'quantity': 'จำนวนสินค้า', 'weight': 'น้ำหนัก (kg)',
        'pickupAddress': 'ที่อยู่รับสินค้า', 'deliveryAddress': 'ที่อยู่ส่งสินค้า',
        'vehicle_type': 'ประเภทรถ', 'driverPhone': 'เบอร์คนขับ', 'packages': 'จำนวนหีบห่อ',
        'pickupDay': 'กำหนดรับสินค้า', 'pickedUpDay': 'วันที่รับสินค้าจริง',
        'deliveredDay': 'วันที่ส่งสินค้าจริง', 'priority': 'ความเร่งด่วน',
        'deliveryDay': 'วันที่จัดส่ง', 'due': 'กำหนดคืนบิล', 'returned': 'วันที่รับบิล',
        'kpi': 'สถานะ KPI ต้นฉบับ', 'sourceDelay': 'จำนวนวันที่ล่าช้าต้นฉบับ', 'amount': 'มูลค่าเอกสาร',
        'penalty': 'ค่าปรับ', 'documentTerms': 'เงื่อนไขการคืนเอกสาร',
    },
    'international': {
        'declaration': 'Declaration Number', 'originCountry': 'ประเทศต้นทาง', 'destinationCountry': 'ประเทศปลายทาง',
        'loadingPort': 'Port of Loading', 'dischargePort': 'Port of Discharge', 'airport': 'Airport',
        'mode': 'Transport Mode', 'incoterm': 'Incoterms 2020', 'namedPlace': 'Named Place',
        'paymentTerms': 'Payment Terms', 'hawb': 'HAWB / HBL', 'mawb': 'MAWB / MBL', 'billOfLading': 'Bill of Lading', 'flight': 'Flight Number / Vessel Name',
        'booking': 'Booking Reference', 'etd': 'ETD', 'eta': 'ETA', 'customsDay': 'วันที่นำเข้า / ส่งออก',
        'packages': 'จำนวนหีบห่อ', 'packageUnit': 'Package Unit', 'weight': 'Gross Weight (kg)', 'netWeight': 'Net Weight (kg)',
        'cbm': 'CBM', 'currency': 'Currency สินค้า', 'taxCurrency': 'Currency มูลค่าศุลกากร / ภาษี',
        'exchangeRate': 'Exchange Rate', 'goodsValue': 'มูลค่าสินค้า', 'freight': 'Freight', 'insurance': 'Insurance',
        'customsValue': 'Customs Value', 'duty': 'Import Duty', 'vat': 'VAT', 'otherTax': 'Other Tax', 'tax': 'Total Tax',
    },
    'financial': {'cost': 'ต้นทุนค่าบริการ (THB)', 'price': 'ราคาขายค่าบริการ (THB)',
                  'extra': 'ค่าใช้จ่ายเพิ่มเติม (THB)', 'note': 'หมายเหตุ'},
    'item': {'itemNo': 'Item No.', 'hsCode': 'HS Code', 'description': 'Product Description',
             'quantity': 'Quantity', 'unit': 'Unit', 'unitPrice': 'Unit Price', 'currency': 'Currency',
             'value': 'Total Value', 'originCountry': 'Country of Origin', 'dutyRate': 'Duty Rate (%)',
             'dutyAmount': 'Duty Amount', 'packages': 'Packages', 'weight': 'Weight (kg)', 'netWeight': 'Net Weight (kg)'},
}
FIELDS = set().union(*(group.keys() for key, group in GROUPS.items() if key != 'item'))
DATES = {'day', 'deliveryDay', 'invoiceDay', 'due', 'returned', 'etd', 'eta', 'customsDay',
         'pickupDay', 'pickedUpDay', 'deliveredDay'}
NUMBERS = set('quantity weight sourceDelay amount penalty packages netWeight cbm exchangeRate goodsValue freight insurance customsValue duty vat otherTax tax cost price extra'.split())
ITEM_NUMBERS = {'quantity', 'unitPrice', 'value', 'dutyRate', 'dutyAmount', 'packages', 'weight', 'netWeight'}
DOCUMENT_TYPES = ('Invoice', 'Packing List', 'Customs Declaration', 'B/L or AWB', 'Other', 'SOP Evidence', 'POD')
OPERATIONS_STATES = ('Received', 'Assigned', 'In Progress', 'On Hold', 'Completed')
OPERATIONS_PRIORITIES = ('Low', 'Normal', 'High', 'Urgent')
OPERATIONS_FIELDS = {'operations_owner', 'operations_status', 'operations_due', 'operations_priority',
                     'operations_received', 'operations_closed_at', 'handover_date', 'operations_id'}
TRADE_STATES = {
    'shipmentStatus': {'Booked': 'จองระวางแล้ว', 'Departed': 'ออกจากต้นทาง', 'In Transit': 'ระหว่างขนส่ง',
                       'Arrived': 'ถึงปลายทาง', 'Delivered': 'ส่งมอบแล้ว', 'Cancelled': 'ยกเลิก'},
    'customsStatus': {'Preparing': 'เตรียมเอกสาร', 'Submitted': 'ยื่นใบขนแล้ว', 'Under Review': 'กำลังตรวจสอบ',
                      'On Hold': 'พักการตรวจปล่อย', 'Released': 'ตรวจปล่อยแล้ว', 'Cancelled': 'ยกเลิก'},
}
LEGACY = {'customerCode': 'ลูกค้า', 'po': 'PO Number', 'owner': 'ผู้รับผิดชอบ',
          'routeName': 'ชื่อRoute สายส่ง', 'invoiceDay': 'วันที่ Inv.', 'sourceDelay': 'จำนวนวันที่ล่าช้า',
    'documentTerms': 'เงื่อนไขบิล', 'note': 'หมายเหตุเพิ่มเติม', 'driverCode': 'รหัสพนักงานขับรถ'}


def number(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        raw = str(value).strip()
        if ',' in raw and not re.fullmatch(r'[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?', raw):
            return None
        result = float(raw.replace(',', ''))
        return result if math.isfinite(result) and abs(result) <= 1e15 else None
    except (TypeError, ValueError):
        return None


def iso_date(value):
    text = str(value).strip()
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        for pattern in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%dT%H:%M:%S', '%d/%m/%Y'):
            try:
                return datetime.strptime(text, pattern).date().isoformat()
            except ValueError:
                pass
    return None


def display_job(raw, job_id):
    job = json.loads(raw) if isinstance(raw, str) else dict(raw)
    for key, old in LEGACY.items():
        if key not in job and old in job:
            job[key] = job[old]
            if key in DATES:
                job[key] = iso_date(job[key]) or ''
    job['id'] = job_id
    job['jobCode'] = job.get('jobCode') or job_id
    job.setdefault('service', 'Unclassified')
    return job


def job_row(db, job_id):
    row = db.execute('SELECT * FROM jobs WHERE id=?', (job_id,)).fetchone()
    if row is None:
        raise NotFound('ไม่พบงาน')
    return row


def validate(payload, strict=True):
    if not isinstance(payload, dict):
        raise BadRequest('รูปแบบข้อมูลงานไม่ถูกต้อง')
    out = {}
    for key in FIELDS & payload.keys():
        value = payload[key]
        if value is None or value == '':
            out[key] = ''
            continue
        if not isinstance(value, (str, int, float)) or isinstance(value, bool):
            raise BadRequest(f'รูปแบบข้อมูล {key} ไม่ถูกต้อง')
        if key in NUMBERS:
            result = number(value)
            if result is None:
                raise BadRequest(f'{key} ต้องเป็นตัวเลข')
            out[key] = result
        elif key in DATES:
            normalized = iso_date(value)
            if not normalized:
                raise BadRequest(f'วันที่ {key} ไม่ถูกต้อง')
            out[key] = normalized
        else:
            out[key] = str(value).strip()
            if len(out[key]) > (12000 if key in {'note', 'documentTerms'} else 1024):
                raise BadRequest(f'{key} ยาวเกินกำหนด')
    if 'service' in payload or strict:
        out['service'] = payload.get('service', 'Unclassified')
        if out['service'] not in TYPES:
            raise BadRequest('ประเภทงานไม่ถูกต้อง')
    if strict and not all(out.get(key) for key in ('customer', 'day')):
        raise BadRequest('กรุณาระบุชื่อลูกค้าและวันที่รับงาน')
    if out.get('email') and not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', out['email']):
        raise BadRequest('อีเมลไม่ถูกต้อง')
    if 'items' in payload:
        rows = payload['items']
        if not isinstance(rows, list) or len(rows) > 500 or any(not isinstance(row, dict) for row in rows):
            raise BadRequest('รายการสินค้าไม่ถูกต้อง (สูงสุด 500 รายการ)')
        out['items'] = []
        for row in rows:
            item = {}
            for key in GROUPS['item'].keys() & row.keys():
                value = row[key]
                if value is None or value == '':
                    continue
                if not isinstance(value, (str, int, float)) or isinstance(value, bool):
                    raise BadRequest(f'รูปแบบรายการสินค้า {key} ไม่ถูกต้อง')
                item[key] = number(value) if key in ITEM_NUMBERS else str(value).strip()
                if item[key] is None or len(str(item[key])) > 4000:
                    raise BadRequest(f'ข้อมูลรายการสินค้า {key} ไม่ถูกต้อง')
            if item:
                if 'value' not in item and 'unitPrice' in item and 'quantity' in item:
                    item['value'] = round(item['unitPrice'] * item['quantity'], 2)
                out['items'].append(item)
    if 'legacy' in payload:
        values = payload['legacy']
        if not isinstance(values, dict) or len(values) > 500:
            raise BadRequest('รูปแบบข้อมูลเพิ่มเติมไม่ถูกต้อง')
        for key, value in values.items():
            if key in FIELDS | TRADE_STATES.keys() | OPERATIONS_FIELDS | {'id', 'service', 'items', 'checks', 'rawText',
                                                    'legacy', 'source', 'rawSource', 'linkedTransportId'}:
                raise BadRequest('คีย์ข้อมูลเพิ่มเติมไม่ถูกต้อง')
            if not isinstance(value, str) or len(key) > 1024 or len(value) > 12000:
                raise BadRequest('ข้อมูลเพิ่มเติมยาวเกินกำหนด')
            out[key] = value
    return out


def identity(job):
    return tuple(str(job.get(key) or '').strip() for key in ('shipment', 'delivery', 'invoice'))


def matches(db, job, exclude=''):
    shipment, delivery, invoice = identity(job)
    declaration = job.get('declaration', '')
    choices, args = [], []
    if delivery or invoice:
        choices.append("""(coalesce(json_extract(data,'$.shipment'),'')=?
            AND coalesce(json_extract(data,'$.delivery'),'')=?
            AND coalesce(json_extract(data,'$.invoice'),'')=?)""")
        args.extend((shipment, delivery, invoice))
    if declaration:
        choices.append("(json_extract(data,'$.declaration')=? AND coalesce(json_extract(data,'$.invoice'),'')=?)")
        args.extend((declaration, invoice))
    if not choices:
        return []
    return [dict(row) for row in db.execute(
        'SELECT id,archived,revision FROM jobs WHERE id<>? AND (' + ' OR '.join(choices) + ') LIMIT 10',
        [exclude, *args])]


def operations_change_error(job, changes, closing=False):
    if job.get('operations_closed_at'):
        if any(field in changes and changes[field] != job.get(field)
               for field in ('service', 'status', 'transportStatus')):
            return 'งานปิดผ่าน Operations แล้ว'
    elif not closing and (job.get('operations_received') or changes.get('operations_received')):
        if job and 'service' in changes and changes['service'] != job.get('service'):
            return 'งานที่รับเข้า Operations แล้วต้องใช้ประเภทงานเดิม'
        if (str(changes.get('status', '')).strip().casefold() in {'close', 'closed', 'completed', 'เสร็จสิ้น'}
                or changes.get('transportStatus') == 'Completed'):
            return 'กรุณาปิดงานผ่าน Operations เพื่อตรวจสอบ SOP'
    return None


def write_job(db, changes, job_id=None, revision=None, action='edit', check_duplicate=True):
    previous = job_row(db, job_id) if job_id else None
    if previous and previous['archived']:
        raise Conflict('กรุณากู้คืนงานจากคลังก่อนแก้ไข')
    if previous and revision != previous['revision']:
        raise Conflict('งานถูกแก้ไขแล้ว กรุณาเปิดข้อมูลล่าสุด')
    merged = json.loads(previous['data']) if previous else {}
    error = operations_change_error(merged, changes, closing=action=='operations_closed')
    if error:
        raise Conflict(error)
    old_identity = identity(merged), merged.get('declaration')
    old_code = merged.get('jobCode')
    merged.update(changes)
    if merged.get('service') == 'Transport' and (
            not previous or {'pickupDay', 'deliveryDay', 'carrier', 'plate', 'driver', 'transportStatus'} & changes.keys()):
        from services.transport import check_plan
        check_plan(db, merged, job_id)
    code = merged.get('jobCode')
    if code and code != old_code:
        duplicate_code = db.execute(
            "SELECT 1 FROM jobs WHERE id<>? AND (id=? OR json_extract(data,'$.jobCode')=?) LIMIT 1",
            (job_id or '', code, code)).fetchone()
        if duplicate_code:
            raise Conflict('Job ID นี้มีอยู่แล้ว')
    if check_duplicate and (not previous or old_identity != (identity(merged), merged.get('declaration'))):
        if matches(db, merged, job_id or ''):
            raise Conflict('พบงานที่มี Shipment / D/O / Invoice หรือเลขใบขนตรงกัน กรุณาตรวจสอบงานเดิม')
    job_id = job_id or f'JOB-{uuid.uuid4().hex[:16].upper()}'
    merged['id'] = job_id
    if previous:
        db.execute('UPDATE jobs SET data=?, revision=revision+1 WHERE id=?', (encode(merged), job_id))
    else:
        db.execute('INSERT INTO jobs(id,data) VALUES (?,?)', (job_id, encode(merged)))
    db.execute('INSERT INTO job_activity(job_id,action,previous) VALUES (?,?,?)',
               (job_id, action if previous or action != 'edit' else 'create', previous['data'] if previous else None))
    return job_id


def safe_name(name):
    name = PurePath(name.replace('\\', '/')).name
    name = re.sub(r'[\x00-\x1f<>:"|?*]', '_', name).strip(' .')
    if not name or len(name) > 180:
        raise BadRequest('ชื่อไฟล์ไม่ถูกต้อง')
    return name


MAX_FILE = 25 * 1024 * 1024


def read_upload(file):
    name = safe_name(file.filename or '')
    content = file.stream.read(MAX_FILE + 1)
    if len(content) > MAX_FILE:
        raise RequestEntityTooLarge('แต่ละไฟล์ต้องมีขนาดไม่เกิน 25 MB')
    if not content:
        raise BadRequest('ไฟล์ว่าง')
    return name, content


def store_document(db, job_id, name, category, content):
    if category not in DOCUMENT_TYPES:
        raise BadRequest('หมวดเอกสารไม่ถูกต้อง')
    suffix = PurePath(name).suffix.lower()
    signatures = {'.pdf': b'%PDF-', '.xlsx': b'PK\x03\x04', '.xls': bytes.fromhex('D0CF11E0A1B11AE1'),
                  '.png': bytes.fromhex('89504E470D0A1A0A'), '.jpg': b'\xff\xd8\xff', '.jpeg': b'\xff\xd8\xff',
                  '.docx': b'PK\x03\x04'}
    if suffix == '.csv':
        if b'\x00' in content:
            raise BadRequest('ไฟล์ CSV ไม่ถูกต้อง')
    elif suffix not in signatures or not content.startswith(signatures[suffix]):
        raise BadRequest('ประเภทหรือเนื้อหาเอกสารแนบไม่ถูกต้อง')
    db.execute('INSERT OR IGNORE INTO job_documents(job_id,name,category,content,checksum) VALUES (?,?,?,?,?)',
               (job_id, name, category, content, hashlib.sha256(content).hexdigest()))

