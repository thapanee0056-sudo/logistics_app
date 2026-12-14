import { $, api, ctx, empty, fmt, dateText, html, icon, qs, skeleton, safe, currencyTotal } from './ui.js';
import { filterForm, bindFilters } from './listing.js';

const palette=['#2563eb','#14b8a6','#8b5cf6','#f59e0b','#64748b'];
let charts = [];
export function destroyCharts() {
  charts.forEach(chart=>chart.destroy());
  charts=[];
}
export function card(label,value,symbol='file',tone='',note='',primary=false) {
  return '<article class="kpi '+(primary?'primary-kpi':'')+'"><span class="kpi-icon '+tone+'">'+icon(symbol)+'</span><span class="kpi-label">'+
    html(label)+'</span><b class="'+(value==='ยังไม่มีข้อมูล'?'na':'')+'">'+html(value)+'</b>'+(note?'<small>'+html(note)+'</small>':'')+'</article>';
}
export function cards(items,primary=false) {
  return '<div class="kpi-grid '+(primary?'primary-grid':'')+'">'+items.map(([label,value,symbol,tone,note])=>card(label,value,symbol,tone,note,primary)).join('')+'</div>';
}
function chartFrame(id,title,tall=false) {
  return '<section class="chart-panel '+(tall?'tall':'')+'"><h2>'+html(title)+'</h2><div class="chart-area" id="chart-'+id+'"></div></section>';
}
function plot(id,labels,datasets,{type='bar',horizontal=false,stacked=false,money=false,legend=false}={}) {
  const host=$('chart-'+id);
  const available=datasets.some(dataset=>dataset.data.some(value=>value!=null));
  if(!labels.length || !available) {
    host.innerHTML='<div class="chart-empty">ยังไม่มีข้อมูลในช่วงที่เลือก</div>';
    return;
  }
  if (!window.Chart) {
    host.innerHTML=empty('โหลดกราฟไม่ได้','ลองเปิดหน้านี้ใหม่');
    return;
  }
  const canvas=document.createElement('canvas');
  canvas.setAttribute('aria-label',host.previousElementSibling.textContent);
  canvas.setAttribute('role','img');
  host.append(canvas);
  const doughnut=type==='doughnut';
  const axis={stacked,beginAtZero:true,ticks:{precision:0,color:'#64748b',font:{size:10}},grid:{color:'#eef2f7'}};
  const categories={stacked,ticks:{color:'#475569',font:{size:10}},grid:{display:false}};
  charts.push(new Chart(canvas,{
    type,data:{labels,datasets},
    options:{
      animation:false,responsive:true,maintainAspectRatio:false,indexAxis:horizontal?'y':'x',cutout:'68%',
      scales:doughnut?undefined:{x:horizontal?axis:categories,y:horizontal?categories:axis},
      plugins:{legend:{display:doughnut||stacked||legend,position:doughnut?'right':'bottom',labels:{color:'#475569',boxWidth:9,boxHeight:9,font:{size:10}}},
        tooltip:{callbacks:{label(context){
          const val=typeof context.raw==='number'?fmt(context.raw):'ยังไม่มีข้อมูล';
          return (context.dataset.label?context.dataset.label+': ':'')+val+(money&&typeof context.raw==='number'?' THB':'');
        }}}}
    }
  }));
}
function series(rows,color=palette[0]) {
  return [{data:rows.map(row=>row.value),backgroundColor:color,borderColor:color,borderRadius:4,maxBarThickness:38,tension:.28,pointRadius:3}];
}
export function transportCharts(host,stats) {
  destroyCharts();
  const charts=stats.charts;
  const definitions=[
    ['transport_daily','งานขนส่งรายวัน',{type:'line'}],
    ['transport_monthly','งานขนส่งรายเดือน',{}],
    ['transport_states','สถานะงานขนส่ง',{horizontal:true}],
    ['bill_state','สถานะการคืนบิล',{horizontal:true}],
    ['customers','10 ลูกค้าตามจำนวนเอกสาร',{horizontal:true}],
    ['carriers','10 บริษัทขนส่งตามจำนวนเอกสาร',{horizontal:true}],
    ['routes','10 เส้นทางตามจำนวนเอกสาร',{horizontal:true}],
    ['carrier_kpi','อัตราคืนบิลตรงเวลาตามบริษัท (%)',{horizontal:true}],
    ['carrier_penalty','ค่าปรับตามบริษัทขนส่ง (THB)',{horizontal:true,money:true}],
    ['bill_rate','แนวโน้มอัตราคืนบิลตรงเวลา (%)',{type:'line'}],
  ];
  host.insertAdjacentHTML('beforeend','<div class="charts">'+
    definitions.map(([key,title])=>chartFrame('transport-'+key,title)).join('')+
    chartFrame('transport-money','รายได้ ต้นทุน และกำไรขั้นต้น (THB)')+'</div>');
  for(const [key,,options] of definitions){
    const rows=key==='bill_state'?Object.entries(ctx.config.billLabels).map(([state,label])=>({
      label,value:stats.bills?stats[state]:null
    })):charts[key];
    plot('transport-'+key,rows.map(row=>row.label),series(rows),options);
  }
  const money=charts.transport_money;
  const datasets=[['revenue','รายได้'],['cost','ต้นทุน'],['profit','กำไรขั้นต้น']].map(([key,label],i)=>({
    ...series(money.map(row=>({value:row[key]})),palette[i])[0],label
  }));
  plot('transport-money',money.map(row=>row.label),datasets,{money:true,legend:true});
}
function render(stats) {
  destroyCharts();
  const chart=stats.charts;
  const tax=currencyTotal(stats.customs,'tax');
  const primary=[
    ['รายการเอกสาร',fmt(stats.documents),'file','','นับตามรายการในฐานข้อมูล'],
    ['Shipment ไม่ซ้ำ',fmt(stats.shipments),'box','teal','นับเลข Shipment ที่ระบุ'],
    ['รายการขนส่ง',fmt(stats.transport),'truck','','Transport'],
    ['คืนบิลตรงเวลา',stats.rate==null?'ยังไม่มีข้อมูล':fmt(stats.rate)+'%','clock','teal','เฉพาะบิลคืนแล้วที่มีวันที่ครบ'],
  ];
  const secondary=[
    ['งานนำเข้า',fmt(stats.imports),'import','teal'],['งานส่งออก',fmt(stats.exports),'send','purple'],
    ['ยังไม่จำแนก',fmt(stats.unclassified),'filter','amber'],['งานที่ยังไม่เสร็จ',fmt(stats.open),'clipboard','amber',fmt(stats.completed_jobs)+' งานเสร็จแล้ว'],
    ['ยอดขายค่าบริการ',fmt(stats.revenue),'money','','THB'],['ต้นทุนค่าบริการ',fmt(stats.cost),'money','','THB'],
    ['กำไรขั้นต้น',fmt(stats.profit),'chart','teal',fmt(stats.complete)+' รายการมีราคาขายและต้นทุน'],
    ['คืนบิลล่าช้า',fmt(stats.late),'clock','amber','นับตามเลข Invoice ไม่ซ้ำ'],
    ['บิลขนส่งไม่ซ้ำ',fmt(stats.bills),'file'],['ค่าปรับรวม',fmt(stats.penalty),'money','amber','THB'],
    ['ภาษีอากรรวม',tax,'file','purple'],
    ['งานใน Operations',fmt(stats.operations.received),'send','',fmt(stats.operations.closed)+' งานปิดแล้ว'],
    ['Operations เกินกำหนด',fmt(stats.operations.overdue),'clock','amber'],
    ['ขั้นตอน SOP ที่เสร็จ',fmt(stats.sop.done)+' / '+fmt(stats.sop.applicable),'clipboard'],
  ];
  $('dashboard-content').innerHTML='<div class="section-head"><h2>ภาพรวมการดำเนินงาน</h2><small>วันที่อ้างอิง KPI '+html(dateText(stats.reference))+'</small></div>'+
    cards(primary,true)+cards(secondary)+
    (stats.demo_master?'<div class="section-head"><h2>ทะเบียนอ้างอิงทั้งหมด</h2></div>'+
      cards([['ลูกค้า',fmt(stats.demo_master.Customers),'list'],['บริษัทขนส่ง',fmt(stats.demo_master.Carriers),'truck'],
             ['รถ',fmt(stats.demo_master.Vehicles),'truck'],['พนักงาน',fmt(stats.demo_master.Employees),'clipboard']]):'')+
    '<div class="charts">'+[
      ['timeline',stats.daily?'จำนวนรายการตามวัน':'จำนวนรายการตามเดือน'],['types','สัดส่วนประเภทงาน'],
      ['customers','จำนวนรายการตามลูกค้า',true],['carriers','10 บริษัทขนส่งที่มีรายการสูงสุด',true],
      ['routes','10 เส้นทางขนส่งที่มีรายการสูงสุด'],['bills','สถานะการคืนบิลตามเดือน'],
      ['international','นำเข้าและส่งออก'],['financial','ยอดขาย ต้นทุน และกำไรค่าบริการ'],
    ].map(args=>chartFrame(...args)).join('')+'</div>';
  plot('timeline',chart.timeline.map(row=>stats.daily?dateText(row.label):row.label),series(chart.timeline),{type:'line'});
  plot('types',chart.types.map(row=>row.label),series(chart.types,palette),{type:'doughnut'});
  plot('customers',chart.customers.map(row=>row.label),series(chart.customers),{horizontal:true});
  plot('carriers',chart.carriers.map(row=>row.label),series(chart.carriers,palette[1]),{horizontal:true});
  plot('routes',chart.routes.map(row=>row.label),series(chart.routes,palette[2]));
  const months=[...new Set(chart.bills.map(row=>row.label))];
  plot('bills',months,Object.entries(ctx.config.billLabels).map(([status,label],i)=>({
    label,backgroundColor:palette[i],data:months.map(month=>chart.bills.find(row=>row.label===month&&row.status===status)?.value||0)
  })),{stacked:true});
  plot('international',stats.imports||stats.exports?['Import','Export']:[],[{data:[stats.imports,stats.exports],backgroundColor:[palette[1],palette[2]],borderRadius:4,maxBarThickness:70}]);
  plot('financial',chart.financial.map(row=>row.label),[['revenue','ยอดขาย'],['cost','ต้นทุน'],['profit','กำไร']].map(([key,label],i)=>({
    label,data:chart.financial.map(row=>row[key]),backgroundColor:palette[i],borderRadius:4
  })),{money:true,legend:true});
}
export async function dashboard(root) {
  const options=await (ctx.options||Promise.resolve({}));
  if(!root.isConnected || ctx.page!=='dashboard') return;
  root.innerHTML=filterForm('dashboard',ctx.filters.dashboard||{},options)+'<div id="dashboard-content">'+skeleton()+'</div>';
  let controller;
  const refresh=safe(async filters=>{
    controller?.abort();
    controller=new AbortController();
    ctx.filters.dashboard=filters;
    $('dashboard-content').setAttribute('aria-busy','true');
    try{
      const data=await api('/api/summary?'+qs({...filters,scope:'dashboard',charts:1}),{signal:controller.signal});
      if(!root.isConnected||ctx.page!=='dashboard') return;
      render(data);
    } catch(error) {
      if(error.name!=='AbortError'&&ctx.page==='dashboard') $('dashboard-content').innerHTML=empty('โหลด Dashboard ไม่สำเร็จ',error.message);
      throw error;
    } finally { $('dashboard-content')?.removeAttribute('aria-busy'); }
  });
  bindFilters(root,refresh,'dashboard');
  await refresh(ctx.filters.dashboard||{});
}

