'use strict';
(function generalWorkspace(){
 'use strict';
 const root=document.getElementById('generalTools');
 if (!root) return;
 for(const path of ['/edition-forms.css','/edition-general.css']){
  const link=document.createElement('link');link.rel='stylesheet';link.href=path;document.head.append(link);
 }
 const h=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const url=()=>'/api/general/cases/'+encodeURIComponent(cid);
 const option=(value,label,selected)=>`<option value="${h(value)}"${String(value)===String(selected)?' selected':''}>${h(label)}</option>`;
 const field=(label,name,value='',attrs='')=>`<label>${label}<input name="${name}" value="${h(value)}" ${attrs}></label>`;
 const area=(label,name,value='',max=16000)=>`<label class="wide">${label}<textarea name="${name}" rows="4" maxlength="${max}">${h(value)}</textarea></label>`;
 const button=(name,value='')=>`<button type="button" data-action="${h(name)}">${h(value||name)}</button>`;
 const kinds=['资质证书','人员','业绩','产品参数','方案素材','商务模板'];
 const tabs={'basis':'商务标编制','materials':'企业资料库','requirements':'资格与评分','quote':'报价核对'};
 let cid='',view=null,tab='basis',epoch=0,editing='',busy=false;
 const drafts=window.editionFormDrafts(root,form=>[cid,form.dataset.form,form.dataset.rid||'',form.dataset.form==='material'?editing:''].join('/'));
 function stateValue(e){return e?.detail||window.tenderEdition?.state()||{};}
 async function data(url,options={}){
  const r=await fetch(url,options);
  if (!r.ok){
   let detail;try{detail=(await r.json()).detail;}catch{}
   throw Error(typeof detail==='string'?detail:Array.isArray(detail)?detail.map(x=>x.msg).join('，'):'请求失败 '+r.status);
  }
  return r.json();
 }
 function notify(msg,bad=false){
  const el=root.querySelector('[data-message]');
  if(el){el.textContent=msg;el.classList.toggle('bad',bad);}
 }
 function labelSource(ev){
  const link=tenderEdition.evidenceUrl(cid,ev);
  return `<a target="_blank" rel="noopener" href="${link}">${h(ev.name)} v${h(ev.version)} · 第 ${h(ev.page)} 页</a>`;
 }
 function basis(){
  const b=view.basis;
  return `<form data-form="basis">
   ${field('投标主体','supplier',b.supplier,'required maxlength="180" list="generalSupplierNames" placeholder="企业工商登记名称"')}
   <datalist id="generalSupplierNames">${[...new Set(view.materials.map(m=>m.supplier))].map(s=>option(s,s)).join('')}</datalist>
   ${field('项目编号','project_no',b.project_no,'maxlength="100"')}${field('采购人','buyer',b.buyer,'maxlength="180"')}
   ${field('法定代表人','representative',b.representative,'maxlength="80"')}${field('被委托人','delegate',b.delegate,'maxlength="80"')}
   ${field('材料核验日期','benchmark',b.benchmark,'type="date"')}${area('服务与实施方案','plan',b.plan,50000)}${area('商务及技术偏离说明','deviations',b.deviations,20000)}
   <button>保存商务稿</button></form>
   <details><summary>用本机模型草拟服务方案</summary><p class="muted">使用本标段条款及本企业素材，生成后可修改并保存。</p><div class="chips">${button('models','读取本机模型')}<select aria-label="本机模型" data-model></select>${button('draft','生成待审草案')}</div></details>`;
 }
 function materialForm(){
  const m=view.materials.find(m=>m.id===editing)||{};
  return `<form data-form="material">
   ${field('投标主体','supplier',m.supplier||view.basis.supplier,'required maxlength="180" '+(m.id?'readonly':''))}
   <label>材料类别<select name="kind">${kinds.map(k=>option(k,k,m.kind)).join('')}</select></label>
   ${field('材料名称','title',m.title,'required maxlength="200"')}
   ${field('证书编号 / 人员职称 / 合同编号','reference',m.reference,'maxlength="180"')}
   ${field('有效期至','expiry',m.expiry,'type="date"')}${area('产品参数、业绩或证明内容','description',m.description,12000)}
   <label>原件附件 · 15 MB 以内<input type="file" name="file" accept=".pdf,.png,.jpg,.jpeg,.docx,.xlsx"></label>
   <button>${m.id?'保存材料修订':'加入企业资料库'}</button>${m.id?button('newmaterial','取消修订'):''}</form>`;
 }
 function materials(){
  const catalog=view.materials.map(m=>`<article class="item" data-library-label="${h([m.supplier,m.kind,m.title,m.reference,m.description].join(' ').toLowerCase())}">
   <div class="itemhead"><strong>${h(m.title)}</strong><span class="chip">${h(m.kind)} · v${m.revision}</span></div>
   <p>${h(m.supplier)}${m.reference?' · '+h(m.reference):''}${m.expiry?' · 有效期至 '+h(m.expiry):''}</p>
   ${m.description?`<p class="muted">${h(m.description)}</p>`:''}
   <div class="chips">${m.filename?`<a href="/api/general/materials/${encodeURIComponent(m.id)}/file">下载 ${h(m.filename)}</a>`:'<small>尚未附原件</small>'}
    <button type="button" data-edit-material="${h(m.id)}">修订 / 续期</button></div><details data-material-revisions="${h(m.id)}"><summary>历次原件</summary><div data-revision-list>正在读取…</div></details></article>`).join('');
  return `<details ${editing?'open':''} data-add-material><summary>${editing?'修订企业材料':'新增企业材料'}</summary>${materialForm()}</details>
   <label>查找资料<input type="search" data-library-search placeholder="企业、材料名称或编号"></label>
   ${catalog||'<p class="muted">还没有企业材料。上传原件后，可以在资格与评分中逐条引用。</p>'}`;
 }
 function requirements(){
  const b=view.basis;
  const own=view.materials.filter(m=>m.supplier===b.supplier);
  const body=view.requirements.map(row=>{
   const ev=row.evidence,review=row.review||{};
   const ranked=[...own].sort((a,b)=>Number(row.candidates.includes(b.id))-Number(row.candidates.includes(a.id)));
   const opts=ranked.map(m=>option(m.id, `${row.candidates.includes(m.id)?'候选 · ':''}${m.title}${m.expiry&&m.expiry<view.benchmark?'（已过期）':''}${m.filename?'':'（无附件）'}`,review.material)).join('');
   return `<article class="item"><div class="itemhead"><strong>${h(row.kind)}</strong><span class="chip">${h(row.status)}</span></div>
    <p>${h(ev.quote)}</p>${labelSource(ev)}
    <details><summary>核对证明并记录结论</summary><form data-form="review" data-rid="${h(row.id)}">
     <label>本企业证明材料<select name="material">${option('','选择材料')}${opts}</select></label>
     <label>处置<select name="decision">${['待补材料','已核对','退回修改','无需材料'].map(s=>option(s,s,review.decision)).join('')}</select></label>
     ${field('复核人','owner',review.owner,'required maxlength="240"')}${area('响应或整改说明','note',review.note,1000)}
     <button>保存条款复核</button></form></details></article>`;
  }).join('');
  return `<p class="muted">核验日期 ${h(view.benchmark)} · 投标主体 ${h(b.supplier||'待填写')}。候选资料根据名称、编号及类别匹配，核对原件后再确认。</p>
   <details><summary>从原文补录遗漏条款</summary><form data-form="requirement">
   <label>原件<select name="file" required>${view.files.map(f=>option(f.id,f.name+' v'+f.version)).join('')}</select></label>
   ${field('物理页码','page','1','type="number" min="1" required')}<label>类型<select name="kind">${['资格','评分','材料'].map(k=>option(k,k)).join('')}</select></label>
   ${area('该页的一行原文','quote','',3000)}<button>添加原文条款</button></form></details>
   ${body||'<p class="muted">未识别到条款。请先导入招标 PDF，或从原件逐行补录。</p>'}`;
 }
 function quoteLine(line={}){
  return `<div class="item" data-quote-line>${field('项目名称','name',line.name,'required maxlength="240"')}${field('单位','unit',line.unit,'maxlength="30"')}
   ${field('数量','quantity',line.quantity,'required type="number" min="0.0001" step="0.0001"')}${field('单价（元）','price',line.price,'required type="number" min="0" step="0.0001"')}
   ${button('remove','移除本行')}</div>`;
 }
 function quotePanel(){
  const q=view.quote, check=view.check;
  const candidates=view.ceiling_candidates.map((x,i)=>`<p>${h(x.evidence.quote)} ${labelSource(x.evidence)} <button type="button" data-ceiling="${i}">采用 ${h(x.value)} 元</button></p>`).join('');
  return `<form data-form="quote"><div class="wide"><div data-lines>${q.lines.map(quoteLine).join('')}</div>${button('line','添加报价明细')}</div>
   ${field('最高限价（元）','ceiling',q.ceiling,'type="number" min="0" step="0.01"')}${field('投标函小写金额（元）','letter',q.letter,'type="number" min="0" step="0.01"')}
   ${field('投标函大写金额','upper',q.upper,'maxlength="160" placeholder="按投标函登记"')}<button>保存并核对报价</button></form>
   ${candidates?`<details><summary>原文限价 / 预算候选</summary>${candidates}</details>`:''}
   <article class="item"><h3>明细合计 ${h(check.total)} 元</h3><p>${h(check.upper)}</p><ul>${(check.checks.length?check.checks:['已录入的投标函、限价与报价明细通过金额检查']).map(x=>'<li>'+h(x)+'</li>').join('')}</ul></article>`;
 }
 function draw(){
  if(!view)return;
  root.innerHTML=`<div class="sectionhead"><h2>商务编制与资料</h2><small>${h(view.title)}</small></div>
   <div class="chips">${Object.entries(tabs).map(([k,v])=>`<button type="button" data-tab-general="${k}" aria-pressed="${String(k===tab)}">${v}</button>`).join('')}</div>
   <section class="panel" data-general-panel>${({basis,materials,requirements,quote:quotePanel})[tab]()}</section>
   <p data-message role="status"></p><div class="chips">${[['docx','商务审核稿 Word'],['xlsx','准备清单 Excel'],['zip','已核材料交接包'],['archive','历史证据归档 ZIP']].map(([fmt,name])=>`<a class="button" download href="${url()}/export/${fmt}">${name}</a>`).join('')}</div>`;
  drafts.mount();
 }
 async function load(event){
  const {caseId}=stateValue(event),id=caseId||'';
  const stamp=++epoch;
  if(!id){cid='';view=null;busy=false;root.innerHTML='<p class="muted">选择标段后，可整理企业证明、核对报价并编制商务文件。</p>';return;}
  if(id!==cid){view=null;tab='basis';editing='';root.innerHTML='<p class="muted">正在读取标段商务资料…</p>';}
  cid=id;
  try{const result=await data(url());if(stamp===epoch&&id===cid){view=result;draw();}}
  catch(e){if(stamp===epoch){root.textContent=e.message;}}
 }
 function version(){return {revision:view.revision,case_version:view.case_version};}
 async function update(action,fn,form){
  if(busy||!cid)return;
  busy=true;
  const before=cid, stamp=epoch;
  try{const res=await fn();if(before===cid&&stamp===epoch){if(res){if(form)drafts.commit(form);view=res;draw();}notify(action);}}
  catch(e){if(before===cid&&stamp===epoch)notify(e.message,true);}
  finally{busy=false;}
 }
 const post=(target,body)=>data(url()+target,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
 root.addEventListener('submit',event=>{
  const form=event.target.closest('form[data-form]');if(!form)return;
  event.preventDefault();
  const fd=new FormData(form),v=Object.fromEntries(fd),kind=form.dataset.form;
  update('已保存。',()=>{
   if(kind==='material'){
    if(!fd.get('file')?.size)fd.delete('file');
    if(!fd.get('expiry'))fd.delete('expiry');
    if(editing){fd.set('mid',editing);fd.set('revision',view.materials.find(x=>x.id===editing).revision);}
    return data(url()+'/materials',{method:'POST',body:fd}).then(x=>{editing='';return x;});
   }
   if(kind==='quote'){
    const lines=[...form.querySelectorAll('[data-quote-line]')].map(row=>Object.fromEntries([...row.querySelectorAll('input')].map(n=>[n.name,n.value])));
    return post('/quote',{...version(),lines,ceiling:v.ceiling||null,letter:v.letter||null,upper:v.upper});
   }
   if(kind==='basis')return post('/basis',{...version(),...v,benchmark:v.benchmark||null});
   if(kind==='requirement')return post('/requirements',{...version(),...v,page:Number(v.page)});
   if(kind==='review')return post('/requirements/'+encodeURIComponent(form.dataset.rid)+'/review',{...version(),...v});
  },form);
 });
 root.addEventListener('input',event=>{
  if(event.target.matches('[data-library-search]')){
   const filter=event.target.value.trim().toLowerCase();
   root.querySelectorAll('[data-library-label]').forEach(card=>card.hidden=!card.dataset.libraryLabel.includes(filter));
  }
 });
 root.addEventListener('click',event=>{
  const b=event.target.closest('button');if(!b||!view||busy)return;
  if(b.dataset.tabGeneral){tab=b.dataset.tabGeneral;draw();return;}
  if(b.dataset.editMaterial){editing=b.dataset.editMaterial;draw();root.querySelector('[data-add-material]').scrollIntoView({block:'nearest'});return;}
  if(b.hasAttribute('data-ceiling')){const field=root.querySelector('[name=ceiling]');field.value=view.ceiling_candidates[Number(b.dataset.ceiling)].value;drafts.mark(field);return;}
  switch(b.dataset.action){
   case 'line': drafts.mark(b);root.querySelector('[data-lines]').insertAdjacentHTML('beforeend',quoteLine());break;
   case 'remove': drafts.mark(b);b.closest('[data-quote-line]').remove();break;
   case 'newmaterial':drafts.commit(b.closest('form'));editing='';draw();break;
   case 'models':update('已读取本机模型。',async()=>{
    const picker=root.querySelector('[data-model]');
    const result=await data('/api/assistant/models');picker.innerHTML=result.models.map(m=>option(m,m)).join('');
    if(!result.models.length)throw Error('尚无可用的本机模型，可直接编辑服务方案。');
   });break;
   case 'draft':update('草案已填入服务方案，核对后点击“保存商务稿”。',async()=>{
    const model=root.querySelector('[data-model]').value;
    if(!model)throw Error('请先读取并选择本机模型。');
    const editor=root.querySelector('[name=plan]');
    const result=await post('/draft',{...version(),model});
    editor.value=[editor.value,result.draft].filter(Boolean).join('\n\n');drafts.mark(editor);
   });break;
  }
 });
 root.addEventListener('toggle',async event=>{
  const details=event.target.closest('details[data-material-revisions]');
  if(!details||!details.open||details.dataset.loaded)return;
  const list=details.querySelector('[data-revision-list]');
  const mid=details.dataset.materialRevisions;
  try{
   const rows=await data('/api/general/materials/'+encodeURIComponent(mid)+'/revisions');
   list.innerHTML=rows.map(m=>`<p>v${m.revision} · ${h(m.title)}${m.expiry?' · 有效期至 '+h(m.expiry):''} · ${m.filename?`<a href="/api/general/materials/${encodeURIComponent(mid)}/file?revision=${m.revision}">下载 ${h(m.filename)}</a>`:'无附件'}</p>`).join('');
   details.dataset.loaded='true';
  }catch(e){list.textContent=e.message;}
 },true);
 window.addEventListener('editionchange',load);
 window.addEventListener('editioncasechange',load);
 load();
})();
