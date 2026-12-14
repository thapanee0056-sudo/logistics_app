import csv
import io
import json
from datetime import datetime
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font, PatternFill
from werkzeug.exceptions import BadRequest

from services.queries import KPI_LABELS, ordering, query, sop_progress, summary

REPORTS = {
    'operations': ('Operations & SOP Report', [
        ('jobCode','Job ID'), ('service','Type'), ('day','Job Date'), ('customer','Customer'),
        ('shipment','Shipment'), ('invoice','Invoice'), ('operations_owner','Assignee'),
        ('operations_due','Operations Due'), ('operations_priority','Priority'), ('operations_status','Operations Status'),
        ('progress','SOP Progress (%)'),
    ]),
    'transport': ('Transportation Report', [
        ('jobCode','Job ID'), ('day','Job Date'), ('shipment','Shipment'), ('delivery','D/O'),
        ('invoice','Invoice'), ('customer','Customer'), ('route','Route'), ('routeName','Route Name'),
        ('carrier','Carrier'), ('driver','Driver'), ('plate','Vehicle'), ('destination','Destination'),
        ('invoiceDay','Invoice Date'), ('due','Due Date'), ('returned','Return Date'),
        ('delay','Delay (days)'), ('overdue_days','Overdue (days)'), ('bill_status','Calculated KPI'), ('kpi','Source KPI'),
        ('penalty','Penalty (THB)'), ('transportStatus','Transport Status'), ('status','Source Status'),
        ('pickupDay','Scheduled Pickup'), ('deliveryDay','Scheduled Delivery'), ('priority','Priority'),
        ('price','Service Revenue (THB)'), ('cost','Service Cost (THB)'), ('profit','Gross Profit (THB)'),
    ]),
    'international': ('Import & Export Report', [
        ('jobCode','Job ID'), ('day','Job Date'), ('service','Type'), ('shipment','Shipment'), ('invoice','Invoice'),
        ('customer','Customer'), ('originCountry','Origin'), ('destinationCountry','Destination'),
        ('mode','Mode'), ('incoterm','Incoterms'), ('declaration','Declaration'), ('hs','HS Codes'),
        ('etd','ETD'), ('eta','ETA'), ('shipmentStatus','Shipment Status'), ('customsStatus','Customs Status'),
        ('weight','Gross Weight (kg)'), ('netWeight','Net Weight (kg)'), ('packages','Packages'), ('packageUnit','Package Unit'),
        ('customsValue','Customs Value'), ('duty','Duty'), ('vat','VAT'), ('otherTax','Other Tax'), ('tax','Total Tax'),
        ('taxCurrency','Tax Currency'), ('status','Job Status'),
    ]),
    'sales': ('Sales Report', [
        ('jobCode','Job ID'), ('day','Job Date'), ('service','Type'), ('shipment','Shipment'),
        ('invoice','Invoice'), ('customer','Customer'), ('origin','Origin'), ('destination','Destination'),
        ('owner','Owner'), ('price','Revenue (THB)'), ('cost','Cost (THB)'), ('profit','Gross Profit (THB)'),
        ('margin','Margin (%)'), ('extra','Extra Charges (THB)'), ('status','Job Status'),
    ]),
}
METRICS = {
    'operations': {'documents':'Rows', 'shipments':'Distinct shipments'},
    'transport': {'documents':'Rows', 'shipments':'Distinct shipments', 'transport_jobs':'Tracked transport jobs',
                  'revenue':'Service Revenue (THB)', 'cost':'Service Cost (THB)', 'profit':'Gross Profit (THB)', 'customers':'Customers',
                  'carriers':'Carriers', 'vehicles':'Vehicles', 'bills':'Distinct transport invoices',
                  'unidentified_bill_rows':'Rows without an invoice number', 'on_time':'On-time bills', 'late':'Late bills',
                  'waiting':'Waiting', 'overdue':'Overdue', 'missing':'Missing dates',
                  'rate':'On-time rate (%)', 'kpi_mismatch':'Source KPI mismatches', 'penalty':'Penalty (THB)'},
    'international': {'documents':'Rows', 'shipments':'Distinct shipments', 'imports':'Import',
                      'exports':'Export', 'declarations':'Distinct declarations','weight':'Gross weight (kg)'},
    'sales': {'documents':'Rows', 'shipments':'Distinct shipments', 'revenue':'Revenue (THB)', 'cost':'Cost (THB)',
              'profit':'Gross profit (THB)', 'margin':'Profit margin (%)', 'complete':'Rows with both amounts',
              'incomplete':'Rows missing revenue and/or cost'},
}


