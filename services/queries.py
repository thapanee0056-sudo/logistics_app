import json
from datetime import date

from werkzeug.exceptions import BadRequest

from services.database import TYPES
from services.jobs import TRADE_STATES, display_job, iso_date

KPI_LABELS = {'on_time': 'คืนบิลตรงเวลา', 'late': 'คืนบิลล่าช้า', 'waiting': 'รอคืนบิล',
              'overdue': 'เกินกำหนดแต่ยังไม่คืน', 'missing': 'ข้อมูลไม่ครบ'}
SCOPES = {'transport': ('Transport',), 'international': ('Import', 'Export'),
          'dashboard': TYPES, 'sales': TYPES, 'operations': TYPES[:3]}
REPORT_DIMENSIONS = {
    'transport': {'customer':'Customer','shipment':'Shipment','route':'Route','carrier':'Carrier',
                  'driver':'Driver','plate':'Vehicle','bill_status':'KPI Status','penalty':'Penalty'},
    'international': {'service':'Service','customer':'Customer','originCountry':'Origin Country',
                      'destinationCountry':'Destination Country','mode':'Mode','incoterm':'Incoterms',
                      'shipment':'Shipment','declaration':'Declaration','hs':'HS Code','status':'Job Status',
                      'shipmentStatus':'Shipment Status','customsStatus':'Customs Status'},
    'sales': {'customer':'Customer','service':'Service','status':'Job Status'},
    'operations': {'service':'Service','operations_status':'Operations Status','operations_priority':'Priority',
                   'operations_owner':'Assignee'},
}
FILTERS = ('customer', 'carrier', 'status', 'transportStatus', 'shipment', 'invoice', 'route', 'driver', 'plate',
           'declaration', 'mode', 'incoterm', 'operations_status', 'operations_owner', 'operations_priority',
           *TRADE_STATES)
KEYS = set(FILTERS) | {'service', 'day', 'delivery', 'due', 'returned', 'originCountry', 'destinationCountry',
                         'jobCode', 'destination', 'origin', 'routeName', 'owner', 'kpi', 'taxCurrency', 'packageUnit',
                         'invoiceDay', 'pickupDay', 'deliveryDay', 'priority', 'etd', 'eta', 'operations_due'}
NUMS = ('price', 'cost', 'penalty', 'tax', 'customsValue', 'duty', 'vat', 'weight', 'packages', 'extra',
        'netWeight', 'otherTax')
SORT = KEYS | set(NUMS) | {'id', 'bill_status', 'delay', 'overdue_days', 'profit', 'progress'}
SELECTED_BILLS = """selected_bills AS (
  SELECT bill_id,bill_status,min(date(day)) first_day FROM selected
  WHERE bill_id IS NOT NULL GROUP BY bill_id,bill_status
) """


def key(name):
    if name == 'operations_status':
        return """coalesce(nullif(json_extract(j.data,'$.operations_status'),''),
          CASE WHEN EXISTS (SELECT 1 FROM job_operations o WHERE o.job_id=j.id) THEN 'Sent' END)"""
    if name in TRADE_STATES:
        return f"""CASE WHEN json_extract(j.data,'$.service') IN ('Import','Export')
          THEN nullif(json_extract(j.data,'$.{name}'),'') END"""
    if name == 'transportStatus':
        return """CASE WHEN json_extract(j.data,'$.service')='Transport' THEN
          coalesce(nullif(json_extract(j.data,'$.transportStatus'),''),
            CASE WHEN nullif(json_extract(j.data,'$.jobCode'),'') IS NOT NULL THEN
              CASE upper(trim(json_extract(j.data,'$.status')))
                WHEN 'PENDING' THEN 'Pending' WHEN 'COMPLETED' THEN 'Completed'
                WHEN 'CANCELLED' THEN 'Cancelled' END END) END"""
    return f"json_extract(j.data,'$.{name}')"


def bill_key():
    return f"nullif(upper(trim({key('invoice')})),'')"


