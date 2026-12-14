import {anchor,api,button,fmt,html,icon,jobUrl,linkTo,qs,safe,toast} from './ui.js';

export const tradeStatusLabels={shipmentStatus:'สถานะการขนส่งระหว่างประเทศ',customsStatus:'สถานะพิธีการศุลกากร'};

export function internationalWorkflow(job,states) {
  const linked=job.linkedTransport;
  const option=(id,label,selected=false)=>'<option value="'+html(id)+'"'+(selected?' selected':'')+'>'+html(label)+'</option>';
  const shortcut=linked?anchor('เปิดงานขนส่ง '+linked.code,'truck',linkTo('transport',linked.id))+
    (linked.archived?'<small>อยู่ในคลัง</small>':''):'';
  if(job.archived)return '<section class="subpanel"><h3>สถานะงานนำเข้า–ส่งออก</h3><div class="detail-grid">'+
    Object.entries(states).map(([field,choices])=>'<div><span>'+tradeStatusLabels[field]+'</span><strong>'+
      html(choices[job.data[field]]||'ยังไม่ระบุ')+'</strong></div>').join('')+'</div>'+
    '<div class="actions space-top">'+shortcut+'</div></section>';
  const statuses=Object.entries(states).map(([field,choices])=>'<label>'+tradeStatusLabels[field]+
    '<select name="'+field+'">'+option('','ยังไม่ระบุ')+Object.entries(choices).map(([value,label])=>
      option(value,label,job.data[field]===value)).join('')+'</select></label>').join('');
  return '<form class="subpanel" data-international-workflow><h3>ติดตามงานนำเข้า–ส่งออก</h3><div class="field-grid">'+statuses+
    '<label>ค้นหางานขนส่ง<input type="search" data-transport-search maxlength="200" placeholder="Job ID, Shipment, Invoice หรือลูกค้า"></label>'+
    '<label>งานขนส่งที่เกี่ยวข้อง<select name="linkedTransportId">'+option('','ยังไม่เชื่อมงาน')+
    (linked?option(linked.id,linked.code,true):'')+'</select></label></div>'+
    '<div class="actions space-top">'+button('ค้นหางานขนส่ง','search','data-find-transport')+
    '<button type="submit" class="btn primary">'+icon('check')+'บันทึกสถานะและงานที่เชื่อม</button>'+shortcut+'</div>'+
    '<small data-transport-results role="status"></small></form>';
}

export function bindInternationalWorkflow(drawer,job,refresh) {
  const form=drawer.querySelector('[data-international-workflow]');
  if(!form)return;
  const picker=form.elements.linkedTransportId;
  const search=form.querySelector('[data-find-transport]');
  search.addEventListener('click',safe(async()=>{
    search.disabled=true;
    try {
      const {rows,total}=await api('/api/jobs?'+qs({scope:'transport',q:form.querySelector('[data-transport-search]').value}));
      const current=picker.selectedOptions[0];
      picker.replaceChildren(new Option('ยังไม่เชื่อมงาน',''));
      if(current.value)picker.add(current);
      for(const row of rows){
        if(row.id!==current.value)picker.add(new Option([row.jobCode,row.shipment,row.customer].filter(Boolean).join(' · '),row.id));
      }
      picker.value=current.value;
      form.querySelector('[data-transport-results]').textContent='พบ '+fmt(total)+' งาน · แสดง '+fmt(rows.length)+' งาน';
    } finally {search.disabled=false;}
  }));
  form.addEventListener('submit',safe(async event=>{
    event.preventDefault();
    const submit=form.querySelector('[type=submit]');
    submit.disabled=true;
    try {
      await api(jobUrl(job.data.id)+'/international',{method:'PUT',body:{
        ...Object.fromEntries(new FormData(form)),revision:job.revision
      }});
      toast('บันทึกสถานะนำเข้า–ส่งออกแล้ว');
      await refresh();
    } finally {submit.disabled=false;}
  }));
}
