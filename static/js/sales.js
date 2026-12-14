import {$,anchor,api,ask,attachmentLink,button,ctx,empty,fmt,html,icon,jobDocumentActions,jobUrl,linkTo,qs,safe,showDrawer,skeleton,toast,typeBadge,types} from './ui.js';
import {openOperations} from './workflows.js';

const origins=['EXW','FCA','CPT','CIP','DAP','DPU','DDP','FAS','FOB','CFR','CIF'];
const jobStates=['PENDING','IN PROGRESS','CLOSE','CANCELLED'];
const itemNumbers=new Set(['quantity','unitPrice','value','dutyRate','dutyAmount','packages','weight','netWeight']);
const allowFiles='.pdf,.xlsx,.xls,.csv,.png,.jpg,.jpeg,.docx';
const dateKey=key=>ctx.config.dates.includes(key);
const numericKey=key=>ctx.config.numbers.includes(key);
const keySet=(...groups)=>Object.assign({},...groups.map(name=>ctx.config.groups[name]));
const documentOptions=()=>ctx.config.documentTypes.map(label=>'<label>'+html(label)+'<input type="file" name="'+html(label)+'" accept="'+allowFiles+'" multiple></label>').join('');
const masterNames={carrier:'carriers',plate:'vehicles',driver:'drivers',route:'routes'};
const fieldsPanel=(heading,content)=>'<section class="panel"><div class="panel-head"><h2>'+html(heading)+'</h2></div>'+content+'</section>';
const formField=(name,label,value='',required=false,master={})=> {
  const mandatory=required?' required':'';
  const wide=['documentTerms','note'].includes(name);
  const list=name==='status'?jobStates:name==='incoterm'?origins:name==='mode'?['Air','Sea','Road','Rail','Courier','Multimodal']:
    name==='priority'?['Normal','High','Urgent']:(master[masterNames[name]]||[]).map(row=>row[name]);
  const opts=list.length?' list="values-'+name+'"':'';
  const kind=dateKey(name)?'date':numericKey(name)?'number':name==='email'?'email':name==='phone'?'tel':'text';
  if(kind==='date'&&value) value=String(value).slice(0,10);
  const field=wide?'<textarea name="'+name+'" maxlength="12000">'+html(value)+'</textarea>':
    '<input name="'+name+'" type="'+kind+'" value="'+html(value)+'"'+mandatory+opts+
      (kind==='number'?' step="any"':' maxlength="1024"')+'>'+
      (list.length?'<datalist id="values-'+name+'">'+list.map(option=>'<option value="'+html(option)+'"></option>').join('')+'</datalist>':'');
  return '<label class="'+(wide?'wide':'')+'">'+html(label)+(required?' *':'')+field+'</label>';
};
function formFields(fields,data,required=false,master={}) {
  return '<div class="field-grid">'+Object.entries(fields).map(([key,label])=>
    formField(key,label,data[key]??'',required&&['day','customer'].includes(key),master)).join('')+'</div>';
}
function serviceSelect(service) {
  return '<label class="control">ประเภทงาน <select name="service">'+types.map(type=>'<option '+(type===service?'selected':'')+'>'+type+'</option>').join('')+'</select></label>';
}
function itemMarkup(items, legacy) {
  const columns=ctx.config.groups.item;
  return '<div class="actions">'+button('เพิ่มรายการสินค้า','plus','data-add-item')+'</div>'+
    (legacy?'<p class="notice">รายการสินค้าเดิม '+html(legacy)+'</p>':'')+
    '<div class="table-scroll space-top"><table class="item-table"><thead><tr>'+
    Object.values(columns).map(label=>'<th scope="col">'+html(label)+'</th>').join('')+'<th scope="col">ลบ</th></tr></thead><tbody data-items>'+
    items.map(item=>itemRow(item)).join('')+'</tbody></table></div><small data-item-hint '+(items.length?'hidden':'')+'>ยังไม่มีรายการสินค้า</small>';
}
function itemRow(data={}) {
  return '<tr>'+Object.entries(ctx.config.groups.item).map(([key,label])=>'<td><input name="'+key+'" aria-label="'+html(label)+
    '" type="'+(itemNumbers.has(key)?'number':'text')+'" value="'+html(data[key]??'')+'"'+(itemNumbers.has(key)?' step="any"':' maxlength="4000"')+'></td>').join('')+
    '<td>'+button('ลบ','x','data-remove-item','secondary small')+'</td></tr>';
}
function collectFields(form) {
  const data={};
  for (const control of form.querySelectorAll('input[name],select[name],textarea[name]')) {
    if (control.type!=='file' && !control.closest('[data-items],[data-legacy]')) data[control.name]=control.value;
  }
  return data;
}
function collectItems(form) {
  return [...form.querySelectorAll('[data-items] tr')].map(row=>Object.fromEntries(
    [...row.querySelectorAll('input')].map(input=>[input.name,input.value])
  )).filter(item=>Object.values(item).some(Boolean));
}
function bindItems(form) {
  form.addEventListener('click',event=>{
    const ctrl=event.target.closest('[data-add-item],[data-remove-item]');
    if(!ctrl) return;
    if(ctrl.hasAttribute('data-add-item')){
      const items=form.querySelector('[data-items]');
      if(items.rows.length>=500){toast('งานหนึ่งมีได้สูงสุด 500 รายการสินค้า',true);return;}
      items.insertAdjacentHTML('beforeend',itemRow());
      items.lastElementChild.querySelector('input')?.focus();
    }else ctrl.closest('tr').remove();
    form.querySelector('[data-item-hint]').hidden=Boolean(form.querySelector('[data-items] tr'));
  });
  form.addEventListener('input',event=>{
    const field=event.target;
    const row=field.closest('[data-items] tr');
    if(!row||!['quantity','unitPrice'].includes(field.name)) return;
    const lookup=name=>row.querySelector('[name="'+name+'"]');
    if(lookup('quantity').value!==''&&lookup('unitPrice').value!==''){
      lookup('value').value=(Number(lookup('quantity').value)*Number(lookup('unitPrice').value)).toFixed(2);
    }
  });
}
function financeCalc(form) {
  const node=form.querySelector('[data-finance]');
  const price=form.elements.price.value,cost=form.elements.cost.value;
  const profit=price!==''&&cost!==''?Number(price)-Number(cost):null;
  const margin=profit!=null&&Number(price)!==0?fmt(profit*100/Number(price))+'%':'ยังไม่มีข้อมูล';
  node.textContent='กำไรขั้นต้น '+fmt(profit)+(profit==null?'':' THB')+' · Profit Margin '+margin;
}
async function manual(root,id,service) {
  const seq=ctx.sequence;
  root.innerHTML=skeleton();
  const job=id?await api(jobUrl(id)):null;
  const master=await api('/api/transport/master').catch(()=>({}));
  if(seq!==ctx.sequence || !root.isConnected) return;
  if(job?.archived){root.innerHTML=empty('งานนี้อยู่ในคลัง','กู้คืนก่อนแก้ไขจากเมนูจัดการข้อมูล');return;}
  const init=job?.data||{service:['Import','Export'].includes(service)?service:'Transport',status:'PENDING'};
  let draft={...init};
  const legacy=Object.entries(job?.legacy||{}).filter(([,value])=>['string','number'].includes(typeof value)||value==null);
  const showLegacy=legacy.length?'<details class="panel"><summary>แก้ไขคอลัมน์เดิม</summary><div class="field-grid space-top" data-legacy>'+
    legacy.map(([key,value],index)=>'<label>'+html(key||'คอลัมน์ไม่มีชื่อ')+'<textarea name="legacy-'+index+'" maxlength="12000">'+html(value??'')+'</textarea></label>').join('')+
    '</div></details>':'';
  const goods=Array.isArray(init.items)?init.items:[];
  root.innerHTML='<form id="manual-job">'+
    fieldsPanel(id?'แก้ไขงานขาย':'เลือกประเภทงาน',serviceSelect(draft.service))+
    fieldsPanel('ข้อมูลทั่วไป',formFields(ctx.config.groups.general,draft,!job))+
    '<div data-dynamic></div>'+
    fieldsPanel('รายการสินค้า',itemMarkup(goods,typeof init.items==='string'?init.items:''))+
    fieldsPanel('ข้อมูลค่าบริการ',formFields(ctx.config.groups.financial,draft)+'<p class="notice" data-finance></p>')+
    showLegacy+
    fieldsPanel('เอกสารแนบ','<div class="field-grid">'+documentOptions()+'</div>'+
      (job?.documents.length?'<div class="file-links space-top">'+job.documents.map(attachmentLink).join('')+'</div>':''))+
    (job&&['Import','Export'].includes(draft.service)?jobDocumentActions(id,draft.service==='Import'?'import-declaration':'export-declaration'):'')+
    '<div class="actions"><button type="submit" class="btn primary" name="intent" value="save">'+icon('check')+'บันทึกงานขาย</button>'+
    '<button type="submit" class="btn secondary" name="intent" value="operations">'+icon('send')+'บันทึกและสร้างคำสั่งงาน Operations</button>'+
    button('ล้างฟอร์ม','refresh','data-clear')+(job?anchor('ยกเลิกการแก้ไข','x',linkTo('sales')):'')+
    '</div></form>';
  const form=$('manual-job');
  const fieldGroup=()=> {
    const content=draft.service==='Transport'?fieldsPanel('ข้อมูลขนส่ง',formFields(ctx.config.groups.transport,draft,false,master)):
      ['Import','Export'].includes(draft.service)?fieldsPanel('ข้อมูลนำเข้าและส่งออก',formFields(ctx.config.groups.international,draft)):'';
    form.querySelector('[data-dynamic]').innerHTML=content;
  };
  fieldGroup();
  bindItems(form);
  financeCalc(form);
  form.elements.service.addEventListener('change',()=>{
    draft={...draft,...collectFields(form)};
    fieldGroup();
  });
  form.querySelector('[data-dynamic]').addEventListener('change',event=>{
    const {name,value}=event.target;
    const row=(master[masterNames[name]]||[]).find(item=>item[name]===value);
    if(!row)return;
    const fields={plate:['carrier','vehicle_type'],driver:['carrier','plate','driverPhone','driverCode'],route:['routeName','origin','destination']};
    for(const key of fields[name]||[]){
      const source={driverPhone:'phone',driverCode:'code'}[key]||key;
      if(form.elements[key]&&!form.elements[key].value&&row[source])form.elements[key].value=row[source];
    }
  });
  form.addEventListener('input',event=>{if(['price','cost'].includes(event.target.name)) financeCalc(form);});
  form.querySelector('[data-clear]').addEventListener('click',safe(async()=>{
    if(!await ask(job?'คืนค่าฟอร์มหรือไม่?':'ล้างฟอร์มหรือไม่?',job?'จะโหลดค่าที่บันทึกไว้ล่าสุด':'ข้อมูลที่กรอกไว้ในฟอร์มจะถูกล้าง'))return;
    await manual(root,id,service);
  }));
  form.addEventListener('submit',safe(async event=>{
    event.preventDefault();
    const intent=event.submitter?.value;
    const submitted={...collectFields(form)};
    if(job) {
      submitted.revision=job.revision;
      for(const key of Object.keys(submitted)) {
        if(key==='revision') continue;
        const previous=dateKey(key)?String(init[key]??'').slice(0,10):String(init[key]??'');
        if(String(submitted[key])===previous) delete submitted[key];
      }
    }
    const newItems=collectItems(form);
    const normalize = items=>items.map(item=>Object.fromEntries(Object.keys(ctx.config.groups.item)
      .map(key=>[key,String(item[key]??'')])));
    if(!job||JSON.stringify(normalize(newItems))!==JSON.stringify(normalize(goods))){
      if(newItems.length||Array.isArray(init.items)) submitted.items=newItems;
    }
    const raw={};
    legacy.forEach(([key,value],index)=>{
      const edited=form.elements.namedItem('legacy-'+index).value;
      if(edited!==String(value??''))raw[key]=edited;
    });
    if(Object.keys(raw).length) submitted.legacy=raw;
    if(intent==='operations')submitted.receiveOperations=true;
    const upload=new FormData();
    upload.append('job',JSON.stringify(submitted));
    for(const category of ctx.config.documentTypes) {
      for(const file of form.elements.namedItem(category).files) {
        if(file.size>25*1024*1024) throw Error('ไฟล์แนบแต่ละไฟล์ต้องไม่เกิน 25 MB');
        upload.append(category,file);
      }
    }
    const controls=[...form.querySelectorAll('button[type=submit]')];
    controls.forEach(control=>control.disabled=true);
    try {
      const result=await api(id?jobUrl(id):'/api/jobs',{method:id?'PUT':'POST',body:upload});
      ctx.options=api('/api/options').catch(()=>({}));
      toast('บันทึกงานขายสำเร็จ');
      location.hash=linkTo(intent==='operations'?'operations':'sales',intent==='operations'?result.id:undefined);
    } finally {controls.forEach(control=>control.disabled=false);}
  }));
}