def details(db, args, job_ids=()):
    scope = args.get('scope','sales')
    if scope not in REPORTS:
        raise BadRequest('รายงานที่เลือกไม่ถูกต้อง')
    name, columns = REPORTS[scope]
    job_ids = tuple(dict.fromkeys(job_ids))
    if len(job_ids)>100 or any(not job_id or len(job_id)>200 for job_id in job_ids):
        raise BadRequest('เลือกรายการเพื่อส่งออกได้สูงสุด 100 งานต่อครั้ง')
    stats = summary(db,args,group_limit=None,job_ids=job_ids)
    cte, params = query(args,job_ids)
    meta = [(name, ''), ('Data source', 'Demo Mode' if args.get('dataset')=='demo' else 'Real Data'),
            ('Generated', datetime.now().astimezone().isoformat(timespec='minutes')),
            ('Date range', f"{args.get('from') or 'All'} / {args.get('to') or 'All'}")]
    if scope == 'transport':
        meta.append(('Bill return reference', params['reference']))
    filters = ('q','service','customer','carrier','status','shipment','invoice','route','driver','plate',
               'country','mode','incoterm','declaration','hs','bill','penalty','margin','archived','transportStatus','plan_day',
               'shipmentStatus','customsStatus','operations_status','operations_owner','operations_priority')
    if job_ids:
        meta.append(('Selection',f'{len(job_ids)} requested / {stats["documents"]} matching jobs'))
    meta.append(('Filters', ', '.join(f'{key}={args[key]}' for key in (*filters, 'group') if args.get(key)) or 'All'))
    meta.extend((label, stats[key]) for key,label in METRICS[scope].items())
    if scope == 'operations':
        meta.extend((label, stats[source][field]) for source, field, label in (
            ('operations','closed','Operations completed'), ('operations','overdue','Operations overdue'),
            ('sop','started','SOP checklists started'), ('sop','done','SOP steps completed'),
            ('sop','applicable','Applicable SOP steps'),
        ))
    if scope == 'international':
        for currency in stats['customs']:
            meta.extend((f'{key} ({currency["currency"] or "currency unspecified"})', currency[key])
                        for key in ('customsValue','duty','vat','tax'))
        meta.extend((f'Packages ({row["unit"] or "unit unspecified"})',row['quantity']) for row in stats['packages'])
    if scope == 'sales':
        for dimension in ('customer','service'):
            for row in db.execute(cte + f"""SELECT {dimension} label,sum(price) revenue FROM selected
                WHERE price IS NOT NULL GROUP BY 1 ORDER BY revenue DESC, label""", params):
                meta.append((f'Revenue by {dimension} / {row["label"] or "Unspecified"}',row['revenue']))
    if stats['grouping']:
        grouped = stats['grouping']
        for row in grouped['records']:
            values = ', '.join(f'{key}={value}' for key,value in row.items() if key != 'label' and value is not None)
            meta.append((f"{grouped['label']} / {row['label'] if row['label'] not in ('',None) else 'Unspecified'}", values))
    columns_sql = f'*, {sop_progress()} AS progress' if scope == 'operations' else '*'
    records = db.execute(cte + f' SELECT {columns_sql} FROM selected' +
                         ordering(args, allow_progress=scope == 'operations'), params)
    report = []
    for row in records:
        values = dict(row)
        values['jobCode'] = values['jobCode'] or values['id']
        if scope == 'international':
            items = json.loads(row['data']).get('items')
            values['hs'] = ', '.join(dict.fromkeys(str(item['hsCode']) for item in items
                                                  if isinstance(item, dict) and item.get('hsCode'))) if isinstance(items,list) else ''
        values['bill_status'] = KPI_LABELS.get(row['bill_status'], '') if scope == 'transport' else None
        report.append([values[key] for key,_ in columns])
    return name, meta, [label for _,label in columns], report


def csv_value(value):
    if isinstance(value, str) and (value.lstrip().startswith(('=', '+', '-', '@')) or value.startswith(('\t','\r','\n'))):
        return "'" + value
    return value


def xlsx_row(sheet, values, heading=False):
    cells = []
    for value in values:
        cell = WriteOnlyCell(sheet, value)
        if isinstance(value, str):
            cell.data_type = 's'
        if heading:
            cell.font = Font(bold=True,color='FFFFFF')
            cell.fill = PatternFill('solid',fgColor='1E3A8A')
        cells.append(cell)
    sheet.append(cells)


def binary_report(kind, name, meta, headers, rows):
    if kind == 'csv':
        buffer = io.StringIO(newline='')
        writer = csv.writer(buffer)
        writer.writerows([csv_value(v) for v in row] for row in meta)
        writer.writerow([])
        writer.writerow(headers)
        writer.writerows([csv_value(v) for v in row] for row in rows)
        return buffer.getvalue().encode('utf-8-sig'), 'text/csv; charset=utf-8'
    if kind == 'xlsx':
        book = Workbook(write_only=True)
        overview = book.create_sheet('Summary')
        for index, row in enumerate(meta):
            xlsx_row(overview,row,index==0)
        sheet = book.create_sheet('Data')
        sheet.freeze_panes = 'A2'
        xlsx_row(sheet,headers,True)
        for row in rows:
            xlsx_row(sheet,row)
        buffer = io.BytesIO()
        book.save(buffer)
        book.close()
        return buffer.getvalue(),'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    raise BadRequest('ชนิดไฟล์รายงานไม่ถูกต้อง')