def query(args, job_ids=()):
    scope = args.get('scope', 'sales')
    allowed = SCOPES.get(scope)
    service = args.get('service', '')
    if not allowed or (service and service not in allowed):
        raise BadRequest('ประเภทงานหรือตัวกรองไม่ถูกต้อง')
    params = {'archived': int(args.get('archived') == '1')}
    conditions = ['j.archived=:archived']
    if scope == 'operations':
        conditions.append(f"{key('operations_status')} IS NOT NULL")
    if job_ids:
        placeholders = []
        for index, job_id in enumerate(job_ids):
            name = f'job_id_{index}'
            params[name] = job_id
            placeholders.append(':'+name)
        conditions.append('j.id IN ('+','.join(placeholders)+')')
    services = (service,) if service else allowed
    if services != TYPES:
        for index, category in enumerate(services):
            params[f'type{index}'] = category
        choices = ','.join(f':type{i}' for i in range(len(services)))
        conditions.append(f"{key('service')} IN ({choices})")
    for name in FILTERS:
        if args.get(name):
            if name in TRADE_STATES and args[name] not in TRADE_STATES[name]:
                raise BadRequest('ตัวกรองสถานะนำเข้า–ส่งออกไม่ถูกต้อง')
            conditions.append(f'{key(name)}=:{name}')
            params[name] = args[name]
    for name, op in (('from', '>='), ('to', '<=')):
        if args.get(name):
            params[name] = iso_date(args[name])
            if not params[name]:
                raise BadRequest('ช่วงวันที่ไม่ถูกต้อง')
            conditions.append(f"{key('day')}{op}:{name}")
    if params.get('from', '') > params.get('to', '9999-12-31'):
        raise BadRequest('วันเริ่มต้นต้องมาก่อนวันสิ้นสุด')
    if args.get('plan_day'):
        params['plan_day'] = iso_date(args['plan_day'])
        if not params['plan_day']:
            raise BadRequest('วันที่แผนไม่ถูกต้อง')
        conditions.append(f"""date({key('pickupDay')})<=:plan_day
            AND date(coalesce(nullif({key('deliveryDay')},''),{key('pickupDay')}))>=:plan_day""")
    params['reference'] = iso_date(args.get('reference') or date.today().isoformat())
    if not params['reference']:
        raise BadRequest('วันที่อ้างอิงไม่ถูกต้อง')
    if args.get('country'):
        conditions.append(f"({key('originCountry')}=:country OR {key('destinationCountry')}=:country)")
        params['country'] = args['country']
    if args.get('hs'):
        conditions.append("""EXISTS (SELECT 1 FROM json_each(j.data,'$.items') item
            WHERE CASE WHEN item.type='object' THEN json_extract(item.value,'$.hsCode') END=:hs)""")
        params['hs'] = args['hs']
    if args.get('q', '').strip():
        keys = ('shipment','delivery','invoice','customer','declaration','carrier','route','driver','plate','jobCode')
        text = " || ' ' || ".join(['j.id', *(f"coalesce({key(k)},'')" for k in keys)])
        conditions.append(f'instr(lower({text}),lower(:search))>0')
        params['search'] = args['q'].strip()[:200]
    selection = ','.join(f'{key(name)} AS "{name}"' for name in sorted(KEYS - {'owner','routeName','invoiceDay'}))
    numbers = ','.join(f'num({key(name)}) AS "{name}"' for name in NUMS)
    where = ' AND '.join(conditions)
    cte = f"""WITH extracted AS (
      SELECT j.*, {selection}, {numbers},
        CASE WHEN {key('service')}='Transport' THEN {bill_key()} END bill_id,
        coalesce({key('owner')},json_extract(j.data,'$.ผู้รับผิดชอบ')) owner,
        coalesce({key('routeName')},json_extract(j.data,'$.ชื่อRoute สายส่ง')) routeName,
        coalesce(nullif({key('invoiceDay')},''),substr(json_extract(j.data,'$.วันที่ Inv.'),1,10)) invoiceDay
      FROM jobs j WHERE {where}
    ), bill_sources AS (
      SELECT {bill_key()} bill_id, {key('due')} due, {key('returned')} returned
      FROM jobs j WHERE j.archived=:archived AND {key('service')}='Transport'
      AND {bill_key()} IN (SELECT bill_id FROM extracted)
    ), bill_dates AS (
      SELECT bill_id, min(date(due)) due_day, min(date(returned)) returned_day,
        max(date(due))<>min(date(due)) OR max(date(returned))<>min(date(returned))
        OR max(CASE WHEN (nullif(trim(due),'') IS NOT NULL AND date(due) IS NULL)
                     OR (nullif(trim(returned),'') IS NOT NULL AND date(returned) IS NULL)
                    THEN 1 ELSE 0 END)=1 AS conflicting
      FROM bill_sources GROUP BY bill_id
    ), classified_bills AS (
      SELECT bill_id,
        CASE WHEN due_day IS NULL OR conflicting THEN 'missing'
          WHEN returned_day<=:reference THEN CASE WHEN returned_day<=due_day THEN 'on_time' ELSE 'late' END
          WHEN due_day<:reference THEN 'overdue' ELSE 'waiting' END AS state,
        CASE WHEN NOT coalesce(conflicting,0) AND returned_day<=:reference AND due_day IS NOT NULL
          THEN CAST(max(0,julianday(returned_day)-julianday(due_day)) AS INTEGER) END AS delay_days,
        CASE WHEN NOT coalesce(conflicting,0) AND due_day<:reference
          AND (returned_day IS NULL OR returned_day>:reference)
          THEN CAST(julianday(:reference)-julianday(due_day) AS INTEGER) END AS overdue_days
      FROM bill_dates
    ), calculated AS (
      SELECT extracted.*,
        CASE WHEN service='Transport' THEN coalesce(classified_bills.state,'missing') END AS bill_status,
        classified_bills.delay_days AS delay,
        classified_bills.overdue_days,
        CASE WHEN price IS NOT NULL AND cost IS NOT NULL THEN price-cost END AS profit,
        CASE WHEN price<>0 AND cost IS NOT NULL THEN (price-cost)*100.0/price END AS margin
      FROM extracted LEFT JOIN classified_bills ON classified_bills.bill_id=extracted.bill_id
    ), selected AS (
      SELECT * FROM calculated"""
    outer = []
    if args.get('bill'):
        if args['bill'] not in KPI_LABELS:
            raise BadRequest('สถานะคืนบิลไม่ถูกต้อง')
        outer.append('bill_status=:bill')
        params['bill'] = args['bill']
    if args.get('penalty') == '1':
        outer.append('penalty>0')
    if args.get('margin') == 'complete':
        outer.append('profit IS NOT NULL')
    elif args.get('margin') == 'missing':
        outer.append('profit IS NULL')
    cte += (' WHERE ' + ' AND '.join(outer) if outer else '') + '), ' + SELECTED_BILLS
    return cte, params


