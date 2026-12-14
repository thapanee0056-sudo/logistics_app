"""Coordinate readers for customs forms and shipment tables."""
import re
from collections import defaultdict

from services.jobs import iso_date, number

HS = re.compile(r'\d{4}\.\d{2}\.\d{2}')
NUMBER = r'[+-]?\d+(?:,\d{3})*(?:\.\d+)?'
AMOUNT = re.compile(NUMBER)
PRINTED_DATE = re.compile(r'(\d{2})[-/](\d{2})[-/](\d{4})')
MISSING = {'', '-', '—', 'n/a', 'not provided'}


def words(page):
    """Normalize positions to the width of the A4 form master."""
    scale = 595.28 / (page.rect.height if page.rotation % 180 else page.rect.width)
    return [(x*scale, y*scale, right*scale, text) for x,y,right,_,text,*_ in page.get_text('words')]


def box(points, x0, x1, y0, y1):
    points = sorted((point for point in points if x0 <= point[0] < x1 and y0 <= point[1] < y1),
                    key=lambda point:point[0])
    return ' '.join(point[3] for point in points)


def visual_rows(points):
    rows = []
    for point in sorted(points,key=lambda p:p[1]):
        if not rows or point[1] - rows[-1][0][1] > 3.5:
            rows.append([])
        rows[-1].append(point)
    return [sorted(row,key=lambda p:p[0]) for row in rows]


def cells(row):
    result = []
    right = None
    for x,_,end,text in row:
        if right is None or x-right > 13:
            result.append((x,text))
        else:
            start,value = result[-1]
            result[-1] = start,(value+' '+text)
        right = end if right is None else max(right,end)
    return result


def clean_text(value):
    return value.strip() if value.strip().lower() not in MISSING else None


def amount(text):
    raw = re.sub(r'\s*(?:THB|บาท|KGS?|KGM)\s*$', '', text.strip(), flags=re.I)
    return number(raw) if AMOUNT.fullmatch(raw) else None


def printed_date(value):
    date = iso_date(value)
    if date:
        return date
    match = PRINTED_DATE.fullmatch(value)
    if match:
        day,month,year = map(int,match.groups())
        return iso_date(f'{year-543 if year>=2400 else year:04d}-{month:02d}-{day:02d}')
    return None


def present(values):
    return {key:value for key,value in values.items() if value is not None and value != ''}


def trendlink_items(points, currency):
    result = []
    starts = sorted((point for point in points if 34 <= point[0] <= 75 and HS.fullmatch(point[3])),
                    key=lambda p:p[1])
    for index,(_,y,_,code) in enumerate(starts):
        limit = starts[index+1][1] if index+1<len(starts) else y+100

        def read(x0,x1,top,bottom):
            return box(points,x0,x1,y+top,min(y+bottom,limit))

        item_no = read(23,36,29,40)
        if not item_no.isdecimal():
            continue
        qty = re.fullmatch(rf'({NUMBER})\s+([A-Z][A-Z0-9]{{1,5}})',read(206,278,41,49))
        net = amount(read(110,175,45,56))
        duty_rate = read(174,205,20,29).removesuffix('%').strip()
        description = ' / '.join(filter(None,[read(276,415,43,52),read(276,415,53,63)]))
        origin = read(543,572,34,43)
        result.append(present({
            'itemNo':item_no, 'hsCode':code, 'description':description,
            'quantity':number(qty[1]) if qty else None, 'unit':qty[2] if qty else None,
            'netWeight':net, 'value':amount(read(96,174,-3,4)), 'currency':currency,
            'originCountry':origin if re.fullmatch(r'[A-Z]{2}',origin) else None,
            'dutyRate':amount(duty_rate), 'dutyAmount':amount(read(207,284,19,26)),
        }))
    return result, len(starts)


