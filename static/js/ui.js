export const $ = (id) => document.getElementById(id);
const shapes = {
  logo:'<path d="M3 7 12 3l9 4-9 4-9-4Zm0 5 9 4 9-4M3 17l9 4 9-4"/>',
  dashboard:'<rect x="3" y="3" width="7" height="9" rx="1"/><rect x="14" y="3" width="7" height="5" rx="1"/><rect x="14" y="12" width="7" height="9" rx="1"/><rect x="3" y="16" width="7" height="5" rx="1"/>',
  plus:'<path d="M12 5v14M5 12h14"/>',
  list:'<path d="M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01"/>',
  truck:'<path d="M3 5h12v12H3zM15 9h4l3 3v5h-7"/><circle cx="7" cy="18" r="2"/><circle cx="18" cy="18" r="2"/>',
  globe:'<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a15 15 0 0 1 0 18 15 15 0 0 1 0-18Z"/>',
  send:'<path d="m22 2-7 20-4-9-9-4 20-7ZM22 2 11 13"/>',
  check:'<path d="m5 12 4 4L19 6"/>',
  clipboard:'<rect x="5" y="5" width="14" height="16" rx="2"/><rect x="9" y="3" width="6" height="4" rx="1"/><path d="m8 14 2 2 5-5"/>',
  chart:'<path d="M4 4v16h16M9 16v-4m5 4V8m5 8V5"/>',
  file:'<path d="M7 3h7l5 5v13H5V3zM14 3v6h5M8 13h8m-8 4h6"/>',
  import:'<path d="M4 15v5h16v-5M12 4v12m-4-4 4 4 4-4"/>',
  upload:'<path d="M4 15v5h16v-5M12 16V4m-4 4 4-4 4 4"/>',
  settings:'<circle cx="12" cy="12" r="3"/><path d="m10 3-.7 2.5L7 7 4.5 6.5 3 9l1.8 2v2L3 15l1.5 2.5L7 17l2.3 1.5.7 2.5h4l.7-2.5L17 17l2.5.5L21 15l-1.8-2v-2L21 9l-1.5-2.5L17 7l-2.3-1.5L14 3z"/>',
  panel:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/>',
  right:'<path d="m9 6 6 6-6 6"/>', left:'<path d="m15 6-6 6 6 6"/>',
  x:'<path d="m6 6 12 12M18 6 6 18"/>',
  filter:'<path d="M4 7h16M7 12h10m-7 5h4"/>',
  calendar:'<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 3v4m10-4v4M3 10h18"/>',
  refresh:'<path d="M20 7v5h-5M4 17v-5h5m-5 0a8 8 0 0 1 14-5l2 5m0 0a8 8 0 0 1-14 5l-2-5"/>',
  box:'<path d="m12 3 9 5v8l-9 5-9-5V8l9-5Zm0 10 9-5M3 8l9 5v8m-5-15 9 5"/>',
  money:'<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="12" cy="12" r="3"/><path d="M6 12h.01M18 12h.01"/>',
  clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  warning:'<path d="M12 3 2.5 20h19L12 3Zm0 6v4m0 3h.01"/>',
  columns:'<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M9 5v14m6-14v14"/>',
  sort:'<path d="m8 9 4-4 4 4m-8 6 4 4 4-4"/>',
  down:'<path d="m6 9 6 6 6-6"/>', up:'<path d="m6 15 6-6 6 6"/>',
  eye:'<path d="M2 12s3-6 10-6 10 6 10 6-3 6-10 6-10-6-10-6Z"/><circle cx="12" cy="12" r="2"/>',
  edit:'<path d="m14 6 4 4M4 20l5-1L20 8l-4-4L5 15l-1 5Z"/>',
  archive:'<path d="M4 9v11h16V9M3 4h18v5H3zM10 13h4"/>',
  copy:'<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 4H6a2 2 0 0 0-2 2v10"/>',
  spark:'<path d="m12 3 2 6 6 3-6 2-2 7-2-7-6-2 6-3 2-6Z"/>',
};
export const icon = (name) => '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + (shapes[name] || shapes.file) + '</svg>';
export const html = (value) => String(value ?? '').replace(/[&<>"']/g, (char) => ({
  '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
}[char]));
export const fmt = (n) => n == null || n === '' ? 'ยังไม่มีข้อมูล' :
  new Intl.NumberFormat('th-TH',{maximumFractionDigits:2}).format(n);
