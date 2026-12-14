import {api,button,ctx,fmt,html,icon,jobUrl,safe,showDrawer,toast} from './ui.js';

const masterTitles={carriers:'บริษัทขนส่ง',vehicles:'รถ',drivers:'คนขับ',routes:'เส้นทาง'};
const masterLabels={carrier:'บริษัทขนส่ง',plate:'ทะเบียนรถ',driver:'คนขับ',route:'รหัสเส้นทาง',
  code:'รหัสอ้างอิง',contact:'ผู้ติดต่อ',phone:'เบอร์โทร',status:'สถานะที่บันทึก',
  vehicle_type:'ประเภทรถ',capacity:'ความสามารถในการบรรทุก',routeName:'ชื่อเส้นทาง',origin:'ต้นทาง',destination:'ปลายทาง'};

export async function editMaster() {
  const drawer=showDrawer('ข้อมูลอ้างอิงขนส่ง','<div class="field-grid"><label>ประเภทข้อมูล<select data-master-kind>'+
    Object.entries(masterTitles).map(([key,label])=>'<option value="'+key+'">'+label+'</option>').join('')+
    '</select></label><label>ค้นหา<input type="search" data-master-search></label></div>'+
    '<label class="control space-top">เลือกรายการ<select data-master-record></select></label><form class="space-top" data-master-form></form>');
  const kind=drawer.querySelector('[data-master-kind]');
  const select=drawer.querySelector('[data-master-record]');
  const search=drawer.querySelector('[data-master-search]');
  const form=drawer.querySelector('[data-master-form]');
  let items=[], request=0;
  const fields=()=>ctx.config.transportMaster[kind.value];
  const renderForm=()=>{
    const item=items[select.value]||{};
    form.innerHTML='<div class="field-grid">'+fields().map((key,i)=>'<label>'+masterLabels[key]+
      '<input name="'+key+'" value="'+html(item[key]||'')+'" maxlength="250"'+(i===0?' required'+(select.value?' readonly':''):'')+'></label>').join('')+
      '</div><button type="submit" class="btn primary space-top">'+icon('check')+'บันทึกข้อมูลอ้างอิง</button>';
  };
  const renderList=(name='')=>{
    const key=fields()[0];
    const needle=search.value.trim().toLowerCase();
    select.innerHTML='<option value="">เพิ่มรายการ</option>'+items.map((item,i)=>String(item[key]).toLowerCase().includes(needle)?
      '<option value="'+i+'"'+(item[key]===name?' selected':'')+'>'+html(item[key])+'</option>':'').join('');
    renderForm();
  };
  const load=async (name='')=>{
    const current=++request;
    const data=await api('/api/transport/master?kind='+kind.value);
    if(current!==request)return;
    items=data;
    renderList(name);
  };
  kind.addEventListener('change',safe(async()=>{search.value='';select.replaceChildren();form.replaceChildren();await load();}));
  select.addEventListener('change',renderForm);
  search.addEventListener('input',()=>renderList());
  form.addEventListener('submit',safe(async event=>{
    event.preventDefault();
    const data=Object.fromEntries(new FormData(form));
    const category=kind.value;
    const name=data[fields()[0]].trim();
    await api('/api/transport/master/'+category,{method:'PUT',body:data});
    toast('บันทึกข้อมูลอ้างอิงแล้ว');
    if(category===kind.value){search.value='';await load(name);}
  }));
  await load();
}

export function transportStatusForm(job) {
  const data=job.data;
  return '<form data-transport-status class="subpanel"><h3>อัปเดตสถานะขนส่ง</h3><div class="field-grid">'+
    '<label>สถานะ<select name="status" required><option value="">เลือกสถานะ</option>'+ctx.config.transportStates.map(state=>
      '<option'+(state===data.transportStatus?' selected':'')+'>'+html(state)+'</option>').join('')+'</select></label>'+
    '<label>ผู้ดำเนินการ<input name="actor" maxlength="250" required></label>'+
    '<label data-actual hidden>วันที่ดำเนินการจริง<input type="date" name="actual"></label>'+
    '<label>หมายเหตุ<input name="note" maxlength="2000"></label></div>'+
    '<button class="btn primary space-top" type="submit">'+icon('check')+'บันทึกสถานะ</button></form>';
}

