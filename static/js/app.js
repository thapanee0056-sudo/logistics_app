import {$,anchor,api,button,ctx,empty,html,icon,linkTo,safe,showDrawer,skeleton,toast} from './ui.js';
import {dashboard,destroyCharts} from './dashboard.js';
import {listing} from './listing.js';
import {salesEntry} from './sales.js';
import {history,operations,sop,templatesEditor} from './workflows.js';

const NAV=[
  ['Overview',[['dashboard','Dashboard','dashboard']]],
  ['Sales Management',[['entry','บันทึกงานขาย','plus'],['sales','รายการงานขาย','list']]],
  ['Logistics Management',[['transport','ระบบขนส่ง','truck'],['international','ระบบนำเข้า-ส่งออก','globe']]],
  ['Operations',[['operations','สั่งงาน Operations','send'],['sop','SOP Checklist','clipboard']]],
  ['Reports',[['transport-report','รายงานขนส่ง','chart'],['international-report','รายงานนำเข้า-ส่งออก','chart'],['sales-report','รายงานยอดขาย','money'],['operations-report','รายงาน Operations และ SOP','chart']]],
  ['System',[['history','ประวัติการนำเข้าไฟล์','import'],['data','จัดการข้อมูล','settings']]],
];
const DESCRIPTION={
  dashboard:'ภาพรวมงานขาย ขนส่ง และนำเข้า-ส่งออก',
  entry:'บันทึกรายละเอียดงานขาย หรืออ่านข้อมูลจากไฟล์ก่อนยืนยัน',
  sales:'ค้นหาและจัดการงานในฐานข้อมูล',
  transport:'ติดตามรายการขนส่งและการคืนเอกสาร',
  international:'ติดตาม Shipment ใบขนสินค้า และภาษีอากร',
  operations:'รับงาน มอบหมาย ติดตามสถานะ และตรวจ SOP ก่อนปิดงาน',
  sop:'ติดตามขั้นตอน เอกสาร และความคืบหน้าของแต่ละงาน',
  'transport-report':'วิเคราะห์รายการขนส่ง เส้นทาง และผลการคืนบิล',
  'international-report':'วิเคราะห์รายการนำเข้า-ส่งออกและข้อมูลศุลกากร',
  'sales-report':'สรุปค่าบริการ ต้นทุน และกำไรจากรายการที่มีข้อมูลครบ',
  'operations-report':'ติดตามผู้รับผิดชอบ วันครบกำหนด สถานะงาน และความคืบหน้า SOP',
  history:'ตรวจสอบผลและข้อผิดพลาดของแต่ละไฟล์',
  data:'ตรวจสอบงานที่ยังไม่จำแนกและกู้คืนงานที่เก็บเข้าคลัง',
};
const routes=Object.fromEntries(NAV.flatMap(([group,links])=>links.map(([id,label,iconName])=>[id,{group,label,iconName}])));
const shell=$('shell');
const mobile=window.matchMedia('(max-width:880px)');
$('data-mode').addEventListener('change',event=>{
  const url=new URL(location.href);
  url.searchParams.set('dataset',event.target.value);
  const [page,query='']=url.hash.split('?');
  const params=new URLSearchParams(query);
  params.delete('id');
  url.hash=page+(params.size?'?'+params.toString():'');
  location.assign(url);
});
$('brand-symbol').innerHTML=icon('logo');
$('toggle-sidebar').innerHTML=icon('panel');
document.querySelectorAll('[data-icon]').forEach(element=>{element.innerHTML=icon(element.dataset.icon);});
$('navigation').innerHTML=NAV.map(([group,links])=>'<section class="nav-group"><h2>'+html(group.toUpperCase())+'</h2>'+
  links.map(([id,label,iconName])=>'<a href="#'+id+'" class="nav-link" title="'+html(label)+'" data-route="'+id+'">'+
    icon(iconName)+'<span>'+html(label)+'</span></a>').join('')+'</section>').join('');

