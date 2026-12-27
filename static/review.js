'use strict';
const $=id=>document.getElementById(id);
const escape=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const api='/api/review/cases';
let project,tab='05',lines=[],working=false;
function message(s,bad=false){$('message').textContent=s;$('message').classList.toggle('bad',bad);}
async function fetchResult(url,options){
 const r=await fetch(url,options); if(!r.ok){let msg;try{msg=(await r.json()).detail;}catch{}throw Error(typeof msg==='string'?msg:'请求失败 '+r.status);}
 return r.json();
}
function post(url,data){return fetchResult(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});}
const path=()=>api+'/'+project.id;
function task(fn){return async event=>{if(event)event.preventDefault();if(working)return;working=true;
 const areas=[$('body'),$('create'),$('case'),$('demo')];areas.forEach(el=>el.inert=true);
 try{await fn(event);}catch(e){message(e.message,true);if(e.message.includes('刷新')){try{project=await fetchResult(path());await render();}catch{}}}
 finally{working=false;areas.forEach(el=>el.inert=false);}};}
async function listCases(id){
 const all=await fetchResult(tenderEdition.url(api));
 $('case').innerHTML='<option value="">'+(tenderEdition.state().edition==='engineering'?'请选择标段':'请选择项目')+'</option>'+all.map(x=>'<option value="'+x.id+'">'+escape(x.name)+'</option>').join('');
 if(id)$('case').value=id;
}
function evidence(e){const loc=e.page?'第 '+e.page+' 页':e.sheet+'!'+e.cell;
 return '<div class="ev"><a target="_blank" rel="noopener" href="'+escape(tenderEdition.evidenceUrl(project.id,e))+'">'+escape(e.name)+' v'+escape(e.version||1)+' · '+escape(loc)+'</a><p>'+escape(e.quote)+'</p></div>';}