function previewEditor(row,apply,pdf=false) {
  const original=row.data;
  const values={...original};
  const groups=pdf?['general','international','transport','financial']:['general','transport','international','financial'];
  const measuresGroup=pdf&&values.service!=='Transport'?'international':'transport';
  const editor=showDrawer(pdf?'ตรวจสอบข้อมูลใบขนสินค้า':'ตรวจสอบแถว '+row.row,
    '<form id="preview-edit" class="preview-editor">'+serviceSelect(values.service)+
    groups.map(group=>{
      const fields=Object.fromEntries(Object.entries(ctx.config.groups[group]).filter(([key])=>
        !['weight','packages'].includes(key)||group===measuresGroup));
      const open=group==='general'||(pdf&&group==='international');
      const label={general:'ข้อมูลทั่วไป',transport:'ข้อมูลขนส่ง',international:'ข้อมูลนำเข้าและส่งออก',financial:'ข้อมูลค่าบริการ'}[group];
      return '<details class="subpanel" '+(open?'open':'')+'><summary>'+html(label)+
        '</summary><div class="space-top">'+formFields(fields,values)+'</div></details>';
    }).join('')+
    '<section class="subpanel"><h3>รายการสินค้า</h3>'+itemMarkup(Array.isArray(values.items)?values.items:[])+'</section>'+
    '<button type="submit" class="btn primary">'+icon('check')+'อัปเดตตัวอย่าง</button></form>');
  const form=editor.querySelector('form');
  bindItems(form);
  form.addEventListener('submit',safe(async event=>{
    event.preventDefault();
    const changed=collectFields(form);
    const items=collectItems(form);
    if(items.length||Array.isArray(original.items)) changed.items=items;
    $('drawer').close();
    await apply(changed);
  }));
}

