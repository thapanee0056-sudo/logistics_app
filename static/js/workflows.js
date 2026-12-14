import {$,anchor,api,ask,badge,button,copy,ctx,debounce,empty,fmt,html,icon,jobDocumentActions,jobUrl,linkTo,qs,safe,showDrawer,skeleton,toast,typeBadge} from './ui.js';

async function lookup(root,page) {
  root.innerHTML='<section class="panel"><div class="field-grid"><label>ค้นหางาน<input type="search" data-job-search placeholder="Job ID, Shipment, Invoice หรือลูกค้า"></label>'+
    '<label>เลือกงาน<select data-job-pick><option value="">เลือกงาน</option></select></label></div><p class="muted space-top" data-search-msg></p></section>';
  const search=root.querySelector('[data-job-search]');
  const select=root.querySelector('[data-job-pick]');
  let controller;
  const run=safe(async()=>{
    controller?.abort();
    controller=new AbortController();
    const signal=controller.signal;
    const data=await api('/api/jobs?'+qs({q:search.value,size:25}),{signal});
    if(signal.aborted||!root.isConnected)return;
    select.innerHTML='<option value="">เลือกงาน</option>'+data.rows.map(row=>'<option value="'+html(row.id)+'">'+
      html([row.shipment,row.invoice,row.customer,row.jobCode].filter(Boolean).join(' · '))+'</option>').join('');
    root.querySelector('[data-search-msg]').textContent=data.total>25?'แสดง 25 งานแรกจาก '+fmt(data.total)+' งาน ค้นหาเพิ่มเพื่อจำกัดผลลัพธ์':fmt(data.total)+' งาน';
  });
  search.addEventListener('input',debounce(run));
  select.addEventListener('change',()=>{if(select.value)location.hash=linkTo(page,select.value);});
  await run();
}
function operationsUI(jobId,result,language='th') {
  const handover=result.handover||{};
  const readonly=result.archived||handover.closed_at;
  const options=(values,current)=>values.map(value=>'<option'+(value===current?' selected':'')+'>'+html(value)+'</option>').join('');
  const state=ctx.config.operationsStates.includes(handover.status)&&handover.status!=='Completed'?handover.status:
    handover.owner?'Assigned':'Received';
  const assignment=['Transport','Import','Export'].includes(result.service)&&!readonly?
    '<form class="subpanel" data-assignment><h3>รับงานและมอบหมาย</h3><div class="field-grid">'+
    '<label>ผู้รับผิดชอบ Operations<input name="owner" maxlength="250" value="'+html(handover.owner||'')+'"></label>'+
    '<label>กำหนดเสร็จ<input name="due" type="date" value="'+html(handover.due||'')+'"></label>'+
    '<label>ความสำคัญ<select name="priority"><option value="">ยังไม่ระบุ</option>'+
    options(ctx.config.operationsPriorities,handover.priority)+'</select></label>'+
    '<label>สถานะ<select name="status">'+options(ctx.config.operationsStates,state)+'</select></label></div>'+
    '<button type="submit" class="btn secondary space-top">'+icon('check')+'บันทึก Operations</button></form>':'';
  const checklist=result.checklist;
  const events={operations_received:'รับงานจากฝ่ายขาย',operations_updated:'อัปเดต Operations',
    operations_closed:'ปิดงาน',operations_confirmed:'ยืนยันส่งข้อความ',
    transport_assignment:'มอบหมาย Operations'};
  return '<div data-operations-body>'+assignment+
    '<div class="actions space-top">'+anchor('เปิด SOP Checklist','clipboard',linkTo('sop',jobId))+
    '<small>'+html(checklist.done)+' / '+html(checklist.related)+' ขั้นตอน · '+(checklist.ready?'พร้อมปิดงาน':'รอตรวจ SOP')+'</small></div>'+
    '<div class="field-grid space-top"><label>ภาษา<select data-language><option value="th"'+(language==='th'?' selected':'')+
    '>ไทย</option><option value="en"'+(language==='en'?' selected':'')+'>English</option></select></label></div>'+
    '<div class="actions space-top">'+button('สร้างข้อความ','spark','data-generate')+
    button('คัดลอกข้อความ','copy','data-copy','primary')+
    button('ยืนยันการส่งงานแล้ว','check','data-sent')+'</div>'+
    '<label class="control space-top">ข้อความสั่งงาน<textarea class="operation-message" data-message maxlength="24000">'+html(result.message)+'</textarea></label>'+
    (result.handover?'<p class="notice">'+html([handover.status,handover.owner,handover.date,
      handover.due&&'ครบกำหนด '+handover.due,handover.priority,handover.closed_at].filter(Boolean).join(' · '))+'</p>':'')+
    '<p class="notice" data-sent-status>'+(result.sent?'ยืนยันส่งงานล่าสุด '+html(result.sent.sent_at)+' UTC':'ยังไม่ได้ยืนยันการส่งงาน')+'</p>'+
    (result.sent?'<details class="subpanel"><summary>ข้อความที่ยืนยันส่งล่าสุด</summary><pre class="source">'+html(result.sent.message)+'</pre></details>':'')+
    jobDocumentActions(jobId,'operations')+
    (result.history.length?'<section class="subpanel"><h3>ประวัติ Operations</h3><div class="event-list">'+result.history.map(event=>
      '<small>'+html([event.at+' UTC',events[event.action],event.detail?.to,event.detail?.actor,
        event.detail?.due,event.detail?.priority].filter(Boolean).join(' · '))+'</small>').join('')+'</div></section>':'')+
    (ctx.page==='operations'?'':'<div class="actions space-top">'+anchor('เปิดหน้า Operations','send',linkTo('operations',jobId))+'</div>')+'</div>';
}
function bindOperations(container,id,result,language='th') {
  const host=container.querySelector('[data-operations-body]');
  const url=jobUrl(id)+'/operations';
  const dropdown=host.querySelector('[data-language]');
  const message=host.querySelector('[data-message]');
  let generated=result.message;
  host.querySelector('[data-sent]').disabled=result.archived||Boolean(result.handover?.closed_at);
  const reload=async()=>{
    const draft=message.value!==generated?message.value:null;
    const data=await api(url+'?'+qs({language}));
    if(!host.isConnected)return;
    host.outerHTML=operationsUI(id,data,language);
    if(draft!==null)container.querySelector('[data-message]').value=draft;
    bindOperations(container,id,data,language);
  };
  host.querySelector('[data-assignment]')?.addEventListener('submit',safe(async event=>{
    event.preventDefault();
    const form=event.currentTarget;
    const body={...Object.fromEntries(new FormData(form)),revision:result.revision};
    if(body.status==='Completed'&&!await ask('ปิดงานนี้หรือไม่?','ระบบจะตรวจ SOP ที่เกี่ยวข้องก่อนปิดงาน'))return;
    const submit=form.querySelector('button');
    submit.disabled=true;
    try {
      await api(url,{method:'PUT',body});
      await reload();
      toast(body.status==='Completed'?'ปิดงานแล้ว':'บันทึก Operations แล้ว');
    } finally {submit.disabled=false;}
  }));
  const generate=safe(async()=>{
    if(!host.isConnected)return;
    const selected=dropdown.value;
    const data=await api(url+'?'+qs({language:selected}));
    if(dropdown.value!==selected||!host.isConnected)return;
    message.value=generated=data.message;language=selected;
  });
  dropdown.addEventListener('change',generate);
  host.querySelector('[data-generate]').addEventListener('click',generate);
  host.querySelector('[data-copy]').addEventListener('click',safe(async()=>{
    if(!message.value.trim())throw Error('กรุณากรอกข้อความก่อนคัดลอก');
    await copy(message.value);
    toast('คัดลอกข้อความแล้ว');
  }));
  host.querySelector('[data-sent]').addEventListener('click',safe(async()=>{
    if(!message.value.trim()) throw Error('กรุณากรอกข้อความก่อนยืนยัน');
    if(!await ask('ยืนยันการส่งงานแล้ว?','บันทึกสถานะหลังจากส่งข้อความให้ฝ่าย Operations ผ่านช่องทางของบริษัท'))return;
    await api(url,{method:'POST',body:{message:message.value,language}});
    await reload();
    toast('บันทึกการยืนยันส่งงานแล้ว');
  }));
}
export async function openOperations(id,copyNow=false) {
  const data=await api(jobUrl(id)+'/operations');
  const drawer=showDrawer('ข้อความสั่งงาน Operations',operationsUI(id,data));
  bindOperations(drawer,id,data);
  if(copyNow){
    try {await copy(data.message);toast('คัดลอกข้อความแล้ว');}
    catch(error){drawer.querySelector('[data-message]').select();toast(error.message,true);}
  }
}
export async function operations(root,id) {
  const token=ctx.sequence;
  if(!id){
    root.innerHTML='<div data-lookup></div><div data-operation-queue></div>';
    const {listing}=await import('./listing.js');
    await Promise.all([lookup(root.querySelector('[data-lookup]'),'operations'),
      listing(root.querySelector('[data-operation-queue]'),{scope:'operations'})]);
    return;
  }
  const [job,data]=await Promise.all([api(jobUrl(id)),api(jobUrl(id)+'/operations')]);
  if(token!==ctx.sequence||!root.isConnected)return;
  root.innerHTML='<section class="panel"><div class="section-head"><div><h2>'+html(job.data.jobCode)+'</h2><small>'+html(job.data.customer||'ยังไม่ระบุลูกค้า')+
    '</small></div>'+typeBadge(job.data.service)+'</div>'+operationsUI(id,data)+'</section>'+
    anchor('เลือกงานอื่น','list',linkTo('operations'));
  const panel=root.querySelector('.panel');
  panel.querySelector('[data-sent]').disabled=job.archived;
  bindOperations(panel,id,data);
}
export async function templatesEditor() {
  const source=await api('/api/sop/templates');
  const form=showDrawer('แก้ไขแม่แบบ SOP','<form class="template-editor"><label class="control">ประเภทงาน<select name="service">'+
    Object.keys(source).map(type=>'<option>'+type+'</option>').join('')+'</select></label>'+
    '<label class="control space-top">หนึ่งขั้นตอนต่อบรรทัด<textarea name="steps" required></textarea></label>'+
    '<p class="notice">แม่แบบนี้ใช้เมื่อเริ่ม Checklist ของงาน งานที่เริ่ม Checklist แล้วจะใช้ชุดขั้นตอนที่บันทึกไว้</p>'+
    '<button class="btn primary" type="submit">'+icon('check')+'บันทึกแม่แบบ</button></form>').querySelector('form');
  const refresh=()=>{form.elements.steps.value=source[form.elements.service.value].join('\n');};
  refresh();
  form.elements.service.addEventListener('change',refresh);
  form.addEventListener('submit',safe(async event=>{
    event.preventDefault();
    const service=form.elements.service.value;
    const steps=form.elements.steps.value.split(/\r?\n/).map(value=>value.trim()).filter(Boolean);
    await api('/api/sop/templates/'+service,{method:'PUT',body:{steps}});
    source[service]=steps;
    $('drawer').close();
    toast('บันทึกแม่แบบ SOP แล้ว');
  }));
}
function tasksMarkup(data) {
  return data.tasks.map(task=>'<form class="task" data-task="'+task.step+'">'+
    '<label title="ทำขั้นตอนนี้เสร็จแล้ว"><input type="checkbox" aria-label="ทำขั้นตอน '+task.step+' เสร็จแล้ว" data-task-check '+
    (task.status==='Completed'?'checked':'')+(data.archived?' disabled':'')+'></label><div class="task-main"><div class="task-head"><strong>'+
    task.step+'. '+html(task.label)+'</strong><span data-task-status>'+badge(task.status,task.status==='Completed'?'green':task.status==='In Progress'?'blue':'')+'</span></div>'+
    '<div class="task-controls"><label class="control">สถานะ<select name="status" '+(data.archived?'disabled':'')+'>'+
    ctx.config.taskStates.map(state=>'<option '+(task.status===state?'selected':'')+'>'+state+'</option>').join('')+
    '</select></label><label class="control">ผู้รับผิดชอบ<input name="owner" maxlength="250" value="'+html(task.owner)+'" '+(data.archived?'disabled':'')+'></label>'+
    '<label class="control">วันที่ดำเนินการ<input name="task_date" type="date" value="'+html(task.task_date)+'" '+(data.archived?'disabled':'')+'></label>'+
    '<label class="control">เอกสารประกอบ<select name="document_id" '+(data.archived?'disabled':'')+'><option value="">—</option>'+
    data.documents.map(doc=>'<option value="'+doc.document_id+'" '+(doc.document_id===task.document_id?'selected':'')+'>'+html(doc.name)+'</option>').join('')+
    '</select></label><label class="control wide">หมายเหตุ<textarea name="note" maxlength="5000" rows="2" '+(data.archived?'disabled':'')+'>'+
    html(task.note)+'</textarea></label></div><div class="actions"><button type="submit" class="btn secondary small" '+(data.archived?'disabled':'')+'>'+icon('check')+'บันทึกขั้นตอน</button></div></div></form>'
  ).join('');
}
export async function sop(root,id) {
  const token=ctx.sequence;
  if(!id){await lookup(root,'sop');return;}
  const url=jobUrl(id)+'/sop';
  const [job,data]=await Promise.all([api(jobUrl(id)),api(url)]);
  if(token!==ctx.sequence||!root.isConnected)return;
  data.archived=data.archived||data.closed;
  root.innerHTML='<section class="panel"><div class="section-head"><div><h2>'+html(job.data.jobCode)+'</h2><small>'+
    html(job.data.customer||'ยังไม่ระบุลูกค้า')+'</small></div>'+typeBadge(data.service)+'</div>'+
    (data.tasks.length?'<strong data-progress-label></strong><progress class="progress" max="100" value="0" aria-label="ความคืบหน้า SOP"></progress>'+
    '<div data-tasks>'+tasksMarkup(data)+'</div>':empty('ยังไม่มี Checklist','ระบุประเภท Transport, Import หรือ Export เพื่อเลือกแม่แบบ'))+
    jobDocumentActions(id,'sop')+
    '<div class="actions space-top">'+anchor('เลือกงานอื่น','list',linkTo('sop'))+anchor('เปิด Operations','send',linkTo('operations',id))+
    (!job.archived?anchor('แก้ไขงานหรือแนบเอกสาร','edit',linkTo('entry',id)):'')+'</div></section>';
  if(!data.tasks.length)return;
  function progress() {
    const active=data.tasks.filter(task=>task.status!=='Not Applicable');
    const completed=active.filter(task=>task.status==='Completed').length;
    const percent=active.length?Math.round(completed*100/active.length):null;
    root.querySelector('progress').value=percent||0;
    root.querySelector('[data-progress-label]').textContent=percent==null?'ไม่มีขั้นตอนที่เกี่ยวข้อง':
      percent+'% · '+completed+' / '+active.length+' ขั้นตอน';
  }
  progress();
  const save=async(form)=>{
    const check=form.querySelector('[data-task-check]');
    const task=data.tasks.find(item=>String(item.step)===form.dataset.task);
    const submission=Object.fromEntries(new FormData(form));
    submission.service=data.service;
    const elements=[...form.querySelectorAll('input,select,textarea,button')];
    elements.forEach(element=>element.disabled=true);
    try {
      await api(url+'/'+form.dataset.task,{method:'PUT',body:submission});
      task.status=submission.status;
      check.checked=task.status==='Completed';
      form.querySelector('[data-task-status]').innerHTML=badge(task.status,task.status==='Completed'?'green':task.status==='In Progress'?'blue':'');
      progress();
      toast('บันทึกขั้นตอน SOP แล้ว');
    } catch(error) {
      form.elements.status.value=task.status;
      check.checked=task.status==='Completed';
      throw error;
    } finally {elements.forEach(element=>element.disabled=false);}
  };
  for(const form of root.querySelectorAll('[data-task]')){
    form.addEventListener('submit',safe(event=>{event.preventDefault();return save(form);}));
    form.querySelector('[data-task-check]').addEventListener('change',safe(event=>{
      form.elements.status.value=event.target.checked?'Completed':'Pending';
      return save(form);
    }));
  }
}

