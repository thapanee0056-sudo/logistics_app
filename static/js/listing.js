import {$,actionIcon,anchor,api,attachmentLink,ask,badge,button,ctx,currencyTotal,dataset,datasetUrl,dateText,debounce,empty,fmt,html,icon,jobDocumentActions,jobUrl,linkTo,qs,rowsLabel,safe,showDrawer,skeleton,today,toast,typeBadge,types} from './ui.js';
import {cards,transportCharts} from './dashboard.js';
import {bindInternationalWorkflow,internationalWorkflow,tradeStatusLabels} from './international.js';
import {bindTransportBill,bindTransportStatus,bindTransportTabs,editMaster,transportBill,transportStatusForm,transportTabs} from './transport.js';

const LABELS={id:'ID',jobCode:'Job ID',day:'วันที่',shipment:'Shipment',invoice:'Invoice',customer:'ลูกค้า',service:'ประเภทงาน',
origin:'ต้นทาง',destination:'ปลายทาง',owner:'ผู้รับผิดชอบ',price:'ราคาขายบริการ',cost:'ต้นทุนบริการ',profit:'กำไรขั้นต้น',
margin:'Margin (%)',status:'สถานะงาน',progress:'SOP',delivery:'D/O',route:'Route',routeName:'ชื่อเส้นทาง',carrier:'บริษัทขนส่ง',
driver:'คนขับ',plate:'ทะเบียนรถ',invoiceDay:'วันที่ Invoice',due:'กำหนดคืนบิล',returned:'วันที่รับบิล',delay:'ล่าช้า (วัน)',
bill_status:'KPI คำนวณ',kpi:'KPI ต้นฉบับ',penalty:'ค่าปรับ',declaration:'เลขใบขน',originCountry:'ประเทศต้นทาง',
transportStatus:'สถานะขนส่ง',pickupDay:'กำหนดรับ',deliveryDay:'กำหนดส่ง',priority:'ความเร่งด่วน',overdue_days:'เกินกำหนด (วัน)',
destinationCountry:'ประเทศปลายทาง',mode:'Transport Mode',incoterm:'Incoterms',weight:'Gross Weight (kg)',packages:'หีบห่อ',
customsValue:'Customs Value',duty:'อากร',vat:'VAT',tax:'ภาษีรวม',taxCurrency:'สกุลภาษี',
operations_status:'สถานะ Operations',operations_owner:'ผู้รับผิดชอบ Operations',operations_priority:'ความสำคัญ',operations_due:'กำหนดเสร็จ',...tradeStatusLabels};
const COLUMNS={
  operations:['jobCode','day','service','shipment','invoice','customer','operations_owner','operations_due','operations_priority','operations_status','progress'],
  sales:['jobCode','day','shipment','invoice','customer','service','origin','destination','owner','price','status','progress'],
  transport:['jobCode','transportStatus','shipment','delivery','invoice','customer','route','routeName','carrier','driver','plate','destination','pickupDay','deliveryDay','priority','invoiceDay','due','returned','delay','overdue_days','bill_status','kpi','penalty','status'],
  international:['jobCode','day','service','shipment','invoice','customer','declaration','shipmentStatus','customsStatus','originCountry','destinationCountry','mode','incoterm','weight','packages','customsValue','duty','vat','tax','taxCurrency','status','progress'],
  finance:['jobCode','day','service','shipment','invoice','customer','price','cost','profit','margin','status']
};
const states={};
const MONEY=new Set(['price','cost','profit','margin','penalty','tax','customsValue','duty','vat','weight','packages']);
const FILTER_NAMES={
  q:'ค้นหา',service:'ประเภทงาน',from:'ตั้งแต่วันที่',to:'ถึงวันที่',reference:'วันที่อ้างอิง KPI',
  customer:'ลูกค้า',carrier:'บริษัทขนส่ง',status:'สถานะงาน',shipment:'Shipment',invoice:'Invoice',
  route:'Route',driver:'คนขับ',plate:'ทะเบียนรถ',country:'ประเทศต้นทาง/ปลายทาง',mode:'Transport Mode',
  incoterm:'Incoterms',declaration:'เลขใบขน',hs:'HS Code',bill:'KPI คืนบิล',penalty:'ค่าปรับ',margin:'ความครบถ้วนราคา',
  transportStatus:'สถานะขนส่ง',plan_day:'วันที่อยู่ในแผน',operations_status:LABELS.operations_status,
  operations_owner:LABELS.operations_owner,operations_priority:LABELS.operations_priority,...tradeStatusLabels
};
const BILL_TONE={late:'red',overdue:'red',waiting:'amber',on_time:'green',missing:''};
const GROUPS={
  operations:{service:'ประเภทงาน',operations_status:LABELS.operations_status,operations_owner:LABELS.operations_owner,
    operations_priority:LABELS.operations_priority},
  transport:{customer:'ลูกค้า',shipment:'Shipment',route:'เส้นทาง',carrier:'บริษัทขนส่ง',driver:'คนขับ',plate:'ทะเบียนรถ',bill_status:'KPI',penalty:'ค่าปรับ'},
  international:{service:'ประเภทงาน',customer:'ลูกค้า',originCountry:'ประเทศต้นทาง',destinationCountry:'ประเทศปลายทาง',mode:'Transport Mode',
    incoterm:'Incoterms',shipment:'Shipment',declaration:'เลขใบขน',hs:'HS Code',status:'สถานะงาน',...tradeStatusLabels},
  sales:{customer:'ลูกค้า',service:'ประเภทงาน',status:'สถานะงาน'}
};
const PERIODS={day:'รายวัน',week:'รายสัปดาห์',month:'รายเดือน',year:'รายปี',custom:'กำหนดช่วงวันที่เอง'};
const actionMap={create:'สร้างงาน',edit:'แก้ไขงาน',archive:'เก็บเข้าคลัง',restore:'กู้คืนงาน',sop_updated:'แก้ไข SOP',
  operations_confirmed:'ยืนยันส่ง Operations',import_create:'นำเข้าไฟล์',import_update:'อัปเดตจากไฟล์',
  transport_status:'เปลี่ยนสถานะขนส่ง',transport_assignment:'มอบหมาย Operations',transport_bill:'บันทึกการคืนบิล',
  international_update:'บันทึกสถานะหรืองานขนส่งที่เกี่ยวข้อง',
  operations_updated:'อัปเดต Operations',operations_received:'รับงานจากฝ่ายขาย',operations_closed:'ปิดงาน Operations'};