function tag(s){return '<span class="chip '+(['一致','已核对','数值一致','已确认'].includes(s)?'ok':'warn')+'">'+escape(s)+'</span>';}
function rowCard(r){
 const prev=r.review; const log=project.reviews.filter(x=>x.row===r.id);
 return '<article class="item"><div class="itemhead"><h3>'+escape(r.title)+'</h3><div class="chips">'+tag(r.state)+tag(r.review_state)+'</div></div><p>'+escape(r.info)+'</p><div class="evidence">'+r.evidence.map(evidence).join('')+'</div><details><summary>复核与历史（'+log.length+'）</summary><form data-row="'+r.id+'"><label>负责人<input name="owner" required maxlength="80" value="'+escape(prev?.owner||'')+'"></label><label>处理决定<select name="decision"><option>已核对</option><option>退回修改</option></select></label><label class="wide">复核备注<input name="note" maxlength="500" placeholder="问题、修改要求或确认依据"></label><button '+(r.review_state==='待新版清单'?'disabled':'')+'>保存复核</button></form>'+log.slice().reverse().map(x=>'<p class="muted">'+escape([x.time,x.owner,x.decision,x.note].filter(Boolean).join(' · '))+'</p>').join('')+'</details></article>';
}
function changeCard(c){
 return '<article class="item"><div class="itemhead"><h3>'+escape(c.action)+' · '+escape(c.owner)+'</h3>'+tag(c.status)+'</div><div class="evidence">'+evidence(c.evidence)+'</div>'+
 (c.reopened.length?'<p>重新核查：'+escape(c.reopened.join('、'))+'</p>':'')+
 c.affected.map(r=>'<details><summary>'+escape(r.title)+' · '+escape(r.info)+'</summary><div class="evidence">'+r.evidence.map(evidence).join('')+'</div></details>').join('')+
 (c.status==='待负责人确认'?'<form data-close="'+c.id+'"><label>确认人<input name="owner" required maxlength="80"></label><label class="wide">处理结果<input name="note" required maxlength="500"></label><button>登记已确认</button></form>':'')+
 (c.status==='已确认'?'<p>'+escape(c.closed_by)+' · '+escape(c.note)+'</p>':'')+'</article>';
}
async function loadLines(){
 const fid=$('notice').value,id=project.id;lines=[];$('line').innerHTML='';
 if(!fid)return;
 const data=await fetchResult(path()+'/files/'+fid+'/lines');
 if(!project||project.id!==id||$('notice').value!==fid)return;
 lines=data;$('line').innerHTML=data.map((e,i)=>'<option value="'+i+'">第 '+e.page+' 页 · '+escape(e.quote)+'</option>').join('');
}
async function render(){
 tenderEdition.updateCase(project);
 if(location.hash.startsWith('#work/')){const lane=tenderEdition.state().lane;history.replaceState(null,'','#work/'+lane+(project?'/'+project.id:''));}
 if(location.hash.startsWith('#review'))history.replaceState(null,'',project?'#review/'+project.id+(tab==='05'?'':'/'+tab):'#review');
 document.body.dataset.module=tab;
 document.querySelectorAll('[data-tab]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.tab===tab)));
 $('body').hidden=!project;$('reviewEmpty').hidden=Boolean(project);if(!project)return;
 $('radarRefs').innerHTML=(project.radar_refs||[]).map(n=>'<a target="_blank" rel="noopener" href="'+escape(n.url)+'">公告来源 · '+escape(n.title)+'</a>').join('');
 $('title').textContent=project.name;$('fileSummary').textContent='原件及版本（'+project.files.length+'）';
 $('files').innerHTML=project.files.slice().reverse().map(f=>'<div><a target="_blank" rel="noopener" href="'+path()+'/files/'+f.id+'">'+escape(f.slot)+' v'+f.version+' · '+escape(f.name)+'</a> '+escape(f.warnings.join(' / '))+'</div>').join('');

 $('heading').textContent={'05':'投标响应矩阵','15':'报价清单差异','06':'补遗影响与返工'}[tab];
 $('download').href=path()+'/export/'+tab;$('download').download=$('heading').textContent+'.xlsx';
 const rr=project.rows.filter(r=>r.module===tab);
 $('reviewState').disabled=tab==='06';
 $('stats').textContent=tab==='06'?project.changes.length+' 项已登记处置':rr.length+' 项核查'+(tab==='15'&&project.waiting?' · 旧清单待替换，暂停签核':'');
 $('rows').innerHTML=tab==='06'?project.changes.slice().reverse().map(changeCard).join(''):rr.map(rowCard).join('');
 if(!$('rows').children.length)$('rows').textContent={'05':'导入招标文件及响应 PDF 后，这里显示已识别的候选要求。请同时核对原件。','15':'导入招标清单与报价清单后生成行级差异。','06':'导入补遗 PDF 后，选择原文、处置和责任人。'}[tab];
 const notices=project.files.filter(f=>f.slot==='补遗').reverse();$('directiveBox').hidden=tab!=='06'||!notices.length;
 if(!$('directiveBox').hidden){const previous=$('notice').value;$('notice').innerHTML=notices.map(f=>'<option value="'+f.id+'">'+escape(f.name)+' · v'+f.version+'</option>').join('');if(notices.some(f=>f.id===previous))$('notice').value=previous;await loadLines();}
 $('deadline').hidden=tab!=='06'||!project.deadline;
 if(!$('deadline').hidden)$('deadline').innerHTML='<h3>当前递交日程依据</h3>'+evidence(project.deadline);
 filterReview();
 updatePairs();
 $('demoActions').innerHTML='';
 if(project.name.startsWith('模拟演练 · ') && project.edition==='engineering'){
  const opts=tab==='05'?[['投标函','响应函修订.pdf','导入修正后的投标函']]:tab==='06'?[['补遗','补充通知.pdf','导入模拟补遗'],['招标清单','新版清单.xlsx','导入模拟新版清单']]:[];
  opts.forEach(([slot,file,label])=>{const b=document.createElement('button');b.textContent=label;b.onclick=task(async()=>{project=await sample(project,slot,file);await render();message('已处理 '+file);});$('demoActions').append(b);});
 }
}
async function upload(target,slot,file,mapping){
 const data=new FormData();
 data.append('version',target.version);data.append('slot',slot);data.append('file',file);
 if(mapping&&Object.keys(mapping).length)data.append('mapping',JSON.stringify(mapping));
 return fetchResult(api+'/'+target.id+'/files',{method:'POST',body:data});
}
async function sample(target,slot,name){
 const res=await fetch('/review-samples/'+encodeURIComponent(name));
 if(!res.ok)throw Error('缺少演练文件 '+name);
 return upload(target,slot,new File([await res.blob()],name));
}
$('demo').onclick=task(async()=>{
 const {edition}=tenderEdition.state();
 const engineering=edition==='engineering';
 let demoCase=await post(api,{name:'模拟演练 · '+(engineering?'机电安装 ':'网络运维服务 ')+new Date().toLocaleTimeString(),edition});
 const files=engineering?[['招标文件','招标要求.pdf'],['投标函','响应函.pdf'],['技术标','技术响应.pdf'],['招标清单','原清单.xlsx'],['报价清单','报价清单.xlsx']]:
  [['招标文件','通用采购要求.pdf'],['投标函','通用商务响应.pdf'],['技术标','通用服务方案.pdf'],['招标清单','通用采购清单.xlsx'],['报价清单','通用分项报价.xlsx']];
 try{
  for(const [slot,name] of files){
   message('导入 '+name);
   demoCase=await sample(demoCase,slot,name);
  }
 }finally{
  project=demoCase;
  clearMapping();$('file').value='';
  await listCases(demoCase.id);await render();
 }
 message('模拟标段已就绪，可分别打开三个模块。');});
$('create').onsubmit=task(async()=>{project=await post(api,{name:$('caseName').value,edition:tenderEdition.state().edition});$('caseName').value='';await listCases(project.id);await render();message('标段已建立。');});
$('case').onchange=task(async()=>{clearMapping();$('file').value='';project=$('case').value?await fetchResult(api+'/'+$('case').value):null;await render();message('标段已切换。');});
$('slot').onchange=()=>{$('file').accept=['报价清单','招标清单'].includes($('slot').value)?'.xlsx':'.pdf';$('file').value='';};
$('upload').onsubmit=task(async()=>{message('正在解析并核查…');project=await upload(project,$('slot').value,$('file').files[0],sheetMappings);$('file').value='';clearMapping();await render();message('已保存，重复原件会沿用已有版本。');});
document.querySelectorAll('[data-tab]').forEach(b=>b.onclick=task(async()=>{tab=b.dataset.tab;await render();if(!project){history.replaceState(null,'','#review/'+tab);message('请选择或新建标段，开始'+b.querySelector('strong').textContent+'。');}}));
$('notice').onchange=task(loadLines);
$('directive').onsubmit=task(async()=>{const e=lines[Number($('line').value)];if(!e)throw Error('未选中可引用的原文');
 project=await post(path()+'/changes',{version:project.version,file:e.file,page:e.page,quote:e.quote,action:$('action').value,owner:$('changeOwner').value});await render();message('已登记补遗处置。');});
$('rows').onsubmit=task(async e=>{const f=e.target,fields=Object.fromEntries(new FormData(f));const route=f.dataset.row?'rows/'+f.dataset.row:'changes/'+f.dataset.close+'/close';project=await post(path()+'/'+route,{...fields,version:project.version});await render();message('复核记录已保存。');});
function filterReview(){
 const q=$('reviewQuery').value.trim().toLocaleLowerCase(), state=$('reviewState').value;
 const cards=Array.from($('rows').querySelectorAll('.item'));let visible=0;
 const rows=project?.rows.filter(r=>r.module===tab)||[];
 cards.forEach((card,i)=>{const matches=(!q||card.textContent.toLocaleLowerCase().includes(q))&&(!state||tab==='06'||rows[i]?.review_state===state);card.hidden=!matches;if(matches)visible++;});
 const old=$('filteredEmpty');if(old)old.remove();
 if(cards.length&&!visible){const p=document.createElement('p');p.id='filteredEmpty';p.className='emptyresult';p.textContent='没有符合当前筛选的核查项。';$('rows').append(p);}
 if(q||state&&tab!=='06')$('stats').textContent='显示 '+visible+' / '+cards.length+' 项';
 else if(project)$('stats').textContent=tab==='06'?project.changes.length+' 项已登记处置':rows.length+' 项核查'+(tab==='15'&&project.waiting?' · 旧清单待替换，暂停签核':'');
}
$('reviewQuery').addEventListener('input',filterReview);$('reviewState').addEventListener('change',filterReview);
$('guideDemo').onclick=event=>{
 event.preventDefault();
 location.hash='review';
 $('demo').click();
};
listCases().catch(e=>message(e.message,true));
