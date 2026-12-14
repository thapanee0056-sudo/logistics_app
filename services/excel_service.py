import csv
import io
import re
import zipfile
from datetime import date, datetime

from openpyxl import load_workbook
from werkzeug.exceptions import BadRequest

from services.database import TYPES
from services.jobs import FIELDS, GROUPS, validate

MAX_ROWS = 100000
ALIASES = {
    'jobCode': ('job_id',), 'customerCode': ('customer_id', 'ลูกค้า', 'Customer Code'),
    'price': ('service_revenue','Service Selling Price','Service Revenue'),
    'cost': ('service_cost','Service Cost'),
    'shipment': ('Shipment', 'Shipment No', 'เลข Shipment'),
    'invoice': ('เลขที่บิล', 'Invoice No', 'เลขที่ Invoice'),
    'delivery': ('เลขที่ D/O', 'D/O', 'DO Number'),
    'day': ('วันที่ Inv.', 'Job Date', 'Date', 'วันที่'),
    'invoiceDay': ('วันที่ Inv.', 'Invoice Date'),
    'customer': ('Customer', 'Customer Name'),
    'route': ('Route',), 'routeName': ('ชื่อRoute สายส่ง',), 'carrier': ('สายส่ง', 'Carrier'),
    'destination': ('สถานที่ส่ง', 'Destination'), 'driver': ('ชื่อพนักงานขับรถ', 'Driver'),
    'plate': ('License Plate',), 'amount': ('สุทธิรวมภาษี',), 'kpi': ('สถานะKPI', 'KPI Status'),
    'due': ('Bill Return Due Date',), 'returned': ('Actual Bill Return Date',),
    'status': ('สถานะ', 'Job Status'), 'owner': ('Responsible Person',), 'po': ('PO',),
    'note': ('หมายเหตุเพิ่มเติม', 'Remarks'), 'documentTerms': ('เงื่อนไขบิล', 'Document Requirements'),
    'sourceDelay': ('จำนวนวันที่ล่าช้า',), 'service': ('ประเภทงาน', 'Job Type', 'Service', 'Type'),

    'declaration': ('Declaration No', 'เลขใบขน', 'เลขที่ใบขนสินค้า'),
    'originCountry': ('Country of Origin', 'Origin Country'), 'destinationCountry': ('Destination Country',),
    'mode': ('Mode',), 'incoterm': ('Incoterms',), 'hsCode': ('HS Code', 'พิกัดศุลกากร'),
}


def normalized(text):
    return re.sub(r'[\s._/()-]+', '', str(text).strip().casefold())


def default_mapping(headers):
    indexed = {}
    for i, header in enumerate(headers):
        if header:
            indexed.setdefault(normalized(header), i)
    labels = {key: label for group, fields in GROUPS.items() if group != 'item' for key, label in fields.items()}
    labels.update(service='Job Type', **{f'item.{k}': v for k, v in GROUPS['item'].items()})
    mapping = {}
    for field, label in labels.items():
        for option in (field, label, *ALIASES.get(field.removeprefix('item.'), ())):
            if normalized(option) in indexed:
                mapping[field] = indexed[normalized(option)]
                break
    return mapping


def scalar(value, format_string=''):
    if value is None:
        return ''
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, (float, int)) and not isinstance(value, bool):
        if re.fullmatch(r'0+', format_string) and int(value) == value and value >= 0:
            return str(int(value)).zfill(len(format_string))
        return str(int(value)) if int(value) == value else str(value)
    return str(value).strip()


def excel_book(content):
    if not content.startswith(b'PK\x03\x04'):
        raise BadRequest('ไฟล์ XLSX ไม่ถูกต้อง')
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            if sum(info.file_size for info in archive.infolist()) > 180 * 1024 * 1024:
                raise BadRequest('ขนาดข้อมูล Excel หลังแตกไฟล์เกิน 180 MB')
        return load_workbook(io.BytesIO(content), read_only=True, data_only=True, keep_links=False)
    except BadRequest:
        raise
    except Exception as exc:
        raise BadRequest('เปิดไฟล์ XLSX ไม่ได้ หรือเป็นไฟล์เข้ารหัส') from exc


def xls_book(content):
    if not content.startswith(bytes.fromhex('D0CF11E0A1B11AE1')):
        raise BadRequest('ไฟล์ XLS ไม่ถูกต้อง')
    try:
        import xlrd
    except ImportError as exc:
        raise BadRequest('เครื่องนี้ยังไม่ได้ติดตั้ง xlrd สำหรับ XLS ให้ใช้ไฟล์ XLSX หรือ CSV') from exc
    try:
        return xlrd.open_workbook(file_contents=content, formatting_info=True, on_demand=True)
    except Exception as exc:
        raise BadRequest('เปิดไฟล์ XLS ไม่ได้') from exc


