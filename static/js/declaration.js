const paper=document.getElementById('paper');
const percent=document.getElementById('zoom');
let zoom=1;
let fitting=true;
function apply(value){
  zoom=Math.max(.15,Math.min(3,value));
  paper.style.setProperty('--sheet-width',String(210*zoom)+'mm');
  percent.textContent=Math.round(zoom*100)+'%';
}
function fit(){
  fitting=true;
  const remaining=innerHeight-document.querySelector('nav').offsetHeight-24;
  apply(Math.min((paper.clientWidth-24)/(210*96/25.4),remaining/(297*96/25.4)));
}
document.getElementById('fit').onclick=fit;
document.getElementById('zoom-in').onclick=()=>{fitting=false;apply(zoom*1.2);};
document.getElementById('zoom-out').onclick=()=>{fitting=false;apply(zoom/1.2);};
document.getElementById('print-report').onclick=()=>window.print();
document.getElementById('back').onclick=()=>{if(history.length>1)history.back();else window.close();};
window.addEventListener('resize',()=>{if(fitting)fit();});
fit();

