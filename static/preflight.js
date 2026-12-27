'use strict';
(() => {
 const host=document.getElementById('preflightTools');
 if(!host)return;
 const panel=host.closest('[data-lane-panel]') || host;
 let current=null, serial=0, queued=false;
 const h=escape;
 function path(state){
  return '/api/preflight/'+encodeURIComponent(state.edition)+'/cases/'+encodeURIComponent(state.caseId);
 }
 function live(){
  return !panel.hidden && !document.getElementById('reviewPage')?.hidden;
 }
 function card(row,state){
  const previous=row.human;
  const evidence=row.evidence.map(e=>{
   const href=tenderEdition.evidenceUrl(state.caseId,e);
   const where=e.page?'第 '+e.page+' 页':e.sheet+'!'+e.cell;
   return '<div class="ev"><a target="_blank" rel="noopener" href="'+h(href)+'">'+h(e.name+' v'+e.version+' · '+where)+'</a><p>'+h(e.quote)+'</p></div>';
  }).join('');
  return '<article class="item"><div class="itemhead"><h3>'+h(row.title)+'</h3><span class="chip '+(row.status==='已比对'?'ok':'warn')+'">'+h(row.status)+'</span></div><p>'+h(row.note)+'</p><details><summary>'+h(row.group+' · '+row.human_status)+' · 查看依据与复核</summary><div class="evidence">'+evidence+'</div>'+
   (previous?'<p>'+h([previous.time,previous.owner,previous.result,previous.note].join(' · '))+'</p>':'')+
   '<form data-preflight-item="'+h(row.id)+'"><label>复核人<input name="owner" required maxlength="80" value="'+h(previous?.owner||'')+'"></label><label>处理决定<select name="result"><option>已复核</option><option>退回修改</option></select></label><label class="wide">处理意见<input name="note" required maxlength="1000" placeholder="记录核对的页码、结论或整改事项"></label><button type="submit">保存人工复核</button></form></details></article>';
 }
 function ruleList(info){
  return '<details class="panel"><summary>企业核验规则（'+info.rules.length+'）</summary><p>同一版本内的项目可共用规则。可以指定招标触发词，在投标函、技术标与资格附件中查找须出现或禁用的表达。</p>'+
   info.rules.map(r=>'<p>'+h(r.title+' · '+r.mode+'「'+r.keyword+'」 · '+(r.enabled?'启用':'停用'))+' <button type="button" data-preflight-rule="'+h(r.id)+'">'+(r.enabled?'停用':'启用')+'</button></p>').join('')+
   '<form data-preflight-new><label>规则名<input name="title" required maxlength="100"></label><label>招标触发词（选填）<input name="trigger" maxlength="100"></label><label>检查方式<select name="mode"><option>须出现</option><option>禁用词</option></select></label><label>响应用词<input name="keyword" required maxlength="100"></label><button>保存规则</button></form></details>';
 }
 function compareFiles(state){
  const details=document.createElement('details');
  details.className='panel';
  details.innerHTML='<summary>对比两份响应 PDF 的相似片段</summary><p>请选择要比对的两份原件。结果按页给出线索，供人工复核。</p><form data-compare hidden><label class="wide">当前项目响应件<select name="left" required></select></label><label class="wide">本版待对照响应件<select name="right" required></select></label><button type="submit">查找相似片段</button></form><p role="status" data-compare-status></p><div data-compare-results></div>';
  host.querySelector('[data-preflight-rows]').before(details);
  const form=details.querySelector('form');
  const note=details.querySelector('[data-compare-status]');
  const result=details.querySelector('[data-compare-results]');
  const base=path(state);
  let choices=null;
  details.addEventListener('toggle',async()=>{
   if(!details.open||choices)return;
   note.textContent='正在读取本版响应文件…';
   try{
    choices=await fetchResult(base+'/comparison-files');
    if(!details.isConnected)return;
    for(const target of [form.elements.left,form.elements.right]){
     const files=target.name==='left'?choices.filter(x=>x.case===state.caseId):choices;
     target.replaceChildren(new Option('请选择文件',''),...files.map(x=>new Option(x.project+' · '+x.name+' v'+x.version,x.id)));
    }
    form.hidden=form.elements.left.options.length<2||choices.length<2;
    note.textContent=form.hidden?'请先导入至少两份投标函、技术标或资格附件。':'';
   }catch(err){note.textContent=err.message;}
  });
  form.onsubmit=async event=>{
   event.preventDefault();
   const left=form.elements.left.value,right=form.elements.right.value;
   if(left===right){note.textContent='请选择两个不同的原件或版本。';return;}
   const other=choices.find(f=>f.id===right);
   if(!other)return;
   const button=form.querySelector('button');button.disabled=true;
   note.textContent='正在本机比对…';result.replaceChildren();
   const evidence=e=>'<div class="ev"><a target="_blank" rel="noopener" href="'+h(tenderEdition.evidenceUrl(e.case,e))+'">'+h(e.name+' v'+e.version+' · 第 '+e.page+' 页')+'</a><p>'+h(e.quote)+'</p></div>';
   try{
    const data=await post(base+'/compare',{left,right,other_case:other.case});
    if(!details.isConnected)return;
    note.textContent=data.rows.length+' 处相似片段 · '+data.pairs_checked+' 对片段已比较'+(data.limited?'。范围已达到本地比对上限。':'。');
    result.innerHTML=data.rows.map(row=>'<article class="item"><div class="itemhead"><strong>'+h(row.category)+'</strong><span class="chip">'+row.characters+' 个连续匹配字符</span></div><div class="evidence">'+evidence(row.left)+evidence(row.right)+'</div></article>').join('');
   }catch(err){if(details.isConnected)note.textContent=err.message;}finally{button.disabled=false;}
  };
 }
 function draw(info,state){
  const needs=info.rows.filter(r=>r.human_status!=='已复核').length;
  host.innerHTML='<div class="sectionhead"><div><h2>交标前体检</h2><p>'+h(info.name)+' · '+info.rows.length+' 项核验，'+needs+' 项待人工确认</p></div><div class="chips"><button type="button" data-preflight-refresh>重新读取</button><a class="button" download href="'+h(path(state)+'/export')+'">导出体检 Excel</a></div></div><label>显示范围 <select data-preflight-filter><option value="">全部核验项</option><option value="open">待人工确认</option><option value="diff">发现差异与待整改</option></select></label><p role="status" class="muted" data-preflight-status></p>'+ruleList(info)+'<div data-preflight-rows>'+info.rows.map(row=>card(row,state)).join('')+'</div>';
  compareFiles(state);
 }
 async function load(){
  const ticket=++serial, state=window.tenderEdition.state();
  current=null;
  if(!live())return;
  if(!state.caseId){host.innerHTML='<div class="panel"><h2>交标前体检</h2><p>请选择或新建项目，导入招标文件与投标响应后逐项核验。</p></div>';return;}
  try{
   const data=await fetchResult(path(state));
   if(ticket!==serial || !live())return;
   current=data;draw(data,state);
  }catch(error){
   if(ticket===serial)host.innerHTML='<div class="panel"><p role="status">'+h(error.message)+'</p><button data-preflight-refresh>重新读取</button></div>';
  }
 }
 function schedule(){if(queued)return;queued=true;queueMicrotask(()=>{queued=false;load();});}
 host.addEventListener('click',e=>{if(e.target.closest('[data-preflight-refresh]'))schedule();});
 host.addEventListener('click',async e=>{
  const button=e.target.closest('[data-preflight-rule]');
  if(!button||!current)return;
  const rule=current.rules.find(r=>r.id===button.dataset.preflightRule);
  if(!rule)return;
  const ticket=serial,edition=current.edition;button.disabled=true;
  try{await fetchResult('/api/preflight/'+edition+'/rules/'+rule.id,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({enabled:!rule.enabled})});if(ticket===serial)await load();}
  catch(err){if(ticket===serial)host.querySelector('[data-preflight-status]').textContent=err.message;}
  finally{button.disabled=false;}
 });
 host.addEventListener('submit',async e=>{
  const form=e.target.closest('[data-preflight-new]');
  if(!form||!current)return;
  e.preventDefault();const ticket=serial,button=form.querySelector('button');button.disabled=true;
  try{await post('/api/preflight/'+current.edition+'/rules',Object.fromEntries(new FormData(form)));if(ticket===serial)await load();}
  catch(err){if(ticket===serial)host.querySelector('[data-preflight-status]').textContent=err.message;}
  finally{button.disabled=false;}
 });
 host.addEventListener('change',e=>{
  if(!e.target.matches('[data-preflight-filter]')||!current)return;
  const value=e.target.value;
  [...host.querySelectorAll('[data-preflight-rows] article')].forEach((card,i)=>{
   const r=current.rows[i];
   card.hidden=(value==='open'&&r.human_status==='已复核')||(value==='diff'&&!['发现差异','超限价','金额不一致','材料过期，待重核','待补材料','退回修改'].includes(r.status)&&r.human_status!=='退回修改');
  });
 });
 host.addEventListener('submit',async e=>{
  const form=e.target.closest('[data-preflight-item]');if(!form||!current)return;
  e.preventDefault();
  const ticket=serial, state=window.tenderEdition.state(), status=host.querySelector('[data-preflight-status]');
  const item=current.rows.find(r=>r.id===form.dataset.preflightItem);
  if(!item||current.case_id!==state.caseId)return;
  const data={...Object.fromEntries(new FormData(form)),item:item.id,fingerprint:item.fingerprint,revision:item.human?.revision||0};
  const button=form.querySelector('button');button.disabled=true;
  try{await post(path(state)+'/review',data);if(ticket!==serial)return;await load();const next=host.querySelector('[data-preflight-status]');if(next)next.textContent='人工复核记录已保存。';}
  catch(err){if(ticket===serial)status.textContent=err.message;}
  finally{button.disabled=false;}
 });
 const observer=new MutationObserver(schedule);
 for(const target of [panel,document.getElementById('reviewPage')].filter(Boolean))observer.observe(target,{attributes:true,attributeFilter:['hidden']});
 window.addEventListener('editionchange',schedule);
 window.addEventListener('editioncasechange',schedule);
 schedule();
})();