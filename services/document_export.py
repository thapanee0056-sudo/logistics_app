"""Build printable logistics documents from the selected workspace records."""
import hashlib
import io
import os
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from html import escape
from pathlib import Path

import pymupdf
from werkzeug.exceptions import BadRequest, ServiceUnavailable


DRAFT = 'DRAFT — NOT AN OFFICIAL CUSTOMS DECLARATION'
SAMPLE = 'SAMPLE — FOR DEMONSTRATION ONLY'
JOB_TYPES = {
    'import-declaration': ('Import Declaration Draft', 'ใบขนสินค้าขาเข้าฉบับร่าง', 'Import'),
    'export-declaration': ('Export Declaration Draft', 'ใบขนสินค้าขาออกฉบับร่าง', 'Export'),
    'operations': ('Operations Job Order', 'ใบสั่งงานฝ่ายปฏิบัติการ', None),
    'sop': ('SOP Checklist Report', 'รายงานขั้นตอนการดำเนินงาน', None),
}


@dataclass
class Section:
    title: str
    rows: list
    headers: tuple = ()


@dataclass
class Document:
    title: str
    subtitle: str
    dataset: str
    sections: list
    draft: bool = False
    landscape: bool = False

    @property
    def notices(self):
        return [notice for enabled, notice in ((self.draft,DRAFT),(self.dataset=='demo',SAMPLE)) if enabled]


def display(value):
    if value is None or value == '':
        return '—'
    if isinstance(value,float):
        return f'{value:,.8f}'.rstrip('0').rstrip('.')
    return str(value)


def field(label, value):
    return f'{label}\n{display(value)}'


def grid(title, data, fields, width=3):
    values = [field(label,data.get(key)) for key,label in fields]
    return Section(title,[values[i:i+width] for i in range(0,len(values),width)])


def tagged(value, unit):
    if value in (None,''):
        return None
    return ' '.join(filter(None,(display(value),unit)))


def declaration(job):
    common = [
        ('companyName','บริษัท / Company'),('customer','ลูกค้า / Customer'),('customerCode','รหัสลูกค้า / Customer ID'),
        ('declaration','เลขที่ใบขน / Declaration'),('jobCode','Job ID'),('shipment','Shipment'),
        ('invoice','Invoice'),('invoiceDay','วันที่ Invoice'),('customsDay','วันที่นำเข้า–ส่งออก'),
    ]
    routing = [
        ('originCountry','ประเทศต้นทาง / Origin'),('destinationCountry','ประเทศปลายทาง / Destination'),('mode','Transport Mode'),
        ('hawb','HAWB / HBL'),('mawb','MAWB / MBL'),('billOfLading','Bill of Lading'),
        ('flight','เที่ยวบินหรือเรือ / Flight or Vessel'),('airport','สนามบิน / Airport'),('incoterm','Incoterms'),
        ('loadingPort','Port of Loading'),('dischargePort','Port of Discharge'),('booking','Booking Reference'),
        ('etd','ETD'),('eta','ETA'),('packagesText','หีบห่อ / Packages'),
        ('weight','น้ำหนักรวม (kg) / Gross Weight'),('netWeight','น้ำหนักสุทธิ (kg) / Net Weight'),('currency','สกุลเงินสินค้า'),
    ]
    totals = [
        ('goodsValue','มูลค่าสินค้า / Goods Value'),('currency','สกุลเงินสินค้า / Currency'),('exchangeRate','อัตราแลกเปลี่ยน / Exchange Rate'),
        ('customsValue','ราคาศุลกากร / Customs Value'),('duty','อากรขาเข้า / Import Duty'),('vat','ภาษีมูลค่าเพิ่ม / VAT'),
        ('otherTax','ภาษีอื่น / Other Tax'),('tax','ภาษีอากรรวม / Total Tax'),('taxCurrency','สกุลภาษี / Tax Currency'),
    ]
    values = dict(job,packagesText=tagged(job.get('packages'),job.get('packageUnit')))
    items = job.get('items')
    rows = []
    if isinstance(items,list):
        for item in items:
            if not isinstance(item,dict):
                continue
            rows.append([
                item.get('itemNo'),item.get('hsCode'),item.get('description'),
                tagged(item.get('quantity'),item.get('unit')), item.get('netWeight'),
                tagged(item.get('value'),item.get('currency')), item.get('dutyAmount'),
            ])
    elif isinstance(items,str) and items.strip():
        rows.append([None,None,items,None,None,None,None])
    return [
        grid('ข้อมูลบริษัทและเลขอ้างอิง / Parties & References',values,common),
        grid('เส้นทางและการขนส่ง / Routing & Transport',values,routing),
        Section('รายการสินค้า / Items',rows,
                ('ลำดับ','HS Code','รายละเอียดสินค้า / Description','จำนวน / หน่วย','สุทธิ kg','มูลค่า / สกุล','อากร')),
        grid('มูลค่าและภาษี / Value & Taxes',values,totals),
    ]


