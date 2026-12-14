import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TYPES = ('Transport', 'Import', 'Export', 'Unclassified')
TEMPLATES = {
    'Transport': ['รับข้อมูลลูกค้า', 'ตรวจสอบ Shipment และ D/O', 'ตรวจสอบเส้นทางและรถ',
                  'ยืนยันราคาและรายละเอียดงาน', 'ส่งงานให้ Operations', 'ติดตามการจัดส่ง',
                  'ตรวจสอบหลักฐานส่งมอบ', 'ตรวจสอบการคืนบิล', 'สรุปและปิดงาน'],
    'Import': ['รับข้อมูล Shipment', 'ตรวจสอบ Invoice และ Packing List', 'ตรวจสอบ Incoterms และ HS Code',
               'ตรวจสอบ AWB หรือ B/L', 'ตรวจสอบใบขนสินค้า', 'ตรวจสอบภาษีอากร',
               'ประสานงานพิธีการศุลกากร', 'ประสานงานรับและส่งมอบสินค้า', 'ตรวจสอบเอกสารและปิดงาน'],
    'Export': ['รับรายละเอียดงานส่งออก', 'ตรวจสอบสินค้าและ Incoterms', 'ตรวจสอบ Booking',
               'จัดเตรียมเอกสารส่งออก', 'ประสานงานขนส่ง', 'ประสานงานพิธีการศุลกากร',
               'ติดตามการส่งออก', 'ตรวจสอบเอกสาร', 'ปิดงาน'],
}
LEGACY_CHECKS = {'Transport': (1, 3, 4, 5, 6, 8, 9),
                 'Import': (1, 2, 4, 5, 7, 8, 9), 'Export': (1, 2, 3, 5, 6, 7, 9)}


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


@contextmanager
def connection(path, write=False):
    db = sqlite3.connect(Path(path).resolve().as_uri() + '?mode=rw', uri=True, timeout=15)
    db.row_factory = sqlite3.Row
    try:
        db.execute('PRAGMA foreign_keys=ON')
        with db:
            if write:
                db.execute('BEGIN IMMEDIATE')
            yield db
    finally:
        db.close()


def fingerprint(db):
    digest = hashlib.sha256()
    count = 0
    shipments = set()
    types = dict.fromkeys(TYPES, 0)
    for row in db.execute('SELECT id,data FROM jobs ORDER BY id'):
        raw = tuple(row)
        digest.update(repr(raw).encode())
        job = json.loads(raw[1])
        count += 1
        if job.get('shipment'):
            shipments.add(job['shipment'])
        service = job.get('service', 'Unclassified')
        types[service] = types.get(service, 0) + 1
    return {'rows': count, 'shipments': len(shipments), 'types': types, 'sha256': digest.hexdigest()}


def backup(source, path, dest):
    dest.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    target = dest / f'{Path(path).stem}-pre-v2-{stamp}.db'
    copy = sqlite3.connect(target)
    try:
        source.backup(copy)
        if copy.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise RuntimeError('Backup integrity check failed')
        return target, fingerprint(copy)
    finally:
        copy.close()


def migrate(path, dest=None):
    path = Path(path).resolve()
    with connection(path) as db:
        version = db.execute('PRAGMA user_version').fetchone()[0]
        if version == 2:
            return
        if version != 0:
            raise RuntimeError(f'Unsupported schema version: {version}')
        if [row['name'] for row in db.execute('PRAGMA table_info(jobs)')] != ['id', 'data']:
            raise RuntimeError('Expected existing V1 jobs(id,data) database')
        target, before = backup(db, path, dest or path.parent / 'backups')
        db.execute('BEGIN IMMEDIATE')
        if db.execute('PRAGMA user_version').fetchone()[0] == 2:
            return
        if fingerprint(db) != before:
            raise RuntimeError('Jobs changed during backup. Stop V1 and retry migration.')
        schema = ROOT / 'migrations' / '002_workspace.sql'
        for statement in schema.read_text(encoding='utf-8').split(';'):
            if statement.strip():
                db.execute(statement)
        db.executemany('INSERT INTO sop_templates VALUES (?,?,?)',
                       ((service, step, label) for service, labels in TEMPLATES.items()
                        for step, label in enumerate(labels, 1)))
        for row in db.execute("SELECT id,data FROM jobs WHERE json_type(data,'$.checks')='array'"):
            job = json.loads(row['data'])
            service = job.get('service')
            if service not in LEGACY_CHECKS or not any(job['checks']):
                continue
            ensure_tasks(db, row['id'], service)
            for step, checked in zip(LEGACY_CHECKS[service], job['checks']):
                if checked is True:
                    db.execute("UPDATE sop_tasks SET status='Completed' WHERE job_id=? AND service=? AND step=?",
                               (row['id'], service, step))
        after = fingerprint(db)
        if before != after or db.execute('PRAGMA foreign_key_check').fetchone():
            raise RuntimeError('Migration integrity check failed; rolled back')
    return {'backup': str(target), 'before': before, 'after': after}


def ensure_tasks(db, job_id, service):
    db.execute('''INSERT INTO sop_tasks(job_id,step,service,label)
        SELECT ?, step, service, label FROM sop_templates
        WHERE service=? AND NOT EXISTS
          (SELECT 1 FROM sop_tasks WHERE job_id=? AND service=?)''',
               (job_id, service, job_id, service))