export const dateText = (iso) => typeof iso === 'string' && /^\d{4}-\d\d-\d\d$/.test(iso) ?
  new Intl.DateTimeFormat('th-TH-u-ca-gregory',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'}).format(new Date(iso+'T00:00:00Z')) : (iso || '—');
export const today = () => {
  const now = new Date();
  return [now.getFullYear(),String(now.getMonth()+1).padStart(2,'0'),String(now.getDate()).padStart(2,'0')].join('-');
};
export const dataset = document.body.dataset.dataset || 'real';
export function datasetUrl(path) {
  const url = new URL(path, location.origin);
  url.searchParams.set('dataset', dataset);
  return url.pathname + url.search;
}
export const jobUrl = (id) => '/api/jobs/' + encodeURIComponent(id);
export const qs = (values) => new URLSearchParams(Object.entries(values).filter(([,v])=>v!=='' && v!=null)).toString();
export const linkTo = (page,id) => '#' + page + (id ? '?' + qs({id}) : '');
export const types = ['Transport','Import','Export','Unclassified'];

export const ctx = { config:null, page:'dashboard', id:'', sequence:0, filters:{}, options:null };
export async function api(url, {method='GET',body,signal}={}) {
  const headers = body && !(body instanceof FormData) ? {'Content-Type':'application/json'} : undefined;
  const res = await fetch(datasetUrl(url),{method,headers,body:headers ? JSON.stringify(body) : body,signal});
  const data = await res.json().catch(()=>({}));
  if (!res.ok) throw Error(data.error || 'ไม่สามารถดำเนินการได้ (' + res.status + ')');
  return data;
}
export function button(label, symbol, attrs='', variant='secondary') {
  return '<button type="button" class="btn '+variant+'" '+attrs+'>'+(symbol?icon(symbol):'')+html(label)+'</button>';
}
export function anchor(label, symbol, url, variant='secondary', attrs='') {
  return '<a class="btn '+variant+'" href="'+html(url)+'" '+attrs+'>'+(symbol?icon(symbol):'')+html(label)+'</a>';
}
export function jobDocumentActions(id,kind) {
  const url='/reports/jobs/'+encodeURIComponent(id)+'/'+kind;
  return '<div class="actions space-top" aria-label="เอกสารจากระบบ">'+
    anchor('ดูตัวอย่างเอกสาร','eye',datasetUrl(url+(kind.endsWith('-declaration')?'?view=paper':'?view=preview')),'secondary','target="_blank" rel="noopener"')+
    anchor('สร้าง PDF','file',datasetUrl(url+'?view=pdf'))+
    anchor('พิมพ์','file',datasetUrl(url+'?view=print'),'secondary','target="_blank" rel="noopener"')+'</div>';
}
export function attachmentLink(doc) {
  const isPdf=/\.pdf$/i.test(doc.name);
  const label=isPdf?'ดาวน์โหลด PDF ต้นฉบับ · '+doc.name:doc.category+' · '+doc.name;
  return '<a href="'+html(datasetUrl('/api/documents/'+doc.document_id))+'">'+html(label)+'</a>';
}
export function actionIcon(label, symbol, attrs='') {
  return '<button type="button" class="icon-button" aria-label="'+html(label)+'" title="'+html(label)+'" '+attrs+'>'+icon(symbol)+'</button>';
}
export function toast(message, error=false) {
  const node = document.createElement('div');
  node.className='toast'+(error?' error':'');
  node.innerHTML=icon(error?'warning':'check')+'<span>'+html(message)+'</span>';
  $('toasts').append(node);
  setTimeout(()=>node.remove(),error?7500:4000);
}
export function empty(title='ไม่พบข้อมูล', text='ลองปรับตัวกรองหรือค้นหาด้วยคำอื่น') {
  return '<div class="empty">'+icon('box')+'<h3>'+html(title)+'</h3><p>'+html(text)+'</p></div>';
}
export const skeleton = () => '<div class="skeleton" role="status" aria-label="กำลังโหลด"></div>';
export function safe(task) {
  return async (...args) => {
    try { await task(...args); }
    catch (error) { if(error.name!=='AbortError') toast(error.message,true); }
  };
}
export function typeBadge(value) {
  const tones={Transport:'blue',Import:'green',Export:'purple',Unclassified:'amber'};
  return '<span class="badge '+(tones[value] || '')+'">'+html(value || '—')+'</span>';
}
export function badge(value, tone='') {
  return '<span class="badge '+tone+'">'+html(value || '—')+'</span>';
}
export function showDrawer(title, content) {
  $('drawer-title').textContent=title;
  $('drawer-body').innerHTML=content;
  if (!$('drawer').open) $('drawer').showModal();
  return $('drawer-body');
}
export function ask(title, description) {
  const dialog=$('confirm');
  $('confirm-title').textContent=title;
  $('confirm-text').textContent=description;
  dialog.returnValue='cancel';
  dialog.showModal();
  return new Promise(resolve=>dialog.addEventListener('close',()=>resolve(dialog.returnValue==='accept'),{once:true}));
}
export function debounce(fn, delay=320) {
  let timer;
  return (...args)=>{
    clearTimeout(timer);
    timer=setTimeout(()=>fn(...args),delay);
  };
}
export async function copy(text) {
  if (navigator.clipboard && window.isSecureContext) {
    try { await navigator.clipboard.writeText(text); return; }
    catch { /* Try the local desktop clipboard fallback. */ }
  }
  const input = document.createElement('textarea');
  input.value=text;
  const target=document.querySelector('dialog[open]') || document.body;
  target.append(input);
  input.select();
  const ok=document.execCommand('copy');
  input.remove();
  if (!ok) throw Error('คัดลอกอัตโนมัติไม่ได้ เลือกข้อความแล้วกด Ctrl+C');
}
export function rowsLabel(rows) {
  return rows.length ? rows.map(row=>fmt(row.value ?? row.quantity)+' '+(row.currency || row.unit || 'ไม่ระบุหน่วย')).join(' · ') : 'ยังไม่มีข้อมูล';
}
export function currencyTotal(values,key) {
  return rowsLabel(values.filter(row=>row[key]!=null).map(row=>({currency:row.currency,value:row[key]})));
}