const closeSidebar=()=>{
  shell.classList.remove('mobile-open');
  $('scrim').hidden=true;
  $('toggle-sidebar').setAttribute('aria-expanded',String(!mobile.matches&&!shell.classList.contains('collapsed')));
};
$('toggle-sidebar').addEventListener('click',()=>{
  if(mobile.matches){
    const active=shell.classList.toggle('mobile-open');
    $('scrim').hidden=!active;
    $('toggle-sidebar').setAttribute('aria-expanded',String(active));
  } else {
    shell.classList.toggle('collapsed');
    closeSidebar();
  }
});
$('scrim').addEventListener('click',closeSidebar);
mobile.addEventListener('change',closeSidebar);
window.addEventListener('keydown',event=>{if(event.key==='Escape')closeSidebar();});
$('workspace-info').addEventListener('click',()=>{
  showDrawer('Logistics Workspace','<div class="subpanel"><div class="detail-grid"><div><span>Version</span><strong>2</strong></div><div><span>Environment</span><strong>Local Development</strong></div></div></div>');
});
function head(page,id,tab) {
  const route=routes[page];
  $('title').textContent=id&&page==='entry'?'แก้ไขงานขาย':route.label;
  $('subtitle').textContent=DESCRIPTION[page];
  $('breadcrumb').innerHTML='<span>'+html(route.group)+'</span>'+icon('right')+'<strong>'+html(route.label)+'</strong>';
  const actions=$('page-actions');
  actions.innerHTML='';
  if(page==='international'){
    actions.innerHTML=anchor('เพิ่มงานนำเข้า','plus','#entry?service=Import','primary')+
      anchor('เพิ่มงานส่งออก','plus','#entry?service=Export')+anchor('นำเข้า Excel / PDF','upload','#entry?tab=file');
  } else if(['dashboard','sales','transport'].includes(page)){
    actions.innerHTML=anchor('บันทึกงานขาย','plus',linkTo('entry'),'primary');
    if(page==='dashboard')actions.insertAdjacentHTML('afterbegin',anchor('ดูรายงาน','chart',linkTo('transport-report')));
  } else if(page==='sop'){
    actions.innerHTML=button('แก้ไขแม่แบบ SOP','edit','data-template');
    actions.querySelector('button').addEventListener('click',safe(templatesEditor));
  } else if(page==='history'){
    actions.innerHTML=anchor('นำเข้าไฟล์','upload','#entry?tab=file','primary');
  }
  $('navigation').querySelectorAll('[data-route]').forEach(link=>{
    if(link.dataset.route===page)link.setAttribute('aria-current','page');
    else link.removeAttribute('aria-current');
  });
  document.title=route.label+' · Logistics Workspace';
}
async function dataManagement(root,tab) {
  const archive=tab==='archived';
  root.innerHTML='<div class="tabs"><a class="tab '+(!archive?'active':'')+'" href="#data">ยังไม่จำแนก</a>'+
    '<a class="tab '+(archive?'active':'')+'" href="#data?tab=archived">คลังงาน</a></div><div data-management></div>';
  await listing(root.querySelector('[data-management]'),{unclassified:!archive,archived:archive,
    stateKey:archive?'data-archived':'data-unclassified'});
}
async function navigate() {
  const [route='',query='']=location.hash.slice(1).split('?');
  const params=new URLSearchParams(query);
  const page=routes[route]?route:'dashboard';
  const id=params.get('id')||'';
  const tab=params.get('tab')||'manual';
  ctx.page=page;ctx.id=id;
  const sequence=++ctx.sequence;
  destroyCharts();
  closeSidebar();
  if($('drawer').open)$('drawer').close();
  head(page,id,tab);
  const stage=document.createElement('div');
  stage.innerHTML=skeleton();
  $('view').replaceChildren(stage);
  $('main').focus({preventScroll:true});
  window.scrollTo(0,0);
  try{
    switch(page){
      case 'dashboard': await dashboard(stage);break;
      case 'entry': await salesEntry(stage,id,tab,params.get('service'));break;
      case 'sales': await listing(stage);break;
      case 'transport': await listing(stage,{scope:'transport',jobId:id});break;
      case 'international': await listing(stage,{scope:'international'});break;
      case 'transport-report': await listing(stage,{scope:'transport',report:true});break;
      case 'international-report': await listing(stage,{scope:'international',report:true});break;
      case 'sales-report': await listing(stage,{report:true,finance:true});break;
      case 'operations-report': await listing(stage,{scope:'operations',report:true});break;
      case 'operations': await operations(stage,id);break;
      case 'sop': await sop(stage,id);break;
      case 'history': await history(stage);break;
      case 'data': await dataManagement(stage,tab);break;
    }
  } catch(error){
    if(sequence===ctx.sequence){
      stage.innerHTML=empty('เปิดหน้านี้ไม่สำเร็จ',error.message);
      toast(error.message,true);
    }
  }
}
async function initialize(){
  $('view').innerHTML=skeleton();
  try{
    ctx.config=await api('/api/config');
    ctx.options=api('/api/options').catch(()=>({}));
    window.addEventListener('hashchange',navigate);
    closeSidebar();
    await navigate();
  } catch(error){
    $('view').innerHTML=empty('เชื่อมต่อระบบไม่ได้',error.message)+button('ลองอีกครั้ง','refresh','id="retry"','primary');
    $('retry').addEventListener('click',initialize,{once:true});
  }
}
initialize();

