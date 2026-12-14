import csv
import io
import json
import os
from datetime import datetime
from html import escape
from pathlib import Path

import pymupdf
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font, PatternFill
from werkzeug.exceptions import BadRequest

from services.queries import KPI_LABELS, ordering, query, summary

REPORTS = {
    'transport': ('Transportation Report', [
        ('jobCode','Job ID'), ('day','Job Date'), ('shipment','Shipment'), ('delivery','D/O'),
        ('invoice','Invoice'), ('customer','Customer'), ('route','Route'), ('routeName','Route Name'),
        ('carrier','Carrier'), ('driver','Driver'), ('plate','Vehicle'), ('destination','Destination'),
        ('invoiceDay','Invoice Date'), ('due','Due Date'), ('returned','Return Date'),
        ('delay','Delay (days)'), ('bill_status','Calculated KPI'), ('kpi','Source KPI'),
        ('penalty','Penalty (THB)'), ('status','Job Status'),
    ]),
    'international': ('Import & Export Report', [
        ('jobCode','Job ID'), ('day','Job Date'), ('service','Type'), ('shipment','Shipment'), ('invoice','Invoice'),
        ('customer','Customer'), ('originCountry','Origin'), ('destinationCountry','Destination'),
        ('mode','Mode'), ('incoterm','Incoterms'), ('declaration','Declaration'), ('hs','HS Codes'),
        ('customsValue','Customs Value'), ('duty','Duty'), ('vat','VAT'), ('tax','Total Tax'),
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
    'transport': {'documents':'Rows', 'shipments':'Distinct shipments', 'customers':'Customers',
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


def details(db, args):
    scope = args.get('scope','sales')
    if scope not in REPORTS:
        raise BadRequest('รายงานที่เลือกไม่ถูกต้อง')
    name, columns = REPORTS[scope]
    stats = summary(db,args,group_limit=None)
    cte, params = query(args)
    meta = [(name, ''), ('Data source', 'Demo Mode' if args.get('dataset')=='demo' else 'Real Data'),
            ('Generated', datetime.now().astimezone().isoformat(timespec='minutes')),
            ('Date range', f"{args.get('from') or 'All'} / {args.get('to') or 'All'}")]
    if scope == 'transport':
        meta.append(('Bill return reference', params['reference']))
    filters = ('q','service','customer','carrier','status','shipment','invoice','route','driver','plate',
               'country','mode','incoterm','declaration','hs','bill','penalty','margin','archived')
    meta.append(('Filters', ', '.join(f'{key}={args[key]}' for key in (*filters, 'group') if args.get(key)) or 'All'))
    meta.extend((label, stats[key]) for key,label in METRICS[scope].items())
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
    records = db.execute(cte + 'SELECT * FROM selected' + ordering(args, allow_progress=False), params)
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


def pdf_report(name, meta, headers, records):
    # Landscape A3 keeps the full exported column set in a printable table.
    fonts = Path(os.environ.get('WINDIR','C:/Windows')) / 'Fonts'
    font = fonts / 'LeelawUI.ttf'
    archive = pymupdf.Archive(str(fonts)) if font.exists() else None
    css = """body{color:#0f172a;font-size:8.5pt;line-height:1.17} h1{font-size:21pt} table{width:100%;border-collapse:collapse}
    th,td{border:1px solid #e2e8f0;padding:2px;overflow-wrap:anywhere;text-align:left}
    th{background:#eaf2ff;color:#1e3a8a}"""
    if archive is not None:
        css += "@font-face{font-family:report;src:url(LeelawUI.ttf)} body{font-family:report}"
    def cells(values, tag):
        return '<tr>' + ''.join(f'<{tag}>{escape(str(value if value is not None else "N/A"))}</{tag}>' for value in values) + '</tr>'

    buffer = io.BytesIO()
    page = pymupdf.Rect(0,0,1191,842)
    body = pymupdf.Rect(26,22,1165,815)

    def page_rect(_index, _previous):
        return page, body, None

    # Share fonts and compress all page streams in a single PDF writer.
    writer = pymupdf.DocumentWriter(buffer, 'compress,compress-fonts,garbage=3')
    try:
        for start in range(0,len(meta),42):
            html = f'<h1>{escape(name)}</h1><table>' + ''.join(cells(row,'td') for row in meta[start:start+42]) + '</table>'
            pymupdf.Story(html, user_css=css, archive=archive).write(writer, page_rect)
        heading = '<thead>' + cells(headers,'th') + '</thead>'
        for start in range(0,len(records),30):
            end = min(start + 30, len(records))
            html = f'<h1>{escape(name)} · {start+1}–{end}</h1><table>' + heading + '<tbody>'
            html += ''.join(cells(row,'td') for row in records[start:end]) + '</tbody></table>'
            pymupdf.Story(html, user_css=css, archive=archive).write(writer, page_rect)
    finally:
        writer.close()
    return buffer.getvalue()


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
    if kind == 'pdf':
        return pdf_report(name,meta,headers,rows),'application/pdf'
    raise BadRequest('ชนิดไฟล์รายงานไม่ถูกต้อง')