def job_document(kind, job, dataset, *, assignments=(), actions=(), sent=None, sop=None):
    if kind not in JOB_TYPES:
        raise BadRequest('ประเภทเอกสารไม่ถูกต้อง')
    title, subtitle, service = JOB_TYPES[kind]
    if service and job.get('service')!=service:
        raise BadRequest('ประเภทใบขนไม่ตรงกับประเภทงาน')
    identity = [('jobCode','Job ID'),('service','ประเภทงาน / Service'),('status','สถานะ / Status'),
                ('customer','ลูกค้า / Customer'),('shipment','Shipment'),('invoice','Invoice')]
    if service:
        sections = declaration(job)
    elif kind=='operations':
        context = dict(job)
        context['packages'] = tagged(job.get('packages'),job.get('packageUnit'))
        sections = [grid('ข้อมูลงาน / Job Details',context,identity),
                    grid('รายละเอียดการปฏิบัติงาน / Instructions',context,assignments)]
        if actions:
            sections.append(Section('ขั้นตอนที่ต้องดำเนินการ / Required Actions',list(actions)))
        if sent:
            sections.append(Section('คำสั่งงานที่ส่งแล้ว / Sent Instructions',[[sent['sent_at'],sent['message']]],
                                    ('ส่งเมื่อ / Sent at','ข้อความ / Message')))
    else:
        sections = [
            grid('ข้อมูลงาน / Job Details',job,identity),
            grid('ความคืบหน้า / Progress',sop,[('done','เสร็จแล้ว'),('related','ขั้นตอนที่เกี่ยวข้อง'),('progress','ความคืบหน้า (%)')]),
            Section('รายการตรวจสอบ / Checklist',
                    [[r['step'],r['label'],r['status'],r['owner'],r['task_date'],r['note'],r.get('evidence')]
                     for r in sop['tasks']],
                    ('ลำดับ','ขั้นตอน / Task','สถานะ','ผู้รับผิดชอบ','วันที่','หมายเหตุ','หลักฐาน')),
        ]
    generated = datetime.now().astimezone().isoformat(timespec='minutes')
    return Document(title,subtitle,dataset,[Section('',[[field('จัดทำเมื่อ / Generated',generated)]]),*sections],draft=bool(service))


REPORT_COLUMNS = {
    'operations': [
        ('งาน / Job', ('Job ID','Type','Job Date','Customer')),
        ('เอกสาร / References', ('Shipment','Invoice')),
        ('มอบหมาย / Assignment', ('Assignee','Operations Due','Priority')),
        ('ความคืบหน้า / Progress', ('Operations Status','SOP Progress (%)')),
    ],
    'transport': [
        ('งาน / Job',('Job ID','Job Date','Transport Status','Source Status','Priority')),
        ('เลขอ้างอิง / References',('Shipment','D/O','Invoice')),
        ('ลูกค้า / เส้นทาง',('Customer','Route','Route Name','Destination')),
        ('ผู้ขนส่ง / Carrier',('Carrier','Driver','Vehicle','Scheduled Pickup','Scheduled Delivery')),
        ('คืนบิล / Returns',('Invoice Date','Due Date','Return Date')),
        ('KPI / ค่าปรับ',('Delay (days)','Overdue (days)','Calculated KPI','Source KPI','Penalty (THB)')),
        ('ค่าบริการ / THB',('Service Revenue (THB)','Service Cost (THB)','Gross Profit (THB)')),
    ],
    'sales': [
        ('งาน / Job',('Job ID','Job Date','Type','Job Status')),
        ('เลขอ้างอิง / References',('Shipment','Invoice')), ('ลูกค้า / Customer',('Customer','Owner')),
        ('เส้นทาง / Routing',('Origin','Destination')), ('ยอดบริการ / THB',('Revenue (THB)','Cost (THB)','Extra Charges (THB)')),
        ('ผลประกอบการ / Profit',('Gross Profit (THB)','Margin (%)')),
    ],
    'international': [
        ('งาน / Job',('Job ID','Job Date','Type','Job Status')), ('เลขอ้างอิง / References',('Shipment','Invoice','Declaration')),
        ('ลูกค้า / เส้นทาง',('Customer','Origin','Destination')), ('สินค้า / Cargo',('Mode','Incoterms','HS Codes')),
        ('ภาษี / Customs',('Customs Value','Duty','VAT','Total Tax','Tax Currency')),
    ],
}
REPORT_SUBTITLE = {'transport':'รายงานขนส่ง','sales':'รายงานยอดขาย','international':'รายงานนำเข้า–ส่งออก',
                   'operations':'รายงาน Operations และ SOP'}