def trendlink(pages):
    """Accord Pilot declaration form used by the supplied TRENDLINK drafts.

    The first-page payment box and the final cumulative box have different
    meanings: use payment amounts for tax, and never sum page carry-forwards.
    """
    first = pages[0]
    cover = lambda a,b,c,d: box(first,a,b,c,d)
    last = pages[-1]
    footer = lambda a,b,c,d: box(last,a,b,c,d)
    invoice = cover(362,423,232,244)
    rate = re.search(rf'\b([A-Z]{{3}})\s*=\s*({NUMBER})\s+([A-Z]{{3}})\b',cover(465,558,372,385))
    currency = rate[1] if rate else None
    parcels = re.fullmatch(r'(\d+)\s+([A-Za-z]+)',cover(195,272,327,337))
    airport = cover(275,398,357,369)
    customs_value = amount(footer(110,175,695,705))
    goods = footer(111,176,662,671)
    goods_total = re.fullmatch(rf'([A-Z]{{3}})\s+({NUMBER})',goods)
    net_weight = amount(footer(111,174,721,733))
    gross_weight = amount(footer(109,174,736,747))
    insurance = re.search(rf'\bIns\.\s*([A-Z]{{3}})\s+({NUMBER})\b',footer(188,300,729,741))
    payment_tax = amount(cover(390,487,203,214))
    final_tax = amount(footer(500,569,719,728))
    item_pages = [trendlink_items(page,currency) for page in pages]
    items = [item for group,_ in item_pages for item in group]
    total_anchors = sum(count for _,count in item_pages)
    warnings = []
    if len(items) != total_anchors:
        warnings.append('บางบรรทัดพิกัดสินค้าไม่มีลำดับรายการที่อ่านได้ กรุณาตรวจสอบกับต้นฉบับ')
    if payment_tax is not None and final_tax is not None and abs(payment_tax-final_tax) > .005:
        warnings.append('ยอดภาษีที่ต้องชำระหน้าแรกต่างจากยอดคำนวณท้ายใบขน แสดงยอดจากช่องที่ต้องชำระ กรุณาตรวจสอบ')
    footer_term = footer(48,96,693,705)
    mode = 'Air' if 'สนามบิน' in airport or 'airport' in airport.casefold() else None
    return present({
        'invoice':invoice if re.fullmatch(r'(?:CL|STCI)\d{10}',invoice) else None,
        'invoiceDay':printed_date(cover(424,485,232,244)),
        'customsDay':printed_date(cover(209,276,287,299)),
        'flight':cover(25,95,287,299) if mode else None,
        'mode':mode, 'airport':airport if mode else None, 'dischargePort':airport if not mode else None,
        'originCountry':cover(274,400,334,345),
        'packages':number(parcels[1]) if parcels else None, 'packageUnit':parcels[2] if parcels else None,
        'currency':currency, 'taxCurrency':rate[3] if rate else 'THB',
        'exchangeRate':number(rate[2]) if rate else None,
        'incoterm':footer_term if re.fullmatch(r'EXW|FCA|FAS|FOB|CFR|CIF|CPT|CIP|DAP|DPU|DDP',footer_term) else None,
        'customsValue':customs_value, 'goodsValue':number(goods_total[2]) if goods_total and goods_total[1]==currency else None,
        'insurance':number(insurance[2]) if insurance and insurance[1]==currency else None,
        'weight':gross_weight, 'netWeight':net_weight,
        'duty':amount(cover(390,487,90,102)), 'vat':amount(cover(390,487,158,170)),
        'otherTax':amount(cover(390,487,180,192)), 'tax':payment_tax,
        'items':items,
    }), warnings


COLUMNS = {
    'itemNo': r'#|(?:Item|Line)(?:\s*(?:No\.?|Number))?|ลำดับ(?:ที่)?',
    'hsCode': r'HS(?:\s*Code)?|พิกัด(?:ศุลกากร)?|ประเภทพิกัด',
    'description': r'(?:Product\s+)?Description(?: of Goods)?|สินค้า|รายละเอียดสินค้า|ชนิดของ',
    'quantity': r'Qty\.?|Quantity|ปริมาณ|จำนวน',
    'unit': r'UOM|Unit|หน่วย',
    'packages': r'Pkgs\.?|Packages|จำนวนหีบห่อ',
    'weight': r'(?:Gross\s+)?(?:Weight(?:\s*\(kg\))?|kg)|น้ำหนัก(?:รวม)?',
    'unitPrice': r'Unit\s+(?:Price|[A-Z]{3})|ราคาต่อหน่วย',
    'value': r'(?:Total\s+)?Value(?:\s+[A-Z]{3})?|มูลค่า(?:รวม)?',
}


def shipment_table(rows):
    """Read item columns by their printed headings, including tables without rules."""
    headers = []
    items, totals = [], []
    for row in rows:
        columns = [(x,key,text) for x,text in cells(row) for key,pattern in COLUMNS.items()
                   if re.fullmatch(pattern,text,re.I)]
        keys = {key for _,key,_ in columns}
        if 'description' in keys and len(keys)>=3 and keys & {'itemNo','hsCode','quantity'}:
            headers = columns
            continue
        if not headers:
            continue
        data = {}
        for i,(x,key,_) in enumerate(headers):
            # Allow digits and text aligned slightly to the left of the heading.
            end = headers[i+1][0]-7 if i+1<len(headers) else 595.28
            data[key] = box(row,x-7,end,-1,1000)
        if (data.get('description','').upper() in ('TOTAL','GRAND TOTAL','รวม','รวมทั้งสิ้น')):
            totals.append((amount(data.get('packages','')),amount(data.get('weight',''))))
            headers = []
            continue
        if not (data.get('itemNo','').isdecimal() or re.fullmatch(r'\d{4}(?:\.?\d{2}){1,3}',data.get('hsCode',''))):
            # A section title or subtotal ends this table; another header may restart it.
            if re.match(r'^\d{2}\s+[A-Z ]{6,}', ' '.join(point[3] for point in row)):
                headers = []
            continue
        qty = re.fullmatch(rf'({NUMBER})(?:\s+([A-Za-z0-9]+))?',data.get('quantity',''))
        if qty:
            data['quantity'] = number(qty[1])
            if qty[2] and not data.get('unit'):
                data['unit'] = qty[2]
        else:
            data.pop('quantity',None)
        for key in ('packages','weight','unitPrice','value'):
            data[key] = amount(data.get(key,''))
        currency = next((match[1] for _,key,title in headers if key in ('value','unitPrice')
                         and (match := re.search(r'\s([A-Z]{3})$',title))),None)
        data['currency'] = currency
        items.append(present(data))
    return items,totals

