import re

import pymupdf
from werkzeug.exceptions import BadRequest

from services.customs_layout import (amount, cells, clean_text, printed_date, shipment_table, trendlink,
                                     visual_rows, words)
from services.jobs import DATES, NUMBERS

LABELS = {
    'companyName': r'Issuing Company|บริษัทผู้ออกเอกสาร',
    'billOfLading': r'Bill of Lading(?:\s*(?:No\.?|Number))?|B/L(?:\s*No\.?)?',
    'jobCode': r'Job ID|เลขที่งาน', 'day': r'Job received|วันที่รับงาน',
    'customerCode': r'Customer ID|รหัสลูกค้า', 'shipment': r'Shipment(?: No\.?| Number)?|เลข Shipment',
    'status': r'(?:Job )?Status|สถานะงาน',
    'invoiceDay': r'Invoice Date|วันที่อินวอยซ์',
    'airport': r'Airport|สนามบิน', 'loadingPort': r'Port of Loading|ท่าต้นทาง',
    'dischargePort': r'Port of Discharge|ท่าปลายทาง',
    'goodsValue': r'Invoice Value|Goods Value|มูลค่าสินค้า',
    'origin': r'Pickup Location|จุดรับสินค้า', 'destination': r'Delivery Location|จุดส่งสินค้า',
    'invoice': r'Invoice(?:\s*(?:No\.?|Number))?|เลขที่อินวอยซ์|เลขที่ Invoice',
    'declaration': r'Declaration(?:\s*(?:No\.?|Number))?|เลขที่ใบขนสินค้า',
    'customer': r'Importer(?: Name)?|Exporter(?: Name)?|Customer(?: Name)?|ชื่อผู้นำเข้า|ชื่อผู้ส่งออก',
    'originCountry': r'Country of Origin|Origin|ประเทศกำเนิด|ประเทศกําเนิด',
    'destinationCountry': r'Destination Country|Country of Destination|Destination|ประเทศปลายทาง',
    'flight': r'Flight(?:\s*(?:No\.?|Number))?|Vessel(?: Name)?|เที่ยวบิน',
    'hawb': r'HAWB|HBL', 'mawb': r'MAWB|MBL',
    'incoterm': r'Incoterms?(?:\s*2020)?', 'mode': r'Transport Mode|Mode of Transport|Mode',
    'packages': r'(?:Total )?Packages|จำนวนหีบห่อ', 'weight': r'Gross Weight|น้ำหนักรวม',
    'netWeight': r'Net Weight|น้ำหนักสุทธิ', 'currency': r'Invoice Currency|Currency|สกุลเงิน',
    'taxCurrency': r'(?:Customs|Tax) Currency', 'exchangeRate': r'Exchange Rate|อัตราแลกเปลี่ยน',
    'customsValue': r'Customs Value|ราคาศุลกากร', 'duty': r'Import Duty|อากรขาเข้า',
    'vat': r'VAT(?: Amount)?|ภาษีมูลค่าเพิ่ม', 'tax': r'Total Tax|ภาษีอากรรวม',
    'etd': r'ETD', 'eta': r'ETA', 'customsDay': r'Declaration Date|วันที่ใบขน|วันนำเข้า|วันส่งออก',
}
TRANSPORT_LABELS = {
    'delivery': r'D/O|Delivery Order(?: No\.?| Number)?|เลขที่ D/O',
    'carrier': r'Carrier|Transport Company|บริษัทขนส่ง',
    'plate': r'License Plate|Vehicle Plate|ทะเบียนรถ',
    'driver': r'Driver(?: Name)?|คนขับ|ชื่อคนขับ',
    'route': r'Route(?: Code)?|เส้นทาง|รหัสเส้นทาง',
    'pickupDay': r'Pickup Date|วันที่นัดรับสินค้า',
    'deliveryDay': r'Delivery Date|วันที่จัดส่ง',
    'due': r'Bill Return Due(?: Date)?|กำหนดคืนบิล',
    'returned': r'Bill Returned(?: Date)?|วันที่รับบิล',
}
ITEM_LABELS = {
    'companyName': r'Issuing Company|บริษัทผู้ออกเอกสาร',
    'billOfLading': r'Bill of Lading(?:\s*(?:No\.?|Number))?|B/L(?:\s*No\.?)?',
    'jobCode': r'Job ID|เลขที่งาน', 'day': r'Job received|วันที่รับงาน',
    'customerCode': r'Customer ID|รหัสลูกค้า', 'shipment': r'Shipment(?: No\.?| Number)?|เลข Shipment',
    'status': r'(?:Job )?Status|สถานะงาน',
    'invoiceDay': r'Invoice Date|วันที่อินวอยซ์',
    'airport': r'Airport|สนามบิน', 'loadingPort': r'Port of Loading|ท่าต้นทาง',
    'dischargePort': r'Port of Discharge|ท่าปลายทาง',
    'goodsValue': r'Invoice Value|Goods Value|มูลค่าสินค้า',
    'origin': r'Pickup Location|จุดรับสินค้า', 'destination': r'Delivery Location|จุดส่งสินค้า','hsCode': r'HS Code|พิกัดศุลกากร',
               'description': r'Product Description|Description of Goods|รายละเอียดสินค้า'}


