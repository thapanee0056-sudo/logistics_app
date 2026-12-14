"""Audit and seed the isolated V2 demonstration workspace."""
import argparse
import hashlib
import json
import re
import sqlite3
from pathlib import Path

import pymupdf
from openpyxl import load_workbook

from services.database import ROOT, TYPES, encode
from services.jobs import store_document, validate

DEMO_PATH = ROOT / 'demo.db'
DEMO_FILES = ROOT / 'data' / 'demo'
DEMO_APPLICATION_ID = 0x44454D4F

MASTERS = {
    'Customers': 'customer_id', 'Carriers': 'carrier_id', 'Vehicles': 'vehicle_id',
    'Employees': 'employee_id', 'Service_Rates': 'rate_id',
}
DETAILS = {'Transport': 'Transport_Jobs', 'Import': 'Import_Shipments', 'Export': 'Export_Shipments'}
SALES_FIELDS = {
    'date':'day', 'customer_id':'customerCode', 'customer':'customer', 'job_type':'service',
    'shipment':'shipment', 'invoice':'invoice', 'origin':'origin', 'destination':'destination', 'status':'status',
}
TRANSPORT_FIELDS = {'do_number':'delivery', 'route':'route', 'license_plate':'plate', 'origin':'origin',
    'destination':'destination', 'delivery_date':'deliveryDay', 'bill_due':'due', 'bill_return':'returned',
    'delay_days':'sourceDelay', 'kpi_status':'kpi', 'penalty':'penalty'}
TRADE_FIELDS = {'declaration_number':'declaration', 'origin':'originCountry', 'destination':'destinationCountry',
    'transport_mode':'mode', 'incoterms':'incoterm', 'etd':'etd', 'eta':'eta', 'packages':'packages',
    'gross_weight_kg':'weight', 'customs_value_thb':'customsValue', 'duty_thb':'duty',
    'vat_thb':'vat', 'total_tax_thb':'tax', 'currency':'taxCurrency'}
ITEM_FIELDS = {'item_no':'itemNo', 'hs_code':'hsCode', 'description':'description', 'quantity':'quantity',
    'unit':'unit', 'unit_price':'unitPrice', 'total_value':'value', 'currency':'currency'}
ID_PATTERN = r'DEMO-J\d+'
SEED_TABLES = set(MASTERS) | set(DETAILS.values()) | {
    'Sales_Orders', 'Operations_Jobs', 'Sales_Financial', 'Shipment_Items', 'SOP_Templates', 'SOP_Progress',
}


def canonical_name(name):
    path = Path(name)
    return re.sub(r'(?:\s*\(\d+\))+$', '', path.stem).strip().casefold() + path.suffix.lower()


def different_database(first, second):
    first, second = Path(first).resolve(), Path(second).resolve()
    return first != second and not (first.exists() and second.exists() and first.samefile(second))


def workbook_rows(path, name):
    book = load_workbook(path, read_only=True, data_only=True)
    try:
        if name not in book.sheetnames or len(book.sheetnames) != 1:
            raise ValueError(f'{path.name}: expected one sheet named {name}')
        rows = book[name].values
        fields = next(rows)
        if not all(fields) or len(set(fields)) != len(fields):
            raise ValueError(f'{path.name}: invalid headers')
        return [dict(zip(fields, values)) for values in rows if any(v is not None for v in values)]
    finally:
        book.close()


def index(rows, *fields):
    result = {}
    for row in rows:
        key = tuple(row[field] for field in fields)
        if any(value is None or value == '' for value in key):
            raise ValueError(f'Missing key {fields}: {key}')
        if row.get('data_source') != 'DEMO':
            raise ValueError(f'Unmarked demo record: {key}')
        if len(key) == 1:
            key = key[0]
        if key in result and result[key] != row:
            raise ValueError(f'Conflicting duplicate key {key}')
        result[key] = row
    return result


def project(record, mapping):
    return {target: record.get(field) for field, target in mapping.items()}