export function bindTransportStatus(drawer,job,refresh) {
  const form=drawer.querySelector('[data-transport-status]');
  if(!form)return;
  const updateDate=()=>{
    const key={ 'Picked Up':'pickedUpDay', Delivered:'deliveredDay' }[form.elements.status.value];
    form.querySelector('[data-actual]').hidden=!key;
    form.elements.actual.value=key?job.data[key]||'':'';
  };
  updateDate();
  form.elements.status.addEventListener('change',updateDate);
  form.addEventListener('submit',safe(async event=>{
    event.preventDefault();
    await api(jobUrl(job.data.id)+'/transport',{method:'PUT',body:{
      ...Object.fromEntries(new FormData(form)),revision:job.revision
    }});
    toast('บันทึกสถานะขนส่งแล้ว');
    await refresh();
  }));
}

export function transportBill(bill, invoice) {
  if(!bill)return '';
  const edit=bill.edit;
  const form=edit?'<form data-transport-bill class="subpanel"><h3>บันทึกการคืนบิล</h3>'+
    '<p>Invoice '+html(invoice)+' · '+fmt(edit.count)+' แถวเอกสารที่ใช้งานอยู่</p>'+
    '<div class="field-grid"><label>กำหนดคืนบิล<input type="date" name="due" value="'+html(edit.due)+
    '"></label><label>วันที่รับบิล<input type="date" name="returned" value="'+html(edit.returned)+
    '"></label></div><button class="btn primary space-top" type="submit">'+icon('check')+'บันทึกวันที่</button></form>':'';
  return '<section class="subpanel"><h3>การคืนบิล ณ '+html(bill.reference)+'</h3><p>'+
    html(ctx.config.billLabels[bill.bill_status])+'</p><p>วันคืนล่าช้า '+fmt(bill.delay)+
    ' · วันเกินกำหนด '+fmt(bill.overdue_days)+'</p></section>'+form;
}

export function bindTransportBill(drawer,job,refresh) {
  const form=drawer.querySelector('[data-transport-bill]');
  if(!form)return;
  const initial=new FormData(form);
  form.addEventListener('submit',safe(async event=>{
    event.preventDefault();
    const dates=Object.fromEntries([...new FormData(form)].filter(([name,value])=>value!==initial.get(name)));
    if(!Object.keys(dates).length){toast('กรุณาแก้ไขวันที่ก่อนบันทึก');return;}
    const submit=form.querySelector('button');
    submit.disabled=true;
    try {
      await api(jobUrl(job.data.id)+'/transport/bill',{method:'PUT',body:{...dates,version:job.bill.edit.version}});
      toast('บันทึกวันที่คืนบิลแล้ว');
      await refresh();
    } finally {
      submit.disabled=false;
    }
  }));
}

export function transportTabs(panels) {
  return '<div class="tabs" aria-label="รายละเอียดงานขนส่ง">'+panels.map(([label],i)=>
    button(label,null,'data-transport-tab="'+i+'" aria-pressed="'+(i===0)+'"','tab '+(i===0?'active':''))).join('')+
    '</div>'+panels.map(([,content],i)=>'<div data-transport-panel="'+i+'"'+(i?' hidden':'')+'>'+
      (content||'<p class="muted space-top">ยังไม่มีข้อมูล</p>')+'</div>').join('');
}

export function bindTransportTabs(drawer) {
  const tabs=[...drawer.querySelectorAll('[data-transport-tab]')];
  const panels=drawer.querySelectorAll('[data-transport-panel]');
  tabs.forEach((tab,index)=>tab.addEventListener('click',()=>{
    tabs.forEach((item,i)=>{
      item.classList.toggle('active',i===index);
      item.setAttribute('aria-pressed',String(i===index));
      panels[i].hidden=i!==index;
    });
  }));
}