def labeled(text, labels):
    match = re.search(rf'^[ \t]*(?:{labels})[ \t]*(?:[:：][ \t]*|\t+|[ ]{{2,}})([^\r\n]+)', text, re.I | re.M)
    return match[1].strip() if match else ''


def field_value(key, value):
    value = clean_text(value)
    if value is None:
        return None
    if key in NUMBERS:
        value = re.sub(r'\s+(?:USD|CNY|pcs|ctn|cartons?)$', '', value, flags=re.I)
        return amount(value)
    if key in DATES:
        return printed_date(value)
    if key=='status' and len(value)>120:
        return None
    return value


def positioned_fields(pages, fields=LABELS):
    labels = {key:re.compile(rf'(?:{label})(?:\s*\([A-Z]{{3}}\))?\s*[:：]?',re.I)
              for key,label in fields.items()}
    matches = {}
    for page in pages:
        for row in page:
            parts = cells(row)
            for (_,label),(_,value) in zip(parts,parts[1:]):
                key = next((key for key,pattern in labels.items() if pattern.fullmatch(label)),None)
                if not key or any(pattern.fullmatch(value) for pattern in labels.values()):
                    continue
                if (cleaned := field_value(key,value)) is not None:
                    matches.setdefault(key,[]).append(cleaned)
    return matches