def audit(directory, use_json=False):
    sheets, documents, manifest, json_rows = {}, {}, [], None
    names = {name.casefold():name for name in SEED_TABLES}
    for path in sorted(directory.iterdir(), key=lambda p: (p.name != canonical_name(p.name), len(p.name), p.name)):
        suffix = path.suffix.lower()
        if not path.is_file() or path.name.startswith('~$') or suffix not in {'.xlsx','.json','.pdf'}:
            continue
        canonical = canonical_name(path.name)
        content = path.read_bytes()
        checksum = hashlib.sha256(content).hexdigest()
        manifest.append((checksum, canonical, path.name))
        if suffix == '.xlsx':
            name = names.get(Path(canonical).stem)
            if not name:
                raise ValueError(f'Unexpected workbook {path.name}')
            rows = workbook_rows(path, name)
            if name in sheets and sheets[name] != rows:
                raise ValueError(f'{path.name}: contents differ from the other {name} workbook')
            sheets[name] = rows
        elif suffix == '.json':
            rows = json.loads(content.decode('utf-8-sig'))
            if canonical != 'demo_jobs.json' or not isinstance(rows, list):
                raise ValueError(f'Invalid JSON fallback {path.name}')
            keyed = index(rows, 'job_id')
            if json_rows is not None and json_rows != keyed:
                raise ValueError(f'{path.name}: conflicting JSON copy')
            json_rows = keyed
        else:
            with pymupdf.open(stream=content, filetype='pdf') as doc:
                extracted = '\n'.join(page.get_text() for page in doc)
            ids = set(re.findall(ID_PATTERN, extracted))
            match = re.search(ID_PATTERN, path.name)
            service = path.name.split('_',1)[0].title()
            if not match or ids != {match[0]} or 'DEMO DATA' not in extracted or service not in ('Import','Export'):
                raise ValueError(f'Cannot verify PDF job and type: {path.name}')
            if canonical in documents and documents[canonical][4] != checksum:
                raise ValueError(f'{path.name}: conflicting PDF copy')
            documents.setdefault(canonical, (match[0], service, path.name, content, checksum))
    excel = index(sheets.get('Sales_Orders', []), 'job_id')
    if excel and json_rows is not None:
        if excel.keys() != json_rows.keys() or any(
            any(json_rows[job_id].get(k) != v for k,v in row.items()) for job_id,row in excel.items()
        ):
            raise ValueError('Sales_Orders and demo_jobs.json disagree on the primary sales records')
    fallback = use_json or not excel
    sales = json_rows if fallback else excel
    if not sales:
        raise ValueError('No primary sales order dataset available')
    masters = {name:index(sheets[name], key) for name,key in MASTERS.items()}
    details = {service:index(sheets.get(name, []),'job_id') for service,name in DETAILS.items()}
    ops = index(sheets['Operations_Jobs'], 'job_id')
    finance = index(sheets['Sales_Financial'], 'job_id')
    items = index(sheets['Shipment_Items'], 'job_id','item_no')
    templates = index(sheets['SOP_Templates'], 'job_type','step_id')
    progress = index(sheets['SOP_Progress'], 'job_id','step_id')
    if ops.keys() != sales.keys() or finance.keys() != sales.keys():
        raise ValueError('Operations or finance contains missing or unknown Job IDs')
    for service, records in details.items():
        expected = {job_id for job_id,row in sales.items() if row['job_type'] == service}
        if (records or not fallback) and records.keys() != expected:
            raise ValueError(f'{service}: missing or unknown detail Job IDs')
    if any(job_id not in sales or sales[job_id]['job_type'] not in ('Import','Export') for job_id,_ in items):
        raise ValueError('Shipment items must refer to a known trade job')
    if any(row['carrier_id'] not in masters['Carriers'] for row in masters['Vehicles'].values()):
        raise ValueError('Vehicle references an unknown carrier')
    if any(row['job_type'] not in TYPES[:3] for row in masters['Service_Rates'].values()):
        raise ValueError('Service rate references an unknown service')
    if {k for k,_ in templates} != set(TYPES[:3]) or any(
        (job_id,step) not in progress for job_id,row in sales.items()
        for service,step in templates if service == row['job_type']
    ):
        raise ValueError('Missing SOP templates or progress')
    for job_id,step in progress:
        row = progress[job_id,step]
        template = templates.get((row['job_type'],step))
        if (job_id not in sales or sales[job_id]['job_type'] != row['job_type'] or not template
                or template['step_name'] != row['step_name'] or row['owner_id'] not in masters['Employees']):
            raise ValueError(f'Invalid SOP reference {job_id}/{step}')
    for job_id,service,*_ in documents.values():
        if job_id not in sales or sales[job_id]['job_type'] != service:
            raise ValueError(f'PDF has no matching sales order: {job_id}')
    jobs = {}
    for job_id,row in sales.items():
        service = row['job_type']
        if not re.fullmatch(ID_PATTERN,job_id) or service not in TYPES[:3]:
            raise ValueError(f'Invalid demo job: {job_id}')
        customer = masters['Customers'][row['customer_id']]['customer_name']
        owner = masters['Employees'][row['owner_id']]['employee_name']
        detail = row if fallback else details[service][job_id]
        if (customer != row['customer'] or row['owner_id'] != ops[job_id]['sales_id']
                or any(row[k] != detail[k] for k in ('shipment','invoice','origin','destination'))):
            raise ValueError(f'Customer, owner or shipment mismatch: {job_id}')
        f = finance[job_id]
        if f['currency'] != 'THB' or any(f[k] != row[k] for k in ('service_revenue','service_cost')):
            raise ValueError(f'Sales/finance mismatch: {job_id}')
        operation = ops[job_id]
        job = project(row, SALES_FIELDS) | {'jobCode':job_id,'customer':customer,'owner':owner,
            'price':f['service_revenue'],'cost':f['service_cost']}
        extras = {'data_source':'DEMO','owner_id':row['owner_id'], 'payment_status':f['payment_status'],
                  'operations_id':operation['operations_id'],
                  'operations_owner':masters['Employees'][operation['operations_id']]['employee_name'],
                  'operations_status':operation['status'],'handover_date':operation['handover_date'] or ''}
        if service == 'Transport':
            carrier = masters['Carriers'][detail['carrier_id']]
            vehicle = masters['Vehicles'][detail['vehicle_id']]
            if vehicle['carrier_id'] != detail['carrier_id'] or vehicle['license_plate'] != detail['license_plate']:
                raise ValueError(f'Invalid vehicle assignment: {job_id}')
            job.update(project(detail, TRANSPORT_FIELDS), carrier=carrier['carrier_name'])
            extras.update(carrier_id=detail['carrier_id'],vehicle_id=detail['vehicle_id'],vehicle_type=vehicle['vehicle_type'])
        else:
            job.update(project(detail, TRADE_FIELDS))
        shipment_items = [item for (ref,_),item in items.items() if ref == job_id]
        if shipment_items:
            job['items'] = [project(item, ITEM_FIELDS) for item in shipment_items]
            extras['source_items'] = shipment_items
        jobs[job_id] = validate(job) | extras | {'id':job_id}
    return jobs,masters,templates,progress,documents,manifest,('demo_jobs.json' if fallback else 'Sales_Orders.xlsx')