SHORT_LABEL = {'Job ID':'ID','Job Date':'Date','Job Status':'Status','Route Name':'Name',
               'Invoice Date':'Inv. date','Return Date':'Returned','Delay (days)':'Delay (d)',
               'Calculated KPI':'KPI','Source KPI':'Source KPI'}


def report_document(scope, name, meta, headers, rows, dataset):
    positions = {label:i for i,label in enumerate(headers)}
    groups = REPORT_COLUMNS[scope]
    grouped = [
        ['\n'.join(f'{SHORT_LABEL.get(label,label)}: {display(row[positions[label]])}' for label in labels
                   if row[positions[label]] not in (None,'')) for _,labels in groups]
        for row in rows
    ]
    return Document(name,REPORT_SUBTITLE[scope],dataset,[
        Section('ข้อมูลรายงาน / Report Summary',meta[1:],('ตัวชี้วัด / Metric','ค่า / Value')),
        Section('รายการงาน / Jobs',grouped,tuple(label for label,_ in groups))
    ],landscape=True)


def rendered_sections(document):
    """Normalize cells for PDF and browser printing."""
    for section in document.sections:
        count = len(section.headers) or max((len(row) for row in section.rows), default=1)
        rows = [[display(value) for value in row]+['—']*(count-len(row)) for row in section.rows]
        yield Section(section.title,rows or [['ไม่มีข้อมูล / No data']+['—']*(count-1)],section.headers)


# These Leelawadee UI builds use unencoded alternate glyphs when HarfBuzz
# stacks Thai marks. Their CIDs need explicit ToUnicode entries for copying.
LEELAWADEE_FACES = {
    'ca9a670f12d0e47c20441012a22f78ab17c1b126818e0e887ef7db6ecf5e76b4':'Leelawadee UI Regular',
    '15f58cff987dce2ca1e7740ca6001b8e4e2589ea80898fdedca26d2726979f7e':'Leelawadee UI Bold',
}
THAI_ALTERNATES = {
    **{340+i:0x0E47+i for i in range(8)},
    348:0x0E0D, 349:0x0E10, 1041:0x0E0E, 1042:0x0E0F, 1052:0x0E38, 1053:0x0E39,
}


def font_archive():
    fonts = Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'
    regular = Path(os.environ.get('LOGISTICS_PDF_FONT',str(fonts/'LeelawUI.ttf')))
    if not regular.is_file():
        raise ServiceUnavailable('ไม่พบฟอนต์ไทยสำหรับเอกสาร PDF กรุณากำหนด LOGISTICS_PDF_FONT')
    archive = pymupdf.Archive()
    normal = regular.read_bytes()
    bold = fonts/'LeelaUIb.ttf'
    heavy = bold.read_bytes() if regular.name.lower()=='leelawui.ttf' and bold.is_file() else normal
    archive.add(normal,'logistics.ttf')
    archive.add(heavy,'logistics-bold.ttf')
    faces = {LEELAWADEE_FACES.get(hashlib.sha256(data).hexdigest()) for data in (normal,heavy)}
    return archive,faces-{None}


def map_thai_glyphs(content, faces):
    if not faces:
        return content
    with pymupdf.open(stream=content,filetype='pdf') as pdf:
        seen = set()
        for page in pdf:
            for xref,_,_,face,*_ in page.get_fonts():
                if face not in faces:
                    continue
                kind,reference = pdf.xref_get_key(xref,'ToUnicode')
                if kind!='xref':
                    continue
                ref = int(reference.split()[0])
                if ref in seen:
                    continue
                seen.add(ref)
                cmap = pdf.xref_stream(ref)
                entries = '\n'.join(f'<{cid:04x}> <{char:04x}>' for cid,char in THAI_ALTERNATES.items())
                extra = f'{len(THAI_ALTERNATES)} beginbfchar\n{entries}\nendbfchar\n'.encode()
                pdf.update_stream(ref,cmap.replace(b'endcmap',extra+b'endcmap',1))
        return pdf.tobytes(deflate=True)