export async function history(root) {
  const token=ctx.sequence;
  root.innerHTML=skeleton();
  const load=safe(async(page=1)=>{
    const data=await api('/api/imports?'+qs({page}));
    if(token!==ctx.sequence||!root.isConnected)return;
    const maximum=Math.max(1,Math.ceil(data.total/data.size));
    const cols=['ไฟล์','Sheet','จำนวนแถว','นำเข้า','อัปเดต','ซ้ำ','ไม่สมบูรณ์','ข้าม','วันที่นำเข้า (UTC)','รายละเอียด'];
    const colsData=['file_name','sheet','total','inserted','updated','duplicates','invalid','skipped','created_at'];
    root.innerHTML='<p class="notice">ประวัติหน้านี้เริ่มบันทึกตั้งแต่ Version 2 ข้อมูลจาก Version 1 ยังดูได้ในรายการงานขาย</p>'+
      (data.rows.length?'<section class="panel table-card"><div class="table-scroll"><table><thead><tr>'+cols.map(name=>'<th scope="col">'+name+'</th>').join('')+
      '</tr></thead><tbody>'+data.rows.map(row=>'<tr>'+colsData.map(key=>'<td>'+html(row[key])+'</td>').join('')+
      '<td>'+button('ดูผล','eye','data-history="'+row.import_id+'"','secondary small')+'</td></tr>').join('')+'</tbody></table></div>'+
      '<div class="pager"><small>'+fmt(data.total)+' รายการ</small><div class="actions">'+
      button('ก่อนหน้า','left','data-history-page="'+(data.page-1)+'" '+(data.page<=1?'disabled':''))+
      '<span>'+data.page+' / '+maximum+'</span>'+button('ถัดไป','right','data-history-page="'+(data.page+1)+'" '+(data.page>=maximum?'disabled':''))+
      '</div></div></section>':empty('ยังไม่มีประวัติการนำเข้า Version 2','ผลจากไฟล์ที่ยืนยันจะปรากฏที่นี่'));
    root.querySelectorAll('[data-history-page]').forEach(control=>control.addEventListener('click',()=>load(Number(control.dataset.historyPage))));
    root.querySelectorAll('[data-history]').forEach(control=>control.addEventListener('click',()=>{
      const row=data.rows.find(item=>String(item.import_id)===control.dataset.history);
      showDrawer(row.file_name,'<div class="detail-grid subpanel">'+colsData.map((key,i)=>'<div><span>'+cols[i]+'</span><strong>'+html(row[key])+'</strong></div>').join('')+
        '</div>'+(row.errors.length?'<div class="event-list">'+row.errors.map(error=>'<small>แถว '+error.row+' · '+html(error.error)+'</small>').join('')+'</div>':'<p class="muted">ไม่มีข้อผิดพลาดที่บันทึกไว้</p>'));
    }));
  });
  await load();
}