function filterField(key,values,options,scope) {
  const value=values[key]||'';
  const domain=key==='service'?(scope==='international'?types.slice(1,3):scope==='operations'?types.slice(0,3):types).map(v=>[v,v]):
    key==='bill'?Object.entries(ctx.config.billLabels):key==='penalty'?[['1','มีค่าปรับ']]:
    key==='transportStatus'?ctx.config.transportStates.map(value=>[value,value]):
    key==='operations_priority'?ctx.config.operationsPriorities.map(value=>[value,value]):
    Object.hasOwn(tradeStatusLabels,key)?Object.entries(ctx.config.tradeStates[key]):
    key==='margin'?[['complete','มีราคาขายและต้นทุน'],['missing','ข้อมูลราคาไม่ครบ']]:null;
  const any='<option value="">ทั้งหมด</option>';
  const select=domain?'<select name="'+key+'">'+any+domain.map(([id,label])=>'<option value="'+html(id)+'" '+(id===value?'selected':'')+'>'+html(label)+'</option>').join('')+'</select>':null;
  const dates=['from','to','reference','plan_day'];
  const id='suggest-'+key;
  const items=options[key]||[];
  const input='<input type="'+(dates.includes(key)?'date':key==='q'?'search':'text')+'" name="'+key+'" value="'+html(value)+'"'+
    (items.length?' list="'+id+'"':'')+(key==='q'?' placeholder="Shipment, Invoice, ลูกค้า…" maxlength="200"':'')+'>'+
    (items.length?'<datalist id="'+id+'">'+items.map(item=>'<option value="'+html(item)+'"></option>').join('')+'</datalist>':'');
  return '<label class="'+(key==='q'?'search-field':'')+'">'+FILTER_NAMES[key]+(select||input)+'</label>';
}
export function filterForm(scope,values={},options={},report=false,locked=false) {
  const keys=scope==='dashboard'?['from','to','service','customer','carrier','status']:
    ['q','from','to',...(!locked && scope!=='transport'?['service']:[]),'customer',...(scope==='transport'?['transportStatus','plan_day']:[])];
  const secondary=scope==='dashboard'?['reference']:
    ['status','shipment','invoice',...(scope==='transport'?['reference','carrier','route','driver','plate','bill','penalty']:
      scope==='international'?['country','mode','incoterm','declaration','hs',...Object.keys(tradeStatusLabels)]:
      scope==='operations'?['operations_status','operations_owner','operations_priority']:
        ['carrier',...(report?['margin']:[])])];
  const groupField=report?'<label>จัดกลุ่มตาม<select name="group"><option value="">รายละเอียดทั้งหมด</option>'+
    Object.entries(GROUPS[scope]).map(([key,label])=>'<option value="'+key+'" '+(key===values.group?'selected':'')+'>'+html(label)+'</option>').join('')+'</select></label>':'';
  const reportField=report?'<label>ช่วงรายงาน<select name="period"><option value="">ทุกช่วงเวลา</option>'+
    Object.entries(PERIODS).map(([key,label])=>'<option value="'+key+'" '+(key===values.period?'selected':'')+'>'+label+'</option>').join('')+'</select></label>':'';
  return '<form class="filter-panel" data-filters aria-label="ตัวกรอง"><div class="filter-row">'+reportField+
    keys.map(key=>filterField(key,values,options,scope)).join('')+
    '<div class="filter-actions">'+button('รีเซ็ต','refresh','data-reset')+'<button class="btn primary" type="submit">'+icon('filter')+'ใช้ตัวกรอง</button></div></div>'+
    '<details '+((values.group||secondary.some(key=>values[key]))?'open':'')+'><summary>ตัวกรองเพิ่มเติม</summary><div class="extra-filters">'+
    secondary.map(key=>filterField(key,values,options,scope)).join('')+groupField+'</div></details></form>';
}
export function bindFilters(root, onChange) {
  const form=root.querySelector('[data-filters]');
  const abort=new AbortController();
  const read=()=>Object.fromEntries(new FormData(form));
  const run=()=>{if(form.isConnected) onChange(read());};
  const search=debounce(run);
  form.addEventListener('submit',event=>{event.preventDefault(); run();},{signal:abort.signal});
  form.addEventListener('input',event=>{if(event.target.name==='q') search();},{signal:abort.signal});
  form.addEventListener('change',event=>{
    if(event.target.name==='q') return;
    if (event.target.name==='period') {
      const period=event.target.value;
      const base=new Date((form.elements.from.value||today())+'T12:00:00');
      let from=new Date(base),to=new Date(base);
      if(period==='week'){
        from.setDate(base.getDate()-((base.getDay()+6)%7)); to=new Date(from); to.setDate(from.getDate()+6);
      }else if(period==='month'){
        from.setDate(1); to=new Date(base.getFullYear(),base.getMonth()+1,0,12);
      }else if(period==='year'){
        from=new Date(base.getFullYear(),0,1,12); to=new Date(base.getFullYear(),11,31,12);
      }
      const stamp=date=>[date.getFullYear(),String(date.getMonth()+1).padStart(2,'0'),String(date.getDate()).padStart(2,'0')].join('-');
      if(period!=='custom'){form.elements.from.value=period?stamp(from):'';form.elements.to.value=period?stamp(to):'';}
    } else if (['from','to'].includes(event.target.name)&&form.elements.period) form.elements.period.value='custom';
    run();
  },{signal:abort.signal});
  form.querySelector('[data-reset]').addEventListener('click',()=>{
    for(const field of form.elements) if(field.name) field.value='';
    form.querySelector('details').open=false;
    run();
  },{signal:abort.signal});
  return abort;
}
function valueText(key,value) {
  if(value==null || value==='') return '—';
  if(Object.hasOwn(tradeStatusLabels,key))return ctx.config.tradeStates[key][value]||value;
  if(MONEY.has(key)) return fmt(value)+(key==='margin'?'%':'');
  if(['day','invoiceDay','due','returned','pickupDay','deliveryDay','operations_due'].includes(key)) return dateText(value);
  return String(value);
}
function cell(row,key) {
  if(key==='service') return typeBadge(row[key]);
  if(key==='progress') return row[key]==null?'—':badge(row[key]+'%',row[key]===100?'green':'blue');
  if(key==='bill_status') return row[key]?badge(ctx.config.billLabels[row[key]],BILL_TONE[row[key]]):'—';
  if(key==='status') return badge(row[key],/^(close|completed|เสร็จสิ้น)$/i.test(row[key])?'green':'');
  if(key==='jobCode') return '<button type="button" class="link-button" data-detail="'+html(row.id)+'">'+html(row[key])+'</button>';
  return html(valueText(key,row[key]));
}
function exportMenu(state,filtered,all) {
  const query=new URLSearchParams(qs(state.exportScope==='all'?all:filtered));
  if(state.exportScope==='selected') {
    state.selected.forEach(id=>query.append('job',id));
  }
  const types=[['preview','ดูตัวอย่างเอกสาร'],['pdf','สร้าง PDF'],['xlsx','Export Excel'],['csv','Export CSV'],['print','พิมพ์รายงาน']];
  const modes=[['filtered','ตามตัวกรอง'],['selected','ที่เลือก ('+fmt(state.selected.size)+')'],['all','ทั้งหมดในหมวดนี้']];
  return '<details class="menu" data-export-menu><summary class="btn secondary">'+icon('import')+' ส่งออก '+icon('down')+'</summary><div class="menu-popover">'+
    '<label class="control">ช่วงข้อมูล<select data-export-scope>'+
    modes.map(([key,label])=>'<option value="'+key+'" '+(key===state.exportScope?'selected ':'')+
      (key==='selected'&&!state.selected.size?'disabled':'')+'>'+html(label)+'</option>').join('')+'</select></label>'+
    types.map(([kind,label])=>'<a href="'+html(datasetUrl('/reports/'+kind+'?'+query))+'" '+
      (['print','preview'].includes(kind)?'target="_blank" rel="noopener"':'')+'>'+html(label)+'</a>').join('')+
    '</div></details>';
}
function colMenu(all,columns) {
  return '<details class="menu"><summary class="btn secondary">'+icon('columns')+' คอลัมน์</summary><div class="menu-popover">'+
    all.map(name=>'<label><input type="checkbox" data-column="'+name+'" '+(columns.includes(name)?'checked':'')+'>'+html(LABELS[name])+'</label>').join('')+'</div></details>';
}
function table(data,state,cols,all,filtered,allQuery,archived) {
  const count=Math.max(1,Math.ceil(data.total/data.size));
  const heading=cols.map(key=>{
    const active=state.sort===key;
    const symbol=active?(state.dir==='asc'?'up':'down'):'sort';
    const sortable=key!=='margin';
    return '<th scope="col" '+(active?'aria-sort="'+(state.dir==='asc'?'ascending':'descending')+'"':'')+'>'+
      (sortable?'<button type="button" class="sort" data-sort="'+key+'">'+html(LABELS[key])+icon(symbol)+'</button>':html(LABELS[key]))+'</th>';
  }).join('');
  const rows=data.rows.map(row=>'<tr><td><input type="checkbox" data-select-job="'+html(row.id)+'" aria-label="เลือกงาน '+html(row.jobCode)+'" '+(state.selected.has(row.id)?'checked':'')+'></td>'+cols.map(key=>'<td title="'+html(valueText(key,row[key]))+'">'+cell(row,key)+'</td>').join('')+
    '<td><div class="actions">'+actionIcon('ดูรายละเอียด','eye','data-detail="'+html(row.id)+'"')+
    (archived?actionIcon('กู้คืนงาน','refresh','data-restore="'+html(row.id)+'"'):
    '<a class="icon-button" aria-label="แก้ไข" title="แก้ไข" href="'+html(linkTo('entry',row.id))+'">'+icon('edit')+'</a>'+
    actionIcon('Copy Operations','copy','data-ops="'+html(row.id)+'"')+
    (filtered.scope==='operations'?'<a class="icon-button" aria-label="เปิด Operations" title="เปิด Operations" href="'+html(linkTo('operations',row.id))+'">'+icon('send')+'</a>':'')+
    '<a class="icon-button" aria-label="ดู SOP" title="ดู SOP" href="'+html(linkTo('sop',row.id))+'">'+icon('clipboard')+'</a>')+
    '</div></td></tr>').join('');
  const pagination='<div class="pager"><small>'+fmt(data.total?' '+((data.page-1)*data.size+1):0)+'–'+fmt(Math.min(data.page*data.size,data.total))+' จาก '+fmt(data.total)+' รายการ</small>'+
    '<div class="actions">'+button('ก่อนหน้า','left','data-page="'+(data.page-1)+'" '+(data.page<=1?'disabled':''),'secondary small')+
    '<span>'+fmt(data.page)+' / '+fmt(count)+'</span>'+button('ถัดไป','right','data-page="'+(data.page+1)+'" '+(data.page>=count?'disabled':''),'secondary small')+
    '<select aria-label="แถวต่อหน้า" data-size>'+[25,50,100].map(n=>'<option '+(n===data.size?'selected':'')+' value="'+n+'">'+n+' / หน้า</option>').join('')+
    '</select></div></div>';
  return '<section class="panel table-card"><div class="table-meta"><strong>'+fmt(data.total)+' รายการ</strong><div class="actions">'+colMenu(all,cols)+exportMenu(state,filtered,allQuery)+'</div></div>'+
    (rows?'<div class="table-scroll"><table><thead><tr><th scope="col">เลือก</th>'+heading+'<th scope="col">จัดการ</th></tr></thead><tbody>'+rows+'</tbody></table></div>':
      empty(state.service==='Export'?'ยังไม่มีงานส่งออก':'ไม่พบรายการ',state.service==='Export'?'งานส่งออกจะแสดงที่นี่เมื่อมีข้อมูลที่บันทึกไว้':'ลองเปลี่ยนตัวกรองหรือเพิ่มงานในหน้าบันทึกงานขาย'))+pagination+'</section>';
}
function groupDetails(label, fields,data) {
  const cells=Object.entries(fields).filter(([key])=>data[key]!==''&&data[key]!=null);
  return cells.length?'<section class="subpanel"><h3>'+html(label)+'</h3><div class="detail-grid">'+cells.map(([key,name])=>
    '<div><span>'+html(name)+'</span><strong>'+html(data[key])+'</strong></div>').join('')+'</div></section>':'';
}
export async function openJob(id,refresh=()=>{},reference='',activeTab='0') {
  const job=await api(jobUrl(id)+(reference?'?'+qs({reference}):''));
  const data=job.data;
  const groups=ctx.config.groups;
  const trade=data.service==='Import'||data.service==='Export';
  const withFields=(keys)=>Object.fromEntries(keys.map(key=>[key,groups.international[key]]));
  const itemRows=Array.isArray(data.items)&&data.items.length?'<section class="subpanel"><h3>รายการสินค้า</h3><div class="table-scroll"><table><thead><tr>'+
    Object.values(groups.item).map(label=>'<th scope="col">'+html(label)+'</th>').join('')+'</tr></thead><tbody>'+
    data.items.map(item=>'<tr>'+Object.keys(groups.item).map(key=>'<td>'+html(item[key]??'—')+'</td>').join('')+'</tr>').join('')+'</tbody></table></div></section>':
    data.items?'<section class="subpanel"><h3>รายการสินค้าเดิม</h3>'+html(data.items)+'</section>':'';
  const documents='<section class="subpanel"><h3>เอกสารแนบ</h3><div class="file-links">'+
    (job.documents.length?job.documents.map(attachmentLink).join('')+
      anchor('ดาวน์โหลดเอกสารทั้งหมด','import',datasetUrl(jobUrl(id)+'/documents')):'<p class="muted">ยังไม่มีเอกสารแนบ</p>')+'</div></section>';
  const activity=job.activity.length?'<section class="subpanel"><h3>ประวัติกิจกรรมล่าสุด</h3><div class="event-list">'+
    job.activity.map(({action,at,detail})=>'<small>'+html(actionMap[action]||action)+' · '+html(at)+' UTC'+
      (detail?' · '+html([detail.from&&detail.from+' →',detail.to,detail.actor,detail.note].filter(Boolean).join(' ')):'')+
      '</small>').join('')+'</div></section>':'';
  const actions='<div class="actions">'+typeBadge(data.service)+(job.archived?badge('อยู่ในคลัง','amber'):'')+
    (data.operations_status?badge('Operations · '+data.operations_status,data.operations_closed_at?'green':'blue'):'')+
    (job.archived?button('กู้คืน','refresh','data-archive'):
      anchor('แก้ไข','edit',linkTo('entry',id),'primary')+anchor('SOP','clipboard',linkTo('sop',id))+
      anchor('Operations','send',linkTo('operations',id))+
      button('Copy Operations','copy','data-detail-ops')+button('เก็บเข้าคลัง','archive','data-archive','danger'))+'</div>';
  const content=actions+
    (trade?jobDocumentActions(id,data.service==='Import'?'import-declaration':'export-declaration'):'')+
    (trade?internationalWorkflow(job,ctx.config.tradeStates):'')+
    groupDetails('ข้อมูลทั่วไป',groups.general,data)+
    (data.service==='Transport'?groupDetails('การขนส่ง',groups.transport,data):trade?
      groupDetails('ข้อมูลการขนส่งและ Incoterms',withFields(['originCountry','destinationCountry','mode','loadingPort','dischargePort','airport','incoterm','namedPlace','paymentTerms','hawb','mawb','billOfLading','flight','booking','etd','eta','packages','packageUnit','weight','netWeight','cbm']),data)+
      groupDetails('ใบขนสินค้า ภาษีและอากร',withFields(['declaration','customsDay','currency','taxCurrency','exchangeRate','goodsValue','freight','insurance','customsValue','duty','vat','otherTax','tax']),data):'')+
    itemRows+groupDetails('ข้อมูลค่าบริการ',groups.financial,data)+documents+
    (Object.keys(job.legacy).length?'<details class="subpanel"><summary>ข้อมูลจากระบบเดิม</summary>'+groupDetails('ข้อมูลต้นทาง',Object.fromEntries(Object.keys(job.legacy).map(key=>[key,key||'คอลัมน์ไม่มีชื่อ'])),job.legacy)+'</details>':'')+
    activity;
  const transport=data.service==='Transport';
  const transportGroup=(label,keys)=>groupDetails(label,Object.fromEntries(keys.map(key=>[key,groups.transport[key]])),data);
  const upload=job.archived?'':'<form class="subpanel" data-upload-pod><div class="field-grid"><label>หมวดเอกสาร<select name="category">'+
    ctx.config.documentTypes.map(value=>'<option'+(value==='POD'?' selected':'')+'>'+html(value)+'</option>').join('')+
    '</select></label><label>เอกสารแนบ<input name="file" type="file" multiple required accept=".pdf,.xlsx,.xls,.csv,.png,.jpg,.jpeg,.docx"></label></div>'+
    '<button type="submit" class="btn primary space-top">'+icon('upload')+'อัปโหลดเอกสาร</button></form>';
  const details=transport?actions+transportTabs([
    ['ภาพรวม',groupDetails('ข้อมูลทั่วไป',groups.general,data)+
      (job.archived?'':transportStatusForm(job))],
    ['Shipment',transportGroup('รายละเอียดสินค้าและเอกสารอ้างอิง',['delivery','productType','quantity','packages','weight'])+itemRows],
    ['แผนและเส้นทาง',transportGroup('กำหนดการรับและส่ง',['route','routeName','origin','destination','pickupAddress','deliveryAddress','pickupDay','pickedUpDay','deliveryDay','deliveredDay','priority'])+
      (job.archived?'':anchor('แก้ไขแผนขนส่ง','edit',linkTo('entry',id)))],
    ['รถและคนขับ',transportGroup('ข้อมูลรถและคนขับ',['carrier','plate','vehicle_type','driver','driverCode','driverPhone'])],
    ['เอกสารและ POD',transportBill(job.bill,data.invoice)+transportGroup('ข้อมูลเอกสาร',['documentTerms','amount','due','returned','penalty'])+documents+upload],
    ['การเงิน',groupDetails('ข้อมูลค่าบริการ',groups.financial,data)],
    ['Operations',groupDetails('การมอบหมาย',{operations_owner:'ผู้รับงาน',operations_status:'สถานะ'},data)+
      anchor('เปิดใบสั่งงานและมอบหมาย','send',linkTo('operations',id))+jobDocumentActions(id,'operations')],
    ['SOP',anchor('เปิด Checklist','clipboard',linkTo('sop',id))],
    ['ประวัติกิจกรรม',activity],
  ]):content;
  const drawer=showDrawer(data.jobCode||id,details);
  if(trade)bindInternationalWorkflow(drawer,job,async()=>{await openJob(id,refresh,reference);await refresh();});
  if(transport){
    const reload=async()=>{
      const tab=drawer.querySelector('[data-transport-tab][aria-pressed="true"]').dataset.transportTab;
      await openJob(id,refresh,reference,tab);
      await refresh();
    };
    bindTransportTabs(drawer);
    drawer.querySelectorAll('[data-transport-tab]')[Number(activeTab)]?.click();
    bindTransportStatus(drawer,job,reload);
    bindTransportBill(drawer,job,reload);
    drawer.querySelector('[data-upload-pod]')?.addEventListener('submit',safe(async event=>{
      event.preventDefault();
      const form=event.currentTarget, body=new FormData();
      body.append('job',JSON.stringify({revision:job.revision}));
      for(const file of form.elements.file.files)body.append(form.elements.category.value,file);
      await api(jobUrl(id),{method:'PUT',body});
      toast('อัปโหลดเอกสารแล้ว');
      await reload();
    }));
  }
  drawer.querySelector('[data-archive]')?.addEventListener('click',safe(async()=>{
    const verb=job.archived?'กู้คืน':'เก็บเข้าคลัง';
    if(!await ask(verb+'งานนี้?',job.archived?'งานจะกลับไปอยู่ในรายการที่ใช้งาน':'งานจะย้ายไปยังคลัง เอกสารและประวัติจะยังดูได้')) return;
    await api(jobUrl(id)+(job.archived?'/restore':''),{method:job.archived?'POST':'DELETE'});
    $('drawer').close();
    toast(verb+'งานแล้ว');
    refresh();
  }));
  drawer.querySelector('[data-detail-ops]')?.addEventListener('click',safe(async()=>{
    const {openOperations}=await import('./workflows.js');
    await openOperations(id,transport||trade);
  }));
}
function groupedRows(group) {
  if(!group)return '';
  if(!group.records.length)return empty('ยังไม่มีข้อมูลสำหรับกลุ่มที่เลือก','ลองเปลี่ยนตัวกรองหรือเลือกมิติอื่น');
  const fields=Object.keys(group.records[0]);
  const labels={label:group.label,rows:'รายการ',shipments:'Shipment ไม่ซ้ำ',revenue:'ยอดขาย (THB)',
    cost:'ต้นทุน (THB)',profit:'กำไร (THB)',penalty:'ค่าปรับ (THB)',bills:'บิลขนส่งไม่ซ้ำ'};
  return '<section class="panel table-card"><div class="table-meta"><strong>สรุปตาม '+html(group.label)+
    '</strong><small>แสดงสูงสุด 25 กลุ่ม · รายงานที่ส่งออกมีทุกกลุ่ม</small></div><div class="table-scroll"><table><thead><tr>'+
    fields.map(key=>'<th scope="col">'+html(labels[key])+'</th>').join('')+'</tr></thead><tbody>'+
    group.records.map(row=>'<tr>'+fields.map(key=>'<td>'+html(key==='label'?row[key]??'ไม่ระบุ':fmt(row[key]))+'</td>').join('')+'</tr>').join('')+
    '</tbody></table></div></section>';
}
function summaryCards(stats,scope) {
  if(scope==='operations')return cards([
    ['งานใน Operations',fmt(stats.operations.received),'send'],
    ['ปิดงานแล้ว',fmt(stats.operations.closed),'check','teal'],
    ['เกินกำหนด',fmt(stats.operations.overdue),'clock','amber'],
    ['งานที่เริ่ม SOP',fmt(stats.sop.started),'clipboard'],
    ['ขั้นตอน SOP ที่เสร็จ',fmt(stats.sop.done)+' / '+fmt(stats.sop.applicable),'check']
  ]);
  if(scope==='transport') return '<div class="section-head"><h2>ภาพรวมขนส่ง</h2><small>วันที่อ้างอิง '+html(dateText(stats.reference))+'</small></div>'+
    cards([['แถวเอกสารขนส่ง',fmt(stats.documents),'truck'],['บิลขนส่งไม่ซ้ำ',fmt(stats.bills),'file'],
      ['งานขนส่งที่ระบุได้',fmt(stats.transport_jobs||null),'truck','','งานที่มี Job ID หรือสถานะขนส่งโดยเฉพาะ'],
      ['รอดำเนินการ',fmt(stats.transport_known_states?stats.transport_pending:null),'clock'],
      ['กำลังขนส่ง',fmt(stats.transport_known_states?stats.transport_in_transit:null),'truck'],
      ['ส่งมอบแล้ว',fmt(stats.transport_known_states?stats.transport_delivered:null),'check'],
      ['งานรอเอกสาร',fmt(stats.transport_known_states?stats.transport_awaiting_documents:null),'file'],
      ['งานเสร็จสิ้น',fmt(stats.transport_known_states?stats.transport_completed:null),'check'],
      ['แถวที่ไม่มีเลขบิล',fmt(stats.unidentified_bill_rows),'warning','amber'],['Shipment ไม่ซ้ำ',fmt(stats.shipments),'box','teal'],
      ['ลูกค้า',fmt(stats.customers),'list'],['บริษัทขนส่ง',fmt(stats.carriers),'truck'],['รถที่พบ',fmt(stats.vehicles),'truck'],
      ['คืนบิลตรงเวลา',fmt(stats.on_time),'check','teal',stats.rate==null?'ยังไม่มีข้อมูลอัตรา':fmt(stats.rate)+'% ของบิลคืนแล้ว'],
      ['คืนบิลล่าช้า',fmt(stats.late),'clock','amber'],['รอคืนบิล',fmt(stats.waiting),'clock'],
      ['เกินกำหนด ยังไม่คืน',fmt(stats.overdue),'warning','amber'],['บิลที่วันที่ไม่ครบหรือขัดกัน',fmt(stats.missing),'warning','amber'],
      ['KPI ต่างจากต้นฉบับ',fmt(stats.kpi_mismatch),'warning','amber'],['ค่าปรับรวม',fmt(stats.penalty),'money','','THB'],
      ['รายได้ค่าบริการขนส่ง',fmt(stats.revenue),'money','','THB'],['ต้นทุนขนส่ง',fmt(stats.cost),'money','','THB'],
      ['กำไรขั้นต้น',fmt(stats.profit),'chart','','THB']]);
  if(scope==='international') return cards([
    ['งานนำเข้า',fmt(stats.imports),'import','teal'],['งานส่งออก',fmt(stats.exports),'send','purple'],['Shipment ไม่ซ้ำ',fmt(stats.shipments),'box'],
    ['ใบขนสินค้าไม่ซ้ำ',fmt(stats.declarations),'file'],['Gross Weight (kg)',fmt(stats.weight),'box'],['จำนวนหีบห่อ',rowsLabel(stats.packages),'box'],
    ...[['customsValue','Customs Value'],['duty','Import Duty'],['vat','VAT'],['tax','Total Tax']].map(([key,label])=>[label,currencyTotal(stats.customs,key),'money'])
  ])+'<div class="field-grid">'+Object.entries(stats.trade_states).map(([field,rows])=>
    groupDetails(tradeStatusLabels[field],Object.fromEntries(rows.map(({state})=>[state,state?valueText(field,state):'ยังไม่ระบุ'])),
      Object.fromEntries(rows.map(({state,total})=>[state,fmt(total)])))).join('')+'</div>';
  return cards([['ยอดขายบริการ',fmt(stats.revenue),'money','','THB'],['ต้นทุนบริการ',fmt(stats.cost),'money','','THB'],
    ['กำไรขั้นต้น',fmt(stats.profit),'chart','teal',fmt(stats.complete)+' รายการมีข้อมูลครบ'],
    ['Profit Margin',stats.margin==null?'ยังไม่มีข้อมูล':fmt(stats.margin)+'%','chart','purple'],
    ['ข้อมูลราคาไม่ครบ',fmt(stats.incomplete),'warning','amber']])+
    (stats.charts?'<section class="panel"><div class="section-head"><h2>รายได้ตามลูกค้าและประเภทบริการ</h2></div><div class="field-grid">'+
     [stats.charts.customer_revenue,stats.charts.financial.filter(row=>row.revenue!=null)].map((rows,i)=>
       '<div class="subpanel"><h3>'+(i?'ประเภทบริการ':'10 ลูกค้าตามยอดขาย')+'</h3>'+
        (rows.length?'<div class="detail-grid">'+rows.map(row=>'<div><span>'+html(row.label)+'</span><strong>'+html(fmt(row.value??row.revenue))+' THB</strong></div>').join('')+'</div>':'<small>ยังไม่มีข้อมูล</small>')+'</div>').join('')+'</div></section>':'');
}
export async function listing(root,{scope='sales',report=false,archived=false,unclassified=false,finance=false,stateKey=ctx.page,jobId=''}={}) {
  const token=ctx.sequence;
  const state=states[stateKey]||={sort:'day',dir:'desc',size:25,page:1,filters:{},hidden:[],selected:new Set(),exportScope:'filtered',service:unclassified?'Unclassified':''};
  const columns=COLUMNS[finance?'finance':scope];
  const options=await (ctx.options||Promise.resolve({}));
  if(token!==ctx.sequence||!root.isConnected) return;
  const tabs=scope==='international'?'<div class="tabs" aria-label="ประเภทงานระหว่างประเทศ">'+
    [['','All International Jobs'],['Import','Import'],['Export','Export']].map(([value,label])=>button(label,null,
      'data-trade="'+value+'" aria-pressed="'+(state.service===value)+'"','tab '+(state.service===value?'active':''))).join('')+'</div>':'';
  const transportActions=scope==='transport'?'<div class="actions">'+button('ข้อมูลบริษัท รถ คนขับ และเส้นทาง','list','data-master')+
    (dataset==='real'?button('ข้อมูลสัปดาห์แรก ต.ค. 2023','clock','data-first-week'):'')+'</div>':'';
  root.innerHTML=transportActions+tabs+filterForm(scope,state.filters,options,report,Boolean(tabs)||unclassified)+
    '<div data-list-metrics></div><div data-list-content>'+skeleton()+'</div>';
  const results=root.querySelector('[data-list-content]');
  const metrics=root.querySelector('[data-list-metrics]');
  let controller,current;
  const queryArgs=()=>({...state.filters,service:state.service||state.filters.service,scope,archived:archived?1:undefined,
    page:state.page,size:state.size,sort:state.sort,dir:state.dir});
  const repaint=()=>{
    if(!current) return;
    const exportOpen=Boolean(results.querySelector('[data-export-menu][open]'));
    const columnsOpen=Boolean(results.querySelector('details.menu[open]:not([data-export-menu])'));
    const all={scope,service:state.service,archived:archived?1:undefined,
      reference:state.filters.reference,group:state.filters.group,sort:state.sort,dir:state.dir};
    results.innerHTML=table(current,state,columns.filter(col=>!state.hidden.includes(col)),columns,queryArgs(),all,archived);
    results.querySelector('[data-export-menu]').open=exportOpen;
    results.querySelector('details.menu:not([data-export-menu])').open=columnsOpen;
  };
  const refresh=safe(async (withMetrics=false)=>{
    controller?.abort();
    controller=new AbortController();
    const signal=controller.signal;
    const args=queryArgs();
    results.setAttribute('aria-busy','true');
    try {
      const needed=(scope!=='sales'||finance)&&withMetrics;
      const [data,stats]=await Promise.all([api('/api/jobs?'+qs(args),{signal}),
        needed?api('/api/summary?'+qs({...args,charts:finance||scope==='transport'?1:undefined}),{signal}):null]);
      if(token!==ctx.sequence||signal.aborted) return;
      state.page=data.page;
      current=data;
      repaint();
      if(stats){
        metrics.innerHTML=summaryCards(stats,scope)+groupedRows(stats.grouping);
        if(scope==='transport')transportCharts(metrics,stats);
      }
    } catch(error) {
      if(error.name!=='AbortError'&&token===ctx.sequence){results.innerHTML=empty('โหลดรายการไม่ได้',error.message);metrics.innerHTML='';}
      throw error;
    } finally {if(!signal.aborted) results.removeAttribute('aria-busy');}
  });
  const resetSelected=()=>{
    state.selected.clear();
    if(state.exportScope==='selected')state.exportScope='filtered';
  };
  bindFilters(root,filters=>{resetSelected();state.filters=filters;state.page=1;refresh(true);});
  root.querySelector('[data-master]')?.addEventListener('click',safe(editMaster));
  root.querySelector('[data-first-week]')?.addEventListener('click',()=>{
    const form=root.querySelector('[data-filters]');
    for(const field of form.elements) if(field.name&&field.name!=='group')field.value='';
    if(form.elements.period)form.elements.period.value='custom';
    form.elements.from.value='2023-10-01';
    form.elements.to.value='2023-10-07';
    form.elements.reference.value='2023-10-07';
    form.requestSubmit();
  });
  root.querySelectorAll('[data-trade]').forEach(tab=>tab.addEventListener('click',()=>{
    resetSelected();
    state.service=tab.dataset.trade;
    state.page=1;
    for(const choice of root.querySelectorAll('[data-trade]')){
      const active=state.service===choice.dataset.trade;
      choice.classList.toggle('active',active);
      choice.setAttribute('aria-pressed',active);
    }
    refresh(true);
  }));
  results.addEventListener('change',safe(async event=>{
    const {dataset,value,checked}=event.target;
    if('exportScope' in dataset){
      state.exportScope=value;
      repaint();
      results.querySelector('[data-export-scope]').focus();
    }
    if(dataset.selectJob){
      if(checked&&state.selected.size>=100){
        event.target.checked=false;
        throw Error('เลือกส่งออกได้สูงสุด 100 งานต่อครั้ง');
      }
      if(checked)state.selected.add(dataset.selectJob);
      else state.selected.delete(dataset.selectJob);
      state.exportScope=state.selected.size?'selected':'filtered';
      repaint();
      [...results.querySelectorAll('[data-select-job]')].find(input=>input.dataset.selectJob===dataset.selectJob)?.focus();
    }
    if('size' in dataset){state.size=Number(value);state.page=1;await refresh();}
    if(dataset.column) {
      if(!checked && state.hidden.length===columns.length-1){event.target.checked=true;return;}
      state.hidden=checked?state.hidden.filter(col=>col!==dataset.column):[...state.hidden,dataset.column]; repaint();
    }
  }));
  results.addEventListener('click',safe(async event=>{
    const ctrl=event.target.closest('button[data-page],button[data-sort],button[data-detail],button[data-ops],button[data-restore]');
    if(!ctrl||ctrl.disabled) return;
    const {page,sort,detail,ops,restore}=ctrl.dataset;
    if(page){state.page=Number(page);await refresh();}
    if(sort){state.dir=(state.sort===sort&&state.dir==='asc')?'desc':'asc';state.sort=sort;state.page=1;await refresh();}
    if(detail||restore) await openJob(detail||restore,()=>refresh(true),state.filters.reference);
    if(ops){const {openOperations}=await import('./workflows.js');await openOperations(ops,true);}
  }));
  await refresh(true);
  if(jobId&&token===ctx.sequence)await openJob(jobId,()=>refresh(true),state.filters.reference);
}