def sop_progress():
    return """(SELECT CASE
      WHEN count(*) FILTER (WHERE t.status<>'Not Applicable')=0 THEN NULL
      ELSE round(100.0*count(*) FILTER (WHERE t.status='Completed') /
        count(*) FILTER (WHERE t.status<>'Not Applicable')) END
      FROM sop_tasks t WHERE t.job_id=selected.id AND t.service=selected.service)"""


def fetch_page(db, args):
    try:
        page = max(1, min(1000000, int(args.get('page', '1'))))
        size = int(args.get('size', '25'))
    except ValueError as exc:
        raise BadRequest('เลขหน้าไม่ถูกต้อง') from exc
    if size not in (25, 50, 100):
        raise BadRequest('จำนวนต่อหน้าต้องเป็น 25, 50 หรือ 100')
    cte, params = query(args)
    total = db.execute(cte + 'SELECT count(*) FROM selected', params).fetchone()[0]
    page = min(page, max(1, (total + size - 1) // size))
    params.update(limit=size, offset=(page-1)*size)
    order = ordering(args)
    mode = f"SELECT *, {sop_progress()} AS progress FROM selected"
    rows = []
    for row in db.execute(cte + mode + order + ' LIMIT :limit OFFSET :offset', params):
        item = {field: row[field] for field in (KEYS | set(NUMS) | {'id','bill_status','delay','overdue_days','profit','margin','progress'})}
        detail = display_job(row['data'], row['id'])
        item['jobCode'] = detail['jobCode']
        if item['progress'] is None and not db.execute(
                'SELECT 1 FROM sop_tasks WHERE job_id=? AND service=?', (row['id'], row['service'])).fetchone():
            item['progress'] = 0 if row['service'] in TYPES[:3] else None
        rows.append(item)
    return {'rows': rows, 'total': total, 'page': page, 'size': size, 'reference': params['reference']}


def ordering(args, allow_progress=True):
    column = args.get('sort', 'day')
    if column not in SORT or (column == 'progress' and not allow_progress):
        column = 'day'
    field = "coalesce(nullif(jobCode,''),id)" if column == 'jobCode' else f'"{column}"'
    direction = 'ASC' if args.get('dir') == 'asc' else 'DESC'
    return f' ORDER BY {field} {direction} NULLS LAST, id'


def grouping(db, args, cte, params, limit=None):
    field = args.get('group')
    scope = args.get('scope','sales')
    if not field:
        return None
    label = REPORT_DIMENSIONS.get(scope,{}).get(field)
    if label is None:
        raise BadRequest('มิติการจัดกลุ่มไม่ถูกต้อง')
    if field == 'hs':
        # One job contributes one count to each distinct, explicitly recorded HS code.
        sql = """SELECT label,count(*) AS rows,count(DISTINCT nullif(shipment,'')) shipments FROM (
          SELECT DISTINCT s.id,s.shipment,json_extract(item.value,'$.hsCode') label
          FROM selected s,json_each(s.data,'$.items') item
          WHERE CASE WHEN item.type='object' THEN nullif(json_extract(item.value,'$.hsCode'),'') END IS NOT NULL
        ) GROUP BY label"""
    else:
        totals = ('sum(price) revenue,sum(cost) cost,sum(profit) profit,' if scope=='sales' else
                  'count(DISTINCT bill_id) bills,sum(penalty) penalty,' if scope=='transport' else '')
        sql = f"""SELECT "{field}" label,count(*) AS rows,{totals}
          count(DISTINCT nullif(shipment,'')) shipments FROM selected GROUP BY "{field}" """
    bounded = f' LIMIT {int(limit)}' if limit else ''
    records = [dict(row) for row in db.execute(cte + sql + ' ORDER BY rows DESC,label' + bounded,params)]
    for row in records:
        if field == 'bill_status':
            row['label'] = KPI_LABELS.get(row['label'],row['label'])
    return {'label':label,'records':records}


def summary(db, args, charts=False, group_limit=25, job_ids=()):
    cte, params = query(args,job_ids)
    fields = (KEYS | set(NUMS) | {'id', 'bill_id', 'bill_status', 'profit'})
    if args.get('group') == 'hs':
        fields.add('data')
    columns = ','.join(f'"{field}"' for field in sorted(fields))
    # All cards and charts reuse the filtered rows and invoice classifications for this request.
    db.execute('CREATE TEMP TABLE summary_rows AS ' + cte + 'SELECT ' + columns + ' FROM selected', params)
    try:
        snapshot = 'WITH selected AS (SELECT * FROM temp.summary_rows), ' + SELECTED_BILLS
        return summarize_rows(db, args, snapshot, params, charts, group_limit)
    finally:
        db.execute('DROP TABLE temp.summary_rows')


def summarize_rows(db, args, cte, params, charts, group_limit):
    sql = """SELECT count(*) documents,count(DISTINCT nullif(shipment,'')) shipments,
      min(date(day)) first_day,max(date(day)) last_day,
      count(*) FILTER (WHERE service='Transport') transport,
      count(*) FILTER (WHERE service='Import') imports,
      count(*) FILTER (WHERE service='Export') exports,
      count(*) FILTER (WHERE service='Unclassified') unclassified,
      count(*) FILTER (WHERE upper(trim(status)) IN ('PENDING','OPEN','IN PROGRESS','ON HOLD','รอดำเนินการ','กำลังดำเนินการ')) open,
      count(*) FILTER (WHERE upper(trim(status)) IN ('CLOSE','CLOSED','COMPLETED','เสร็จสิ้น')) completed_jobs,
      count(DISTINCT bill_id) bills,
      count(*) FILTER (WHERE service='Transport' AND (nullif(transportStatus,'') IS NOT NULL OR nullif(jobCode,'') IS NOT NULL)) transport_jobs,
      count(*) FILTER (WHERE transportStatus='Pending') transport_pending,
      count(*) FILTER (WHERE transportStatus='In Transit') transport_in_transit,
      count(*) FILTER (WHERE transportStatus='Delivered') transport_delivered,
      count(*) FILTER (WHERE transportStatus='Awaiting Documents') transport_awaiting_documents,
      count(*) FILTER (WHERE transportStatus='Completed') transport_completed,
      count(transportStatus) transport_known_states,
      count(*) FILTER (WHERE service='Transport' AND bill_id IS NULL) unidentified_bill_rows,
      count(*) FILTER (WHERE nullif(trim(status),'') IS NULL) unknown_status,
      count(DISTINCT nullif(customer,'')) customers,count(DISTINCT nullif(carrier,'')) carriers,
      count(DISTINCT nullif(plate,'')) vehicles,count(DISTINCT nullif(declaration,'')) declarations,
      sum(price) revenue,sum(cost) cost,sum(profit) profit,count(profit) complete,
      count(*)-count(profit) incomplete,sum(price) FILTER (WHERE profit IS NOT NULL) paired_revenue,
      sum(penalty) FILTER(WHERE service='Transport') penalty,
      count(DISTINCT bill_id) FILTER (WHERE (bill_status='on_time' AND lower(trim(kpi)) IN ('ไม่ตรงเวลา','late'))
        OR (bill_status='late' AND lower(trim(kpi)) IN ('ตรงเวลา','คืนบิลตรงเวลา','on time'))) AS kpi_mismatch,
      sum(weight) FILTER(WHERE service IN ('Import','Export')) weight
      FROM selected"""
    stats = dict(db.execute(cte + sql, params).fetchone())
    bill = {row[0]: row[1] for row in db.execute(cte + 'SELECT bill_status,count(*) FROM selected_bills GROUP BY bill_status', params)}
    stats.update({status: bill.get(status, 0) for status in KPI_LABELS})
    returned = stats['on_time'] + stats['late']
    stats['rate'] = round(stats['on_time'] * 100 / returned, 2) if returned else None
    base = stats['paired_revenue']
    stats['margin'] = round(stats['profit'] * 100 / base, 2) if base else None
    stats['reference'] = params['reference']
    money = """SELECT coalesce(nullif(upper(trim(taxCurrency)),''),'') currency,
      sum(customsValue) customsValue, sum(duty) duty, sum(vat) vat, sum(tax) tax FROM selected
      WHERE customsValue IS NOT NULL OR duty IS NOT NULL OR vat IS NOT NULL OR tax IS NOT NULL GROUP BY 1"""
    stats['customs'] = [dict(row) for row in db.execute(cte + money, params)]
    stats['packages'] = [dict(row) for row in db.execute(
        cte + """SELECT coalesce(nullif(packageUnit,''),'') unit,sum(packages) quantity FROM selected
        WHERE service IN ('Import','Export') AND packages IS NOT NULL GROUP BY 1""", params)]
    stats['grouping'] = grouping(db,args,cte,params,group_limit)
    if args.get('scope') in ('operations','dashboard'):
        stats['operations'] = dict(db.execute(cte + """SELECT
          count(operations_status) received,
          count(*) FILTER (WHERE upper(trim(operations_status))='COMPLETED') closed,
          count(*) FILTER (WHERE date(operations_due)<date('now','localtime')
            AND upper(trim(operations_status)) NOT IN ('COMPLETED','CANCELLED')) overdue FROM selected""", params).fetchone())
        stats['sop'] = dict(db.execute(cte + """SELECT
          count(DISTINCT selected.id) started,
          count(*) FILTER (WHERE t.status='Completed') done,
          count(*) FILTER (WHERE t.status<>'Not Applicable') applicable
          FROM selected JOIN sop_tasks t ON t.job_id=selected.id AND t.service=selected.service""", params).fetchone())
    if args.get('scope') == 'international':
        stats['trade_states'] = {
            field: [dict(row) for row in db.execute(
                cte + f'SELECT "{field}" state,count(*) total FROM selected GROUP BY 1 ORDER BY 2 DESC,1', params)]
            for field in TRADE_STATES
        }
    if charts:
        short_range = stats['first_day'] and (date.fromisoformat(stats['last_day']) - date.fromisoformat(stats['first_day'])).days <= 90
        period = 10 if short_range else 7
        stats['daily'] = bool(short_range)
        groups = {
            'types': "SELECT service label,count(*) value FROM selected GROUP BY 1 ORDER BY 1",
            'timeline': f"SELECT substr(day,1,{period}) label,count(*) value FROM selected WHERE date(day) IS NOT NULL GROUP BY 1 ORDER BY 1",
            'customers': "SELECT customer label,count(*) value FROM selected WHERE nullif(customer,'') IS NOT NULL GROUP BY 1 ORDER BY 2 DESC,1 LIMIT 10",
            'carriers': "SELECT carrier label,count(*) value FROM selected WHERE service='Transport' AND nullif(carrier,'') IS NOT NULL GROUP BY 1 ORDER BY 2 DESC,1 LIMIT 10",
            'routes': "SELECT route label,count(*) value FROM selected WHERE service='Transport' AND nullif(route,'') IS NOT NULL GROUP BY 1 ORDER BY 2 DESC,1 LIMIT 10",
            'bills': "SELECT substr(first_day,1,7) label,bill_status status,count(*) value FROM selected_bills WHERE first_day IS NOT NULL GROUP BY 1,2 ORDER BY 1",
            'financial': "SELECT service label,sum(price) revenue,sum(cost) cost,sum(profit) profit FROM selected GROUP BY 1 ORDER BY 1",
            'customer_revenue': "SELECT customer label,sum(price) value FROM selected WHERE price IS NOT NULL AND nullif(customer,'') IS NOT NULL GROUP BY 1 ORDER BY 2 DESC,1 LIMIT 10",
        }
        fields = {
            'bills': ('label','status','value'),
            'financial': ('label','revenue','cost','profit'),
        }
        if args.get('scope') == 'transport':
            jobs = "(nullif(transportStatus,'') IS NOT NULL OR nullif(jobCode,'') IS NOT NULL)"
            def job_series(length):
                return f"""SELECT substr(day,1,{length}) label,count(*) value FROM selected
                    WHERE {jobs} AND date(day) IS NOT NULL GROUP BY 1 ORDER BY 1"""
            groups.update({
                'transport_daily': job_series(10),
                'transport_monthly': job_series(7),
                'transport_states': """SELECT transportStatus label,count(*) value FROM selected
                    WHERE nullif(transportStatus,'') IS NOT NULL GROUP BY 1 ORDER BY 2 DESC,1""",
                'carrier_kpi': """SELECT carrier label,round(100.0 *
                    count(DISTINCT bill_id) FILTER (WHERE bill_status='on_time') /
                    nullif(count(DISTINCT bill_id) FILTER (WHERE bill_status IN ('on_time','late')),0),2) value
                    FROM selected WHERE nullif(carrier,'') IS NOT NULL GROUP BY 1 HAVING value IS NOT NULL
                    ORDER BY count(DISTINCT bill_id) DESC,1 LIMIT 10""",
                'carrier_penalty': """SELECT carrier label,sum(penalty) value FROM selected
                    WHERE nullif(carrier,'') IS NOT NULL GROUP BY 1 HAVING value IS NOT NULL ORDER BY 2 DESC,1 LIMIT 10""",
                'transport_money': """SELECT substr(day,1,7) label,sum(price) revenue,sum(cost) cost,sum(profit) profit
                    FROM selected WHERE date(day) IS NOT NULL AND (price IS NOT NULL OR cost IS NOT NULL)
                    GROUP BY 1 ORDER BY 1""",
                'bill_rate': """SELECT substr(first_day,1,7) label,
                    round(100.0 * count(*) FILTER (WHERE bill_status='on_time') / count(*),2) value
                    FROM selected_bills WHERE first_day IS NOT NULL AND bill_status IN ('on_time','late')
                    GROUP BY 1 ORDER BY 1""",
            })
            fields['transport_money'] = fields['financial']
        chart_queries = []
        for name,sql in groups.items():
            pairs = ','.join(f"'{field}',{field}" for field in fields.get(name,('label','value')))
            chart_queries.append(f"SELECT '{name}', json_group_array(json_object({pairs})) FROM ({sql})")
        stats['charts'] = {row[0]:json.loads(row[1]) for row in db.execute(cte + ' UNION ALL '.join(chart_queries),params)}
    return stats


def options(db):
    output = {}
    for name in ('customer','carrier','status','route','driver','plate','mode','incoterm'):
        field = key(name)
        output[name] = [row[0] for row in db.execute(
            f"SELECT DISTINCT {field} value FROM jobs j WHERE archived=0 AND nullif({field},'') IS NOT NULL ORDER BY value LIMIT 300")]
    return output