def extract(content):
    if not content.startswith(b'%PDF-'):
        raise BadRequest('โครงสร้าง PDF ไม่ถูกต้อง')
    try:
        with pymupdf.open(stream=content, filetype='pdf') as document:
            if document.needs_pass or len(document) > 200:
                raise BadRequest('PDF ต้องไม่ติดรหัสผ่านและมีไม่เกิน 200 หน้า')
            texts = [page.get_text(sort=True) for page in document]
            pages = [words(page) for page in document]
            text = '\n'.join(texts)
    except BadRequest:
        raise
    except Exception as exc:
        raise BadRequest('เปิด PDF ไม่ได้') from exc
    if len(text) > 1_000_000:
        raise BadRequest('ข้อความใน PDF เกินขนาดที่รองรับ')
    arranged = [visual_rows(page) for page in pages]
    spatial = positioned_fields(arranged)
    row = {}
    for key, label in LABELS.items():
        value = (spatial.get(key) or [field_value(key,labeled(text,label))])[0]
        if value is not None:
            row[key] = value
    warnings = []
    unreadable = [i for i,page in enumerate(pages,1) if not page]
    if unreadable:
        warnings.append('ไม่พบข้อความที่อ่านได้ในหน้า '+', '.join(map(str,unreadable)))
    profile = 'text'
    declarations = set(spatial.get('declaration',[]))
    declarations.update(match[1] for match in re.finditer(
        r'^\s*(?:Declaration(?:\s*(?:No\.?|Number))?|เลขที่ใบขนสินค้า)\s*[:：]\s*(\S+)', text, re.I | re.M))
    is_trendlink = bool(re.search(r'\bTRENDLINK\b',text,re.I))
    # Existing TRENDLINK identifiers are recognized only when they occur in the text.
    if is_trendlink:
        declarations.update(re.findall(r'\bDTCA\d+\b',text,re.I))
        if all(marker in texts[0] for marker in ('ประเภทพิกัด','รหัสสถิติ','ราคาของ')):
            positioned,warnings_from_form = trendlink(pages)
            row.update(positioned)
            warnings.extend(warnings_from_form)
            profile = 'trendlink'
        for key, pattern in {'declaration': r'\bDTCA\d+\b', 'invoice': r'\b(?:CL|STCI)\d{10}\b',
                             'hawb': r'\bCLA\d+\b'}.items():
            match = re.search(pattern, text)
            if match and key not in row:
                row[key] = match[0]
        customer = re.search(r'TRENDLINK\s+CORPORATION\s+COMPANY\s+LIMITED', text, re.I)
        if customer and 'customer' not in row:
            row['customer'] = ' '.join(customer[0].split())
    directions = [
        service for service,pattern in (
            ('Import',r'ใบขนสินค้าขาเข้า|^\s*Import (?:(?:Customs )?Declaration|Shipment Summary)\s*$'),
            ('Export',r'ใบขนสินค้าขาออก|^\s*Export (?:(?:Customs )?Declaration|Shipment Summary)\s*$')
        ) if re.search(pattern,text,re.I | re.M)
    ]
    row['service'] = directions[0] if len(directions)==1 else 'Unclassified'
    if not directions and re.search(
            r'^[ \t]*(?:Transport(?:ation)? (?:Job Order|Shipment Summary)|ใบสั่งงานขนส่ง(?:[ \t]*/[ \t]*Transport Job Order)?)[ \t]*$',
            text, re.I | re.M):
        row['service'] = 'Transport'
        transport = positioned_fields(arranged, LABELS | TRANSPORT_LABELS)
        for key, label in TRANSPORT_LABELS.items():
            value = (transport.get(key) or [field_value(key, labeled(text, label))])[0]
            if value is not None:
                row[key] = value
    blocked = len({d.upper() for d in declarations})>1 or len(directions)>1
    if blocked:
        warnings.append('พบหลายใบขนหรือหลายประเภทงานใน PDF เดียว กรุณาแยกไฟล์ก่อนนำเข้า')
    elif row['service']=='Unclassified':
        warnings.append('ยังจำแนกประเภทงานไม่ได้ กรุณาเลือกประเภทงานจากเอกสารต้นฉบับ')
    if profile!='trendlink':
        table_items, totals = [], []
        for page in arranged:
            found, subtotals = shipment_table(page)
            table_items.extend(found)
            totals.extend(subtotals)
        if table_items:
            row['items'] = table_items
            profile = 'table'
        if len(totals)==1:
            for key,value in zip(('packages','weight'),totals[0]):
                if value is not None:
                    row.setdefault(key,value)
    if row.get('items'):
        # Exact repeats can occur in duplicated continuation pages. Item
        # numbers remain part of the key, so equal HS codes do not merge.
        row['items'] = [dict(item) for item in dict.fromkeys(tuple(sorted(item.items())) for item in row['items'])]
    if not row.get('day') and row['service'] in ('Import','Export'):
        warnings.append('ต้นฉบับไม่มีวันที่รับงาน กรุณาระบุวันที่รับงานในฟอร์มหากต้องการกรองรายงานตามวัน')
    positions = list(re.finditer(r'^[ \t]*(?:HS Code|พิกัดศุลกากร)[ \t]*(?:[:：]|\t+|[ ]{2,})', text, re.I | re.M))
    items = []
    for index, match in enumerate(positions):
        section = text[match.start():positions[index+1].start() if index+1 < len(positions) else len(text)]
        item = {key: value for key, label in ITEM_LABELS.items() if (value := labeled(section, label))}
        if item:
            items.append(item)
    if items and not row.get('items') and profile=='text':
        row['items'] = items
    if not row.get('items') and row['service'] in ('Import','Export'):
        warnings.append('ยังอ่านรายการสินค้าไม่ได้ กรุณาเทียบรายการกับไฟล์ต้นฉบับ')
    if profile in ('trendlink','table') and not row.get('taxCurrency'):
        tax_units = re.findall(r'(?:Customs value|Import duty|Total tax)\s*\(([A-Z]{3})\)',text,re.I)
        if len({unit.upper() for unit in tax_units})==1:
            row['taxCurrency'] = tax_units[0].upper()
    return row, text, {'pages':len(pages),'profile':profile,'warnings':warnings,'blocked':blocked}

