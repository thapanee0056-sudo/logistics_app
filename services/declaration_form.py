"""Compact customs draft layout shared by print, preview and download."""
import base64
import io
import unicodedata
from html import escape

import pymupdf
from werkzeug.exceptions import BadRequest

from services.document_export import CSS, DRAFT, SAMPLE, display, font_archive, map_thai_glyphs

MM = 72 / 25.4
STYLE = CSS + """
body{font-size:8pt;line-height:1.13}
h1{font-size:12pt;color:#17382b;text-align:center;margin:0 0 2pt}
p{margin:0 0 2pt}.center{text-align:center}.notice{text-align:center;color:#793019;font-weight:bold}
table{border-collapse:collapse;width:100%;margin:0;border:.6pt solid #43866b}
td,th{border:.6pt solid #43866b;padding:2pt 3pt;vertical-align:top;overflow-wrap:anywhere}
th{background:#edf5ef;color:#234c39}.label{font-size:7.75pt;color:#234c39}
"""
TITLES = {
    'import-declaration':('Import','ใบขนสินค้าขาเข้า (ฉบับร่าง)','Import Declaration Draft','ผู้นำเข้า','วันที่นำเข้า','ท่าหรือสนามบินนำเข้า'),
    'export-declaration':('Export','ใบขนสินค้าขาออก (ฉบับร่าง)','Export Declaration Draft','ผู้ส่งออก','วันที่ส่งออก','ท่าหรือสนามบินส่งออก'),
}


def text(value):
    return escape(display(value)).replace('\n','<br>')


def label(name, value):
    return '<span class="label">'+escape(name)+'</span><br>'+text(value)


def cell(body, colspan=1, rowspan=1, width=None):
    size = f' style="width:{width}%"' if width else ''
    return f'<td colspan="{colspan}" rowspan="{rowspan}"{size}>{body}</td>'


def line(*cells):
    return '<tr>'+''.join(cells)+'</tr>'


def table(rows):
    return '<table>'+''.join(rows)+'</table>'


def join(*values):
    return ' · '.join(display(value) for value in values if value not in (None,''))


def upper(job, direction):
    _,_,_,party,customs_date,port_label = direction
    get = job.get
    party_info = label(party,get('customer'))+'<br>'+label('ที่อยู่',get('customerAddress'))
    party_info += '<br>'+label('เลขประจำตัวผู้เสียภาษี',get('customerTaxId'))+'<br>'+label('รหัสลูกค้า',get('customerCode'))
    broker = label('ตัวแทนออกของ',get('customsBroker'))+'<br>'+label('ติดต่อ',join(get('contact'),get('phone'),get('email')))
    invoice = label('Invoice / วันที่',join(get('invoice'),get('invoiceDay')))+'<br>'+label('เลขตราส่ง HAWB / MAWB / B/L',join(get('hawb'),get('mawb'),get('billOfLading')))
    routing = label('เที่ยวบิน / เรือ',get('flight'))+'<br>'+label(customs_date,get('customsDay'))+'<br>'+label('รูปแบบขนส่ง / Incoterms',join(get('mode'),get('incoterm')))
    parcel = label('เครื่องหมายและเลขหมายหีบห่อ',get('shippingMarks'))+'<br>'+label('จำนวนหีบห่อ',join(get('packages'),get('packageUnit')))
    rows = [
        line(cell(label('Job ID / Shipment',join(get('jobCode'),get('shipment'))),width=58),
             cell(label('ประเภทใบขนสินค้า',direction[1]),width=26),
             cell(label('เลขที่ใบขนสินค้า',get('declaration')),width=16)),
        line(cell(party_info,rowspan=4),cell('รายการภาษีอากร'),cell('ยอดชำระ '+text(get('taxCurrency')))),
        line(cell('อากรขาเข้า'),cell(text(get('duty')))),
        line(cell('ภาษีสรรพสามิต'),cell(text(get('exciseTax')))),
        line(cell('ภาษีเพื่อมหาดไทย'),cell(text(get('municipalTax')))),
        line(cell(broker,rowspan=3),cell('ภาษีมูลค่าเพิ่ม'),cell(text(get('vat')))),
        line(cell('ภาษีและค่าธรรมเนียมอื่น'),cell(text(get('otherTax')))),
        line(cell('<b>ภาษีอากรรวม</b>'),cell('<b>'+text(get('tax'))+'</b>')),
        line(cell(invoice,rowspan=2),cell(label('เลขที่บัญชีราคาสินค้า',get('invoice')),2)),
        line(cell(label('ประเทศต้นทาง',get('originCountry'))),cell(label('ประเทศปลายทาง',get('destinationCountry')))),
        line(cell(routing,rowspan=2),cell(label(port_label,get('airport') or get('dischargePort' if direction[0]=='Import' else 'loadingPort')),2)),
        line(cell(label('สถานที่ตรวจปล่อย',get('releaseLocation')),2)),
        line(cell(parcel),cell(label('สกุลเงิน / อัตราแลกเปลี่ยน',join(get('currency'),get('exchangeRate'))),2)),
    ]
    return table(rows)