def sheets(extension, content):
    if extension == '.xlsx':
        book = excel_book(content)
        try:
            return book.sheetnames
        finally:
            book.close()
    if extension == '.xls':
        book = xls_book(content)
        try:
            return book.sheet_names()
        finally:
            book.release_resources()
    return ['CSV']


def sheet_rows(extension, content, sheet):
    if extension == '.csv':
        if b'\x00' in content:
            raise BadRequest('ไฟล์ CSV ไม่ถูกต้อง')
        try:
            value = content.decode('utf-8-sig')
        except UnicodeDecodeError:
            try:
                value = content.decode('cp874')
            except UnicodeDecodeError as exc:
                raise BadRequest('ไฟล์ CSV ต้องใช้ UTF-8 หรือ Windows-874') from exc
        try:
            dialect = csv.Sniffer().sniff(value[:8192], delimiters=',;\t')
        except csv.Error:
            dialect = 'excel'
        yield from csv.reader(io.StringIO(value, newline=''), dialect)
    elif extension == '.xlsx':
        book = excel_book(content)
        try:
            if sheet not in book.sheetnames:
                raise BadRequest('ไม่พบ Sheet')
            worksheet = book[sheet]
            if (worksheet.max_column or 0) > 500:
                raise BadRequest('รองรับไม่เกิน 500 คอลัมน์')
            worksheet.reset_dimensions()
            for row in worksheet.iter_rows():
                yield [scalar(cell.value, getattr(cell, 'number_format', '')) for cell in row]
        finally:
            book.close()
    else:
        import xlrd
        book = xls_book(content)
        try:
            if sheet not in book.sheet_names():
                raise BadRequest('ไม่พบ Sheet')
            page = book.sheet_by_name(sheet)
            for i in range(page.nrows):
                output = []
                for cell in page.row(i):
                    value = cell.value
                    if cell.ctype == xlrd.XL_CELL_DATE:
                        value = xlrd.xldate_as_datetime(value, book.datemode)
                    fmt = book.format_map.get(book.xf_list[cell.xf_index].format_key) if cell.xf_index is not None else None
                    output.append(scalar(value, fmt.format_str if fmt else ''))
                yield output
        finally:
            book.release_resources()


def tabular(extension, content, sheet, header_at=None):
    generated = sheet_rows(extension, content, sheet)
    try:
        head = []
        for row, cells in enumerate(generated, 1):
            if row > MAX_ROWS + 30 or len(cells) > 500:
                raise BadRequest('ไฟล์เกิน 100,000 แถวหรือ 500 คอลัมน์')
            if row <= 30:
                head.append((row, cells))
                if row != 30:
                    continue
            if row == 30:
                header, rows = find_header(head, header_at)
                yield header
                yield from rows
            elif any(cells):
                yield row, cells
        if len(head) < 30:
            header, rows = find_header(head, header_at)
            yield header
            yield from rows
    except csv.Error as exc:
        raise BadRequest('โครงสร้าง CSV ไม่ถูกต้อง') from exc
    finally:
        generated.close()


def find_header(head, header_at):
    nonempty = [(row, cells) for row, cells in head if any(cells)]
    if not nonempty:
        raise BadRequest('ไม่พบแถวข้อมูล')
    if header_at is not None:
        requested = next((pair for pair in nonempty if pair[0] == header_at), None)
        if not requested:
            raise BadRequest('แถวหัวตารางไม่ถูกต้อง (1–30)')
    else:
        requested = max(nonempty, key=lambda pair: len(default_mapping(pair[1])))
    row, headers = requested
    return (row, headers), [(r, cells) for r, cells in nonempty if r > row]


def map_row(cells, headers, mapping, sheet, is_eec):
    raw = {}
    for i, value in enumerate(cells):
        name = headers[i] if i < len(headers) and headers[i] else f'คอลัมน์ {i+1}'
        if name in raw:
            name = f'{name} [{i+1}]'
        raw[name] = value
    data = {key: cells[index] if index < len(cells) else '' for key, index in mapping.items()}
    item = {key[5:]: data.pop(key) for key in list(data) if key.startswith('item.')}
    if any(item.values()):
        data['items'] = [item]
    service = data.get('service', '')
    if not service:
        service = 'Transport' if is_eec and 'domestic' in raw.get('Distribution Channel', '').lower() else 'Unclassified'
    aliases = {'ขนส่ง': 'Transport', 'นำเข้า': 'Import', 'ส่งออก': 'Export', 'ยังไม่จำแนก': 'Unclassified'}
    data['service'] = aliases.get(service) or next((kind for kind in TYPES if kind.casefold() == str(service).casefold()), service)
    return data, raw


def check_mapping(mapping, headers):
    valid = FIELDS | {'service'} | {f'item.{key}' for key in GROUPS['item']}
    if not isinstance(mapping, dict) or any(key not in valid or type(index) is not int or not 0 <= index < len(headers)
                                           for key, index in mapping.items()):
        raise BadRequest('การจับคู่คอลัมน์ไม่ถูกต้อง')
    return mapping