CSS = """
@font-face{font-family:logistics;src:url(logistics.ttf)}
@font-face{font-family:logistics;src:url(logistics-bold.ttf);font-weight:bold}
body{font-family:logistics;color:#172c42;font-size:9pt;line-height:1.18;margin:0}
h1{font-size:19pt;margin:0 0 2pt;color:#173b62}
h2{font-size:11pt;margin:0 0 4pt;color:#173b62}
p{margin:0 0 3pt}
.subtitle{font-size:12pt}
.flag{font-size:8.5pt;font-weight:bold;color:#8a3514;margin-top:4pt}
table{width:100%;border-collapse:collapse}
td,th{padding:4pt 5pt;vertical-align:top;text-align:left;border:1px solid #b9c9d7;overflow-wrap:anywhere}
th{font-weight:bold;color:#173b62;background-color:#e8eff6}
.form td{background-color:#f5f8fb}
.footer{font-size:8pt;color:#426080;text-align:right}
"""


def html_text(value):
    return escape(value).replace('\n','<br>')


def table_html(section, rows):
    header = '<thead><tr>'+''.join(f'<th>{html_text(label)}</th>' for label in section.headers)+'</tr></thead>' if section.headers else ''
    body = ''.join('<tr>'+''.join(f'<td>{html_text(value)}</td>' for value in row)+'</tr>' for row in rows)
    title = f'<h2>{escape(section.title)}</h2>' if section.title else ''
    return title+f'<table class="{"" if header else "form"}">{header}<tbody>{body}</tbody></table>'


def split_row(row):
    """Keep very long notes printable without truncation."""
    before,after = [],[]
    longest = max(map(len,row))
    cut = longest//2
    for value in row:
        if len(value)<=cut:
            before.append(value)
            after.append('')
            continue
        space = value.rfind(' ',max(1,cut-32),cut+1)
        stop = space+1 if space>0 else cut
        while stop<len(value) and unicodedata.combining(value[stop]):
            stop += 1
        before.append(value[:stop])
        after.append(value[stop:])
    return before,after


def make_pdf(document):
    archive,faces = font_archive()
    stylesheet = CSS + ('body{font-size:8.5pt} td,th{padding:3pt 4pt}' if document.landscape else '')
    def story(markup):
        return pymupdf.Story(markup,user_css=stylesheet,archive=archive)

    page = pymupdf.paper_rect('a4-l' if document.landscape else 'a4')
    output = io.BytesIO()
    writer = pymupdf.DocumentWriter(output,'compress,compress-fonts,garbage=3')
    right = page.width-30
    bottom = page.height-32
    top = 114 if document.notices else (80 if document.landscape else 89)
    banner = '<h1>'+escape(document.title)+'</h1><p class="subtitle">'+escape(document.subtitle)+'</p>'
    banner += '<p>'+('Demo Data' if document.dataset=='demo' else 'Real Data')+'</p>'
    banner += ''.join('<p class="flag">'+escape(line)+'</p>' for line in document.notices)
    page_no = 0
    device = None
    cursor = top

    def new_page():
        nonlocal device,page_no,cursor
        if device is not None:
            writer.end_page()
        device = writer.begin_page(page)
        page_no += 1
        head = story(banner)
        head.place(pymupdf.Rect(30,22,right,top-5))
        head.draw(device)
        foot = story(f'<p class="footer">Logistics Workspace · หน้า / Page {page_no}</p>')
        foot.place(pymupdf.Rect(30,bottom+9,right,page.height-8))
        foot.draw(device)
        cursor = top

    try:
        new_page()
        for section in rendered_sections(document):
            rows = section.rows
            offset = 0
            capacity = 24
            while offset<len(rows):
                if cursor>=bottom-24:
                    new_page()
                length = min(capacity,len(rows)-offset)
                while True:
                    content = story(table_html(section,rows[offset:offset+length]))
                    more,filled = content.place(pymupdf.Rect(30,cursor,right,bottom),flags=pymupdf.mupdf.FZ_PLACE_STORY_FLAG_NO_OVERFLOW)
                    if not more and filled[2] <= right+1:
                        content.draw(device)
                        cursor = filled[3]+10
                        offset += length
                        capacity = min(30,length+3)
                        if offset<len(rows):
                            new_page()
                        break
                    if length>1:
                        length = max(1,length*3//4)
                    elif cursor>top:
                        new_page()
                        break
                    elif max(map(len,rows[offset]))>2:
                        rows[offset:offset+1] = split_row(rows[offset])
                    else:
                        raise BadRequest('ไม่สามารถจัดข้อมูลให้อยู่ภายในหน้ากระดาษ PDF')
        writer.end_page()
    finally:
        writer.close()
    return map_thai_glyphs(output.getvalue(),faces)