function importPanel(root) {
  root.innerHTML='<section class="panel"><div class="section-head"><h2>นำเข้าข้อมูลจากไฟล์</h2></div>'+
    '<div class="step-indicator"><span class="active">1 เลือกไฟล์</span><span>2 ตรวจสอบและจับคู่ข้อมูล</span><span>3 ยืนยันผล</span></div>'+
    '<div class="drop" data-drop>'+icon('upload')+'<strong>ลากไฟล์มาวางที่นี่</strong><small>XLSX, XLS, CSV, PDF · สูงสุด 25 MB</small>'+
    button('เลือกไฟล์','plus','data-browse','primary')+'<input type="file" accept=".xlsx,.xls,.csv,.pdf" hidden data-source></div>'+
    '<p class="muted space-top" data-file-progress></p><div data-file-preview></div></section>';
  let staged, settings, review;
  const host=root.querySelector('[data-file-preview]');
  const message=root.querySelector('[data-file-progress]');
  const status={ready:['พร้อมบันทึก','green'],invalid:['ข้อมูลไม่ครบ/ไม่ถูกต้อง','red'],duplicate:['ซ้ำ · ข้าม','amber'],update:['อัปเดต','blue'],grouped:['รวมรายการสินค้า','purple']};
  let requestNumber=0, uploadNumber=0;
  const mappings=()=>{
    const cols=review.headers;
    const targets={...keySet('general','transport','international','financial'), service:'ประเภทงาน',
      ...Object.fromEntries(Object.entries(ctx.config.groups.item).map(([key,label])=>['item.'+key,'สินค้า · '+label]))};
    return '<details class="subpanel" data-map-details><summary>จับคู่คอลัมน์ ('+Object.keys(review.mapping).length+')</summary>'+
      '<div class="field-grid space-top">'+Object.entries(targets).map(([key,label])=>'<label>'+html(label)+'<select data-map="'+key+'">'+
      '<option value="">ไม่จับคู่</option>'+cols.map((col,i)=>'<option value="'+i+'" '+(review.mapping[key]===i?'selected':'')+'>'+
        html((i+1)+' · '+(col||'ไม่มีชื่อ'))+'</option>').join('')+'</select></label>').join('')+'</div>'+
      '<div class="actions space-top">'+button('ตรวจสอบการจับคู่','filter','data-apply-mapping','primary')+'</div></details>';
  };
  const metrics=(summary)=>'<div class="detail-grid subpanel">'+[
    ['จำนวนแถว',summary.total],['พร้อมเพิ่ม / เพิ่มสำเร็จ',summary.inserted],['อัปเดต',summary.updated],
    ['ข้อมูลซ้ำ',summary.duplicates],['ข้อมูลไม่สมบูรณ์',summary.invalid],['ข้าม',summary.skipped],['แถวสินค้าที่รวม',summary.grouped]
  ].map(([label,n])=>'<div><span>'+label+'</span><strong>'+fmt(n)+'</strong></div>').join('')+'</div>';
  const errors=summary=>summary.errors?.length?'<details class="subpanel"><summary>รายละเอียดข้อผิดพลาด ('+fmt(summary.errors.length)+
    (summary.invalid>summary.errors.length?' รายการแรก':'')+')</summary><div class="event-list space-top">'+summary.errors.map(error=>
    '<small>แถว '+error.row+' · '+html(error.error)+'</small>').join('')+'</div></details>':'';
  const render=()=>{
    const finalPage=Math.max(1,Math.ceil(review.total/25));
    const stageIndicator=root.querySelectorAll('.step-indicator span');
    stageIndicator.forEach((node,index)=>node.classList.toggle('active',index===1));
    host.innerHTML='<div class="section-head space-top"><h2>'+html(staged.file)+'</h2></div>'+
      (!staged.pdf?'<div class="field-grid"><label>Sheet<select data-sheet>'+staged.sheets.map(sheet=>
        '<option '+(sheet===review.sheet?'selected':'')+'>'+html(sheet)+'</option>').join('')+'</select></label>'+
        '<label>แถวหัวคอลัมน์ (1–30)<input type="number" min="1" max="30" value="'+review.header+'" data-header></label><div>'+
        button('อ่านหัวตาราง','refresh','data-read-header')+'</div></div>'+mappings():
      review.scan?'<p class="notice warning">ไม่พบข้อความที่อ่านได้ใน PDF สแกน ใช้ OCR หรือกรอกข้อมูลในตัวอย่าง แล้วจึงแนบ PDF นี้เข้ากับงาน</p>':
        '<p class="notice">ตรวจสอบข้อมูลที่อ่านได้ก่อนยืนยัน ช่องที่อ่านไม่ได้ยังเว้นว่าง</p>')+
      (review.pdf_details?'<p class="notice">ตรวจแล้ว '+fmt(review.pdf_details.pages)+' หน้า · อ่านได้ '+fmt(review.rows[0]?.data.items?.length||0)+' รายการสินค้า</p>'+
        (review.pdf_details.warnings.length?'<ul class="notice warning">'+review.pdf_details.warnings.map(item=>'<li>'+html(item)+'</li>').join('')+'</ul>':''):'')+
      (review.excerpt?'<details class="subpanel"><summary>ข้อความจาก PDF</summary><pre class="source">'+html(review.excerpt)+'</pre></details>':'')+
      metrics(review)+errors(review)+
      '<div class="table-scroll"><table><thead><tr><th>แถว</th><th>ประเภท</th><th>Shipment</th><th>D/O</th><th>Invoice</th><th>ลูกค้า</th><th>ผลตรวจสอบ</th><th>จัดการ</th></tr></thead><tbody>'+
      review.rows.map(row=>{
        const matches=row.matches||[];
        return '<tr><td>'+row.row+'</td><td>'+typeBadge(row.data.service)+'</td><td>'+html(row.data.shipment||'—')+
          '</td><td>'+html(row.data.delivery||'—')+'</td><td>'+html(row.data.invoice||'—')+'</td><td>'+html(row.data.customer||'—')+
          '</td><td><span class="badge '+status[row.status][1]+'">'+status[row.status][0]+'</span>'+
          (row.error?' <small>'+html(row.error)+'</small>':'')+'</td><td><div class="actions">'+
          button('แก้ไข','edit','data-fix="'+row.row+'"','secondary small')+
          (matches.length===1&&!matches[0].archived?
            button(row.status==='update'?'ข้าม':'เลือกอัปเดต',null,'data-update="'+row.row+'"','secondary small'):'')+
          matches.map(match=>anchor('ดูงานเดิม','eye',linkTo('entry',match.id),'secondary small','target="_blank" rel="noopener"')).join('')+
          '</div></td></tr>';
      }).join('')+'</tbody></table></div>'+
      '<div class="pager"><small>หน้าตัวอย่าง '+review.page+' / '+finalPage+'</small><div class="actions">'+
      button('ก่อนหน้า','left','data-review-page="'+(review.page-1)+'" '+(review.page<=1?'disabled':''))+
      button('ถัดไป','right','data-review-page="'+(review.page+1)+'" '+(review.page>=finalPage?'disabled':''))+
      '</div></div><div class="actions">'+button('ยืนยันนำเข้า','check','data-commit '+(!review.inserted&&!review.updated?'disabled':''),'primary')+'</div>';
  };
  const inspect=async()=>{
    const number=++requestNumber;
    message.textContent='กำลังอ่านและตรวจสอบข้อมูล…';
    const data=await api('/api/imports/'+staged.token+'/preview',{method:'POST',body:settings});
    if(number!==requestNumber||!root.isConnected)return;
    review=data;
    message.textContent='';
    render();
  };
  const editRow=row=>previewEditor(row,async changed=>{
    settings.edits[row.row]=changed;
    await inspect();
  },staged.pdf);
  const load=safe(async file=>{
    if(!file)return;
    if(file.size>25*1024*1024)throw Error('ไฟล์มีขนาดเกิน 25 MB');
    const attempt=++uploadNumber;
    ++requestNumber;
    message.textContent='กำลังตรวจสอบไฟล์…';
    host.innerHTML=skeleton();
    const fd=new FormData();fd.append('file',file);
    try {
      const fileStage=await api('/api/preview',{method:'POST',body:fd});
      if(attempt!==uploadNumber||!root.isConnected)return;
      staged=fileStage;
      settings={sheet:staged.sheet,page:1,edits:{},choices:{}};
      await inspect();
      if(attempt===uploadNumber&&root.isConnected&&staged.pdf&&review?.rows[0]&&!review.pdf_details?.blocked){
        editRow(review.rows[0]);
      }
    } catch(error){
      if(attempt!==uploadNumber||!root.isConnected)return;
      host.innerHTML=empty('ตรวจสอบไฟล์ไม่สำเร็จ',error.message);
      message.textContent='';
      throw error;
    }
  });
  const source=root.querySelector('[data-source]');
  root.querySelector('[data-browse]').addEventListener('click',()=>source.click());
  source.addEventListener('change',()=>{const [file]=source.files;source.value='';load(file);});
  const drop=root.querySelector('[data-drop]');
  drop.addEventListener('dragover',event=>{event.preventDefault();drop.classList.add('drag');});
  drop.addEventListener('dragleave',()=>drop.classList.remove('drag'));
  drop.addEventListener('drop',event=>{event.preventDefault();drop.classList.remove('drag');load(event.dataTransfer.files[0]);});
  host.addEventListener('change',safe(async event=>{
    if(event.target.matches('[data-sheet]')){
      settings={sheet:event.target.value,page:1,edits:{},choices:{}};
      await inspect();
    }
  }));
  host.addEventListener('click',safe(async event=>{
    const control=event.target.closest('button');
    if(!control||control.disabled||!review)return;
    const data=control.dataset;
    if('applyMapping' in data){
      settings.header=review.header;
      settings.mapping=Object.fromEntries([...host.querySelectorAll('[data-map]')].filter(field=>field.value!=='').map(field=>[field.dataset.map,Number(field.value)]));
      settings.page=1;settings.edits={};settings.choices={};
      await inspect();
    }else if('readHeader' in data){
      settings.header=host.querySelector('[data-header]').value;
      delete settings.mapping;
      settings.page=1;settings.edits={};settings.choices={};
      await inspect();
    }else if(data.reviewPage){
      settings.page=Number(data.reviewPage);
      await inspect();
    }else if(data.fix){
      editRow(review.rows.find(row=>row.row===Number(data.fix)));
    }else if(data.update){
      const row=review.rows.find(item=>item.row===Number(data.update));
      settings.choices[data.update]=row.status==='update'?'skip':'update';
      await inspect();
    }else if('commit' in data){
      if(!await ask('ยืนยันการนำเข้า',fmt(review.inserted)+' งานใหม่ · '+fmt(review.updated)+' งานที่เลือกอัปเดต · '+fmt(review.skipped)+' แถวที่ข้าม'))return;
      control.disabled=true;
      try{
        const result=await api('/api/imports/'+staged.token+'/commit',{method:'POST',body:{...settings,digest:review.digest}});
        ctx.options=api('/api/options').catch(()=>({}));
        root.querySelectorAll('.step-indicator span').forEach((node,index)=>node.classList.toggle('active',index===2));
        host.innerHTML='<div class="notice">บันทึกการนำเข้าสำเร็จ · '+html(result.file)+' / '+html(result.sheet)+'</div>'+
          metrics(result)+errors(result)+'<div class="actions">'+
          (result.job_ids?.[0]?anchor('เปิดงานขาย','edit',linkTo('entry',result.job_ids[0]))+
            anchor('เปิด Operations','send',linkTo('operations',result.job_ids[0]))+
            anchor('เปิด SOP','clipboard',linkTo('sop',result.job_ids[0])):'')+
          anchor('ดูประวัติการนำเข้า','clipboard',linkTo('history'))+'</div>';
        toast('นำเข้าข้อมูลสำเร็จ');
      }finally{control.disabled=false;}
    }
  }));
}

export async function salesEntry(root, id, tab='manual', service) {
  const forceManual=Boolean(id);
  root.innerHTML='<div class="tabs"><a href="#entry" class="tab '+(tab==='manual'||forceManual?'active':'')+
    '">กรอกข้อมูลด้วยตนเอง</a><a href="#entry?tab=file" class="tab '+(tab==='file'&&!forceManual?'active':'')+
    '">นำเข้าข้อมูลจากไฟล์</a></div><div data-sales-form></div>';
  const body=root.querySelector('[data-sales-form]');
  if(tab==='file'&&!forceManual) importPanel(body);
  else await manual(body,id,service);
}