ITEM_HEAD = '<th width="7%">ลำดับ</th><th width="20%">พิกัด / สถิติ</th><th width="23%">ราคา / อากร</th><th width="25%">รายละเอียดสินค้า</th><th width="25%">ปริมาณ / น้ำหนัก</th>'


def item_rows(item):
    g = item.get
    return (
        line(cell(text(g('itemNo')),rowspan=3),
             cell(label('HS Code',g('hsCode'))),
             cell(label('ราคาของต่างประเทศ',join(g('value'),g('currency')))),
             cell(label('รายละเอียดสินค้า',g('description')),rowspan=2),
             cell(label('จำนวน / หน่วย',join(g('quantity'),g('unit')))))+
        line(cell(label('รหัสสถิติ / หน่วย',g('statisticalCode'))),
             cell(label('ราคาของ (บาท)',g('valueTHB'))),
             cell(label('น้ำหนักสุทธิ (kg)',g('netWeight'))))+
        line(cell(label('รหัสสิทธิพิเศษ',g('privilegeCode'))),
             cell(label('อัตราอากร / อากรที่ชำระ',join(g('dutyRate'),g('dutyAmount')))+'<br>'+
                  label('ค่าธรรมเนียม / ภาษีอื่น',join(g('fee'),g('otherTax')))),
             cell(label('Brand / ประเทศกำเนิด',join(g('brand'),g('originCountry')))+'<br>'+
                  label('Invoice Reference',g('invoiceReference'))),
             cell(label('ฐาน VAT / VAT',join(g('vatBase'),g('vat')))))
    )


def totals(job, items):
    sums = {}
    if items and all(isinstance(item.get('quantity'),(int,float)) and item.get('unit') for item in items):
        for item in items:
            unit = item['unit']
            sums[unit] = sums.get(unit,0)+item['quantity']
    qty = join(*(f'{display(value)} {unit}' for unit,value in sums.items()))
    cells = [
        ('มูลค่าสินค้ารวม',join(job.get('goodsValue'),job.get('currency'))),('จำนวนสินค้ารวม',qty),
        ('จำนวนหีบห่อรวม',join(job.get('packages'),job.get('packageUnit'))),('น้ำหนักสุทธิ / น้ำหนักรวม (kg)',join(job.get('netWeight'),job.get('weight'))),
        ('อากรรวม',job.get('duty')),('VAT รวม',job.get('vat')),('ภาษีอากรรวม',job.get('tax')),('สกุลเงินภาษี',job.get('taxCurrency')), ('ราคาศุลกากร / Customs Value',job.get('customsValue'))
    ]
    return '<p><b>ยอดรวมทั้งเอกสาร</b></p>'+table([line(*(cell(label(*pair)) for pair in cells[i:i+4])) for i in (0,4,8)])