def seed(directory=DEMO_FILES, path=DEMO_PATH, real_path=ROOT/'jobs.db', use_json=False):
    path = Path(path).resolve()
    if not all(different_database(path, real) for real in (real_path, ROOT/'jobs.db')):
        raise ValueError('The seed target must never be the real database')
    jobs,masters,templates,progress,documents,manifest,source = audit(Path(directory), use_json)
    db = sqlite3.connect(path,timeout=20)
    try:
        db.execute('PRAGMA foreign_keys=ON')
        with db:
            db.execute('BEGIN IMMEDIATE')
            marker = db.execute('PRAGMA application_id').fetchone()[0]
            new = marker == 0 and not db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone()
            if not new and (marker != DEMO_APPLICATION_ID or db.execute('PRAGMA user_version').fetchone()[0] != 2):
                raise ValueError('Target database is not a V2 demonstration workspace')
            if new:
                db.execute('CREATE TABLE jobs(id TEXT PRIMARY KEY,data TEXT NOT NULL)')
                schema = (ROOT/'migrations'/'002_workspace.sql').read_text(encoding='utf-8')
                for stmt in schema.split(';'):
                    if stmt.strip():
                        db.execute(stmt)
                db.execute(f'PRAGMA application_id={DEMO_APPLICATION_ID}')
                db.execute('''CREATE TABLE demo_master
                              (collection TEXT, id TEXT, data TEXT NOT NULL, PRIMARY KEY(collection,id))''')
                db.execute('''CREATE TABLE demo_seed_files
                              (checksum TEXT, canonical TEXT, file_name TEXT NOT NULL, PRIMARY KEY(checksum,canonical))''')
            before = db.execute('SELECT count(*) FROM jobs').fetchone()[0]
            db.executemany('INSERT INTO demo_master VALUES (?,?,?) ON CONFLICT(collection,id) DO NOTHING',
                           ((name,key,encode(data)) for name,entries in masters.items() for key,data in entries.items()))
            db.executemany('INSERT INTO demo_seed_files VALUES (?,?,?) ON CONFLICT(checksum,canonical) DO NOTHING',manifest)
            for job_id, record in jobs.items():
                cursor = db.execute('INSERT INTO jobs(id,data) VALUES (?,?) ON CONFLICT(id) DO NOTHING',(job_id,encode(record)))
                if cursor.rowcount:
                    db.execute("INSERT INTO job_activity(job_id,action) VALUES (?,'demo_seed')",(job_id,))
            # Initialized templates can be edited from the workspace and survive a repeat seed.
            if new:
                db.executemany('INSERT INTO sop_templates VALUES (?,?,?)',
                               ((service,step,row['step_name']) for (service,step),row in templates.items()))
            db.executemany('''INSERT INTO sop_tasks(job_id,service,step,label,status,owner,task_date)
                          VALUES (?,?,?,?,?,?,?) ON CONFLICT(job_id,service,step) DO NOTHING''',
                           ((job_id,row['job_type'],step,row['step_name'],row['status'],
                             masters['Employees'][row['owner_id']]['employee_name'],row['completed_date'] or '')
                            for (job_id,step),row in progress.items()))
            for job_id,service,name,content,_ in documents.values():
                store_document(db,job_id,name,'Other',content)
            if db.execute('PRAGMA foreign_key_check').fetchone() or db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise ValueError('Demo database integrity check failed')
            after = db.execute('SELECT count(*) FROM jobs').fetchone()[0]
        return {'path':str(path),'source':source,'before':before,'after':after,'new_jobs':after-before,
                'files':len(manifest),'pdfs':len(documents),
                'master':{name:len(entries) for name,entries in masters.items()},'sop':len(progress)}
    finally:
        db.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--json', action='store_true', help='Use demo_jobs.json instead of the sales workbook')
    args = parser.parse_args()
    print(json.dumps(seed(use_json=args.json),ensure_ascii=False,indent=2))

