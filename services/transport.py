import hashlib
import json

from werkzeug.exceptions import BadRequest, Conflict

from services.database import encode
from services.queries import bill_key

STATES = ('Pending', 'Confirmed', 'Assigned', 'Scheduled', 'Picked Up', 'In Transit',
          'Delivered', 'Awaiting Documents', 'Completed', 'Cancelled')

MASTER_FIELDS = {
    'carriers': ('carrier', 'code', 'contact', 'phone', 'status'),
    'vehicles': ('plate', 'code', 'carrier', 'vehicle_type', 'capacity', 'status'),
    'drivers': ('driver', 'code', 'carrier', 'plate', 'phone', 'status'),
    'routes': ('route', 'routeName', 'origin', 'destination', 'status'),
}
DEMO_FIELDS = {
    'carriers': ('Carriers', {'carrier': 'carrier_name', 'code': 'carrier_id'}),
    'vehicles': ('Vehicles', {'plate': 'license_plate', 'code': 'vehicle_id', 'vehicle_type': 'vehicle_type'}),
}


def bill_rows(db, job_id):
    return db.execute(f"""SELECT j.id,j.revision,json_extract(j.data,'$.due') due,
        json_extract(j.data,'$.returned') returned FROM jobs j
        WHERE j.archived=0 AND json_extract(j.data,'$.service')='Transport'
        AND {bill_key()}=(SELECT {bill_key()} FROM jobs j WHERE j.id=?)
        ORDER BY j.id""", (job_id,)).fetchall()


def bill_edit(rows):
    if not rows:
        return None
    revisions = [(row['id'], row['revision']) for row in rows]
    edit = {'count': len(rows), 'version': hashlib.sha256(encode(revisions).encode()).hexdigest()}
    for field in ('due', 'returned'):
        values = {row[field] for row in rows if row[field]}
        edit[field] = values.pop() if len(values) == 1 else ''
    return edit


def check_plan(db, job, job_id):
    start, end = job.get('pickupDay'), job.get('deliveryDay')
    if not start or not end:
        return
    if start > end:
        raise BadRequest('กำหนดรับสินค้าต้องไม่เกินกำหนดส่งสินค้า')
    if job.get('transportStatus') in ('Completed', 'Cancelled'):
        return
    plate, driver, carrier = (job.get(key, '') for key in ('plate', 'driver', 'carrier'))
    conflict = db.execute("""SELECT id FROM jobs WHERE archived=0 AND id<>?
        AND json_extract(data,'$.service')='Transport'
        AND coalesce(json_extract(data,'$.transportStatus'),'') NOT IN ('Completed','Cancelled')
        AND date(json_extract(data,'$.pickupDay'))<=?
        AND date(json_extract(data,'$.deliveryDay'))>=?
        AND ((trim(?)<>'' AND json_extract(data,'$.plate')=? COLLATE NOCASE)
             OR (trim(?)<>'' AND trim(?)<>'' AND json_extract(data,'$.driver')=? COLLATE NOCASE
                  AND json_extract(data,'$.carrier')=? COLLATE NOCASE))
        LIMIT 1""", (job_id or '', end, start, plate, plate, driver, carrier, driver, carrier)).fetchone()
    if conflict:
        raise Conflict(f'รถหรือคนขับมีแผนทับซ้อนกับงาน {conflict[0]}')


def master(db, kind, demo=False):
    fields = MASTER_FIELDS.get(kind)
    if not fields:
        raise BadRequest('ประเภทข้อมูลอ้างอิงไม่ถูกต้อง')
    field = fields[0]
    records = {}
    for row in db.execute(f"""SELECT DISTINCT trim(json_extract(data,'$.{field}')) name FROM jobs
            WHERE archived=0 AND json_extract(data,'$.service')='Transport' AND name<>'' ORDER BY name"""):
        records.setdefault(row[0].casefold(), {field: row[0], 'source': 'history'})
    if demo and kind in DEMO_FIELDS:
        collection, aliases = DEMO_FIELDS[kind]
        carrier_names = {}
        if kind == 'vehicles':
            for row in db.execute("SELECT id,data FROM demo_master WHERE collection='Carriers'"):
                carrier_names[row[0]] = json.loads(row[1])['carrier_name']
        for row in db.execute('SELECT data FROM demo_master WHERE collection=?', (collection,)):
            raw = json.loads(row[0])
            item = {key: raw.get(column, '') for key, column in aliases.items()}
            if carrier_names:
                item['carrier'] = carrier_names.get(raw.get('carrier_id'), '')
            records[item[field].casefold()] = dict(item, source='demo')
    for row in db.execute('SELECT name,data FROM transport_master WHERE kind=?', (kind,)):
        records[row[0]] = {**records.get(row[0], {}), **json.loads(row[1]), 'source': 'managed'}
    return sorted(records.values(), key=lambda item: item[field].casefold())


def save_master(db, kind, payload):
    fields = MASTER_FIELDS.get(kind)
    if not fields:
        raise BadRequest('ประเภทข้อมูลอ้างอิงไม่ถูกต้อง')
    data = {}
    for key in fields:
        if key not in payload:
            continue
        value = payload[key]
        if not isinstance(value, str) or len(value) > 250:
            raise BadRequest('ข้อมูลอ้างอิงไม่ถูกต้อง')
        data[key] = value.strip()
    name = data.get(fields[0])
    if not name:
        raise BadRequest('กรุณาระบุชื่อ รหัสเส้นทาง หรือทะเบียนรถ')
    db.execute('''INSERT INTO transport_master(kind,name,data) VALUES (?,?,?)
                  ON CONFLICT(kind,name) DO UPDATE SET data=json_patch(data,excluded.data)''',
               (kind, name.casefold(), encode(data)))