def declaration_pdf(kind, job, dataset):
    direction = TITLES[kind]
    if job.get('service') != direction[0]:
        raise BadRequest('ประเภทใบขนไม่ตรงกับประเภทงาน')
    page = pymupdf.Rect(0,0,210*MM,297*MM)
    margin = 7*MM
    right, bottom = page.width-margin, page.height-13*MM
    archive,faces = font_archive()
    output = io.BytesIO()
    writer = pymupdf.DocumentWriter(output,'compress,compress-fonts,garbage=3')
    raw_items = job.get('items')
    items = [item for item in raw_items if isinstance(item,dict)] if isinstance(raw_items,list) else []
    items_for_paging = list(items)
    products = [item_rows(item) for item in items] or [line(cell('—',5))]
    now_page,device = 0,None
    cursor = margin

    def fitted(html, y, end):
        if y>=end:
            return None,y
        story = pymupdf.Story(html,user_css=STYLE,archive=archive)
        more, box = story.place(pymupdf.Rect(margin,y,right,end))
        return (None,y) if more or box[2]>right+1 else (story,box[3]+4)

    def place(html):
        nonlocal cursor
        fragment,new_y = fitted(html,cursor,bottom)
        if fragment is None:
            raise BadRequest('ข้อความบางช่องยาวเกินพื้นที่ใบขน A4')
        fragment.draw(device)
        cursor = new_y

    def next_page():
        nonlocal device,now_page,cursor
        if device is not None:
            writer.end_page()
        device = writer.begin_page(page)
        now_page += 1
        cursor = margin
        heading = f'<h1>{text(direction[1])}</h1><p class="center">{text(direction[2])}</p>'
        if now_page==1:
            info = join(job.get('companyName'),job.get('companyContact'))
            if info:
                heading = '<p class="center">'+text(info)+'</p>'+heading
        else:
            heading += '<p class="center">ใบต่อ · '+text(join(job.get('declaration'),job.get('jobCode')))+'</p>'
        heading += '<p class="notice">'+DRAFT+'</p>'
        if dataset=='demo':
            heading += '<p class="notice">'+SAMPLE+'</p>'
        place(heading)
        footer,_ = fitted(f'<p class="center">หน้า / Page {now_page}</p>',bottom+6,page.height-margin+2)
        footer.draw(device)

    try:
        next_page()
        place(upper(job,direction))
        offset = 0
        items_on_page = False
        while offset<len(products):
            number = min(10,len(products)-offset)
            while number:
                html = '<p><b>รายการสินค้า / Items</b></p><table><thead><tr>'+ITEM_HEAD+'</tr></thead><tbody>'+''.join(products[offset:offset+number])+'</tbody></table>'
                group,y = fitted(html,cursor,bottom)
                if group:
                    group.draw(device)
                    cursor = y
                    offset += number
                    items_on_page = True
                    break
                number -= 1
            if offset<len(products):
                if not items_on_page and now_page>1:
                    item = items_for_paging[offset]
                    description = item.get('description') or ''
                    if len(description)<80:
                        raise BadRequest('รายละเอียดสินค้าหนึ่งรายการยาวเกินพื้นที่ A4')
                    cut = len(description)//2
                    while cut<len(description) and unicodedata.combining(description[cut]):
                        cut += 1
                    first = dict(item,description=description[:cut])
                    following = {'itemNo':join(item.get('itemNo'),'ต่อ'), 'description':description[cut:]}
                    items_for_paging[offset:offset+1] = [first,following]
                    products[offset:offset+1] = [item_rows(first),item_rows(following)]
                    continue
                next_page()
                items_on_page = False
        summary = totals(job,items)
        if fitted(summary,cursor,bottom)[0] is None:
            next_page()
        place(summary)
        writer.end_page()
    finally:
        writer.close()
    return map_thai_glyphs(output.getvalue(),faces)


def preview_pages(content):
    with pymupdf.open(stream=content,filetype='pdf') as document:
        for page in document:
            pixels = page.get_pixmap(dpi=165,alpha=False)
            yield base64.b64encode(pixels.tobytes('png')).decode('ascii')

