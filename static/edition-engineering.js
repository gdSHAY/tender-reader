'use strict';
(() => {
  const root = document.querySelector('#engineeringTools');
  if (!root) return;
  const css = document.createElement('link');
  css.rel = 'stylesheet';
  css.href = '/edition-engineering.css';
  document.head.append(css);
  const safe = escape;
  let target = '', data = null, tab = '编制目录', chapterId = '', sequence = 0, activeEdition = '';
  let statusText = '', statusError = false;
  const drafts=window.editionFormDrafts(root,form=>{
    const kind=form.dataset.form;
    if(['rewrite','schedule','batch-start'].includes(kind))return '';
    return [target,kind,kind==='chapter'?chapterId:''].join('/');
  });
  const base = () => '/api/engineering/cases/'+encodeURIComponent(target);
  const button = (text, action, attrs='') => '<button type="button" data-eng="'+action+'" '+attrs+'>'+safe(text)+'</button>';
  const label = (text, control) => '<label>'+safe(text)+control+'</label>';
  const input = (name, value='', max=150, required=true) => '<input name="'+name+'" maxlength="'+max+'" '+(required?'required ':'')+'value="'+safe(value)+'">';
  const area = (name,value='',rows=3,max=25000) => '<textarea name="'+name+'" rows="'+rows+'" maxlength="'+max+'">'+safe(value)+'</textarea>';
  const options = vals => vals.map(v=>'<option value="'+safe(v)+'">'+safe(v)+'</option>').join('');
  const link = (name,suffix) => '<a class="button" href="'+base()+suffix+'" download>'+safe(name)+'</a>';
  const idAttr = id => 'data-id="'+safe(id)+'"';
  const status = (message,bad=false) => {
    statusText = message; statusError = bad;
    const node = root.querySelector('[data-eng-status]');
    if (node) { node.textContent = message; node.classList.toggle('bad',bad); }
  };
  function cite(ev) {
    const url=tenderEdition.evidenceUrl(target,ev);
    const where=ev.page?'第 '+ev.page+' 页':ev.sheet+'!'+ev.cell;
    return '<a href="'+url+'" target="_blank" rel="noopener">'+safe(ev.name)+' v'+safe(ev.version)+' · '+safe(where)+'</a>';
  }
  function checks(name,rows,ids) {
    if (!rows.length) return '<small>暂无可引用条目</small>';
    return '<div class="eng-checks">'+rows.map(v=>'<label><input type="checkbox" name="'+name+'" value="'+safe(v.id)+'" '+(ids.includes(v.id)?'checked':'')+'>'+safe(v.title)+'</label>').join('')+'</div>';
  }
  function planning() {
    const outline='<details '+(data.chapters.length?'':'open')+'><summary>添加编制目录</summary><form data-form="outline">'+label('工程模板','<select name="template">'+options(data.templates)+'</select>')+label('或按招标文件逐行填写目录',area('titles','',3,6000))+'<button>加入目录</button></form></details>';
    const ch=data.chapters.find(v=>v.id===chapterId)||data.chapters[0];
    if (!ch) return outline;
    chapterId=ch.id;
    const nav='<nav class="eng-outline" aria-label="章节列表">'+data.chapters.map((v,i)=>button((i+1)+'. '+v.title,'select',idAttr(v.id)+' aria-pressed="'+(v.id===ch.id)+'"')).join('')+'</nav>';
    const operations=['保存','确认思路','组装草稿','复核通过'].map(x=>'<button name="action" value="'+x+'">'+x+'</button>').join('');
    let history='';
    if (ch.history.length) history='<details><summary>章节版本（'+ch.history.length+'）</summary>'+ch.history.map((v,i)=>'<details><summary>v'+(i+1)+' · '+safe(v.title)+' · '+safe(v.status)+' · '+safe(v.time)+'</summary><p class="eng-body">'+safe(v.body||v.plan)+'</p>'+button('恢复为新草稿','restore','data-version="'+(i+1)+'"')+'</details>').reverse().join('')+'</details>';
    const editor='<div class="eng-editor"><div class="eng-row"><h3>'+safe(ch.title)+'</h3><span class="chip">'+safe(ch.status)+'</span></div><form data-form="chapter">'+label('章节名称',input('title',ch.title))+label('编写思路',area('plan',ch.plan,2,7000))+
      '<fieldset><legend>引用的工程事实</legend>'+checks('fact_ids',data.facts,ch.fact_ids)+'</fieldset><fieldset><legend>工法与历史素材</legend>'+checks('material_ids',data.materials,ch.material_ids)+'</fieldset>'+
      label('章节正文',area('body',ch.body,8,60000))+label('复核人',input('owner',ch.owner,80,false))+
      '<div class="eng-row">'+operations+'</div></form>'+
      '<div class="eng-row">'+button('上移','move','data-dir="-1" '+(data.chapters[0].id===ch.id?'disabled':''))+button('下移','move','data-dir="1" '+(data.chapters.at(-1).id===ch.id?'disabled':''))+
      (ch.body?button('将已保存正文存为共享素材','share-chapter'):'')+'</div>'+
      '<details><summary>本机模型润写已保存的章节</summary><form data-form="rewrite"><p>仅使用本章已选事实和素材，生成后可先检查预览。请先保存正文。</p>'+
      '<div class="eng-row">'+button('读取本机模型','models')+label('模型','<select name="model" required><option value="">请先读取模型</option></select>')+'</div>'+label('润写要求',input('intent','',600,false))+
      '<button>生成预览</button></form><div data-preview hidden>'+label('润写预览',area('preview','',7,60000))+button('填入编辑框','apply-preview')+'</div></details>'+history+'</div>';
    return outline+'<div class="eng-planning">'+nav+editor+'</div><div class="eng-row">'+link('导出讨论稿 Word','/export/docx')+
      (data.chapters.every(v=>v.status==='已复核')?link('导出正式稿 Word','/export/docx?final=true'):'<small>所有章节完成当前版本复核后可导出正式稿。</small>')+'</div>';
  }
  function references() {
    const suggested=data.suggestions.map((f,i)=>'<div class="eng-line"><p>'+safe(f.evidence.quote)+'</p><span>'+cite(f.evidence)+'</span>'+button('采纳原文','adopt','data-index="'+i+'"')+'</div>').join('');
    const facts=data.facts.map(f=>'<li><b>'+safe(f.title)+'</b>　'+safe(f.text)+' <small>'+(f.evidence?cite(f.evidence):'人工录入')+'</small></li>').join('');
    const mats=data.materials.map(m=>'<details><summary>'+safe(m.title)+' · '+safe(m.kind)+(m.shared?' · 已共享':'')+'</summary><p class="eng-body">'+safe(m.text)+'</p><small>'+safe(m.origin)+'</small></details>').join('');
    const shared=data.library.map((m,i)=>'<div class="eng-row"><span>'+safe(m.case_name)+' / '+safe(m.title)+'</span>'+button('引用到本标段','reuse','data-index="'+i+'"')+'</div>').join('');
    return '<div class="eng-library"><article><h3>工程事实</h3><ol>'+facts+'</ol><details '+(!data.facts.length?'open':'')+'><summary>从原文采纳事实（'+data.suggestions.length+'）</summary>'+
      (suggested||'<p>先在标段资料里上传招标文件或补遗。</p>')+'</details><details><summary>人工录入工程事实</summary><form data-form="facts">'+label('事实名称',input('title'))+label('值及适用范围',area('text'))+'<button>保存事实</button></form></details></article>'+
      '<article><h3>工法与历史素材</h3>'+mats+'<details open><summary>录入素材</summary><form data-form="materials">'+label('素材名称',input('title'))+
      label('类别','<select name="kind">'+options(['施工工法','历史施工组织设计','质量安全措施','设备方案','编写经验'])+'</select>')+label('素材内容',area('text'))+
      '<label class="eng-inline"><input name="shared" type="checkbox">允许其他工程标段引用此条</label><button>保存素材</button></form></details>'+
      '<details><summary>从 Word 导入历史章节</summary><form data-form="import-doc"><label>历史施工组织设计<input name="file" type="file" accept=".docx" required></label><button>按标题导入本标段</button></form></details>'+
      '<details><summary>其他标段共享素材（'+data.library.length+'）</summary>'+(shared||'<p>各标段可在保存素材时选择共享。</p>')+'</details></article></div>';
  }
  function pricing() {
    const {checks,amounts}=data.pricing;
    return '<div class="eng-row"><h3>跨文件报价核验</h3>'+link('下载核验单 Excel','/export/prices')+'</div><p>比对投标函、报价清单显式合计与招标限价，差额按左侧金额减右侧金额计算，单位为元。</p>'+
      checks.map(c=>'<div class="eng-line"><strong>'+safe(c.left)+' / '+safe(c.right)+'</strong><span class="chip">'+safe(c.state)+'</span><span>'+(c.difference===''?'':safe(c.difference)+' 元')+'</span></div>').join('')+
      Object.entries(amounts).map(([key,rows])=>'<details '+(rows.length?'open':'')+'><summary>'+safe(key)+'金额依据（'+rows.length+'）</summary>'+
        (rows.map(r=>'<div class="eng-line"><div><b>'+safe(r.value)+' 元</b><p>'+safe(r.evidence.quote)+'</p>'+cite(r.evidence)+'</div>'+(r.uncertain?'<small>需人工确认范围</small>':'')+'</div>').join('')||'<p>当前文件未读到带明确口径的金额。</p>')+'</details>').join('');
  }
  let jobId='', pollTimer, loadNo=0;
  const localSchedules = new Map();
  const labels = {running:'生成中',stopped:'已停止',failed:'失败',finished:'已完成',pending:'等待',writing:'正在编写',preview:'待审阅',adopted:'已采用'};
  function scheduleFields(row, index){
    const name=k=>'name="schedule-'+index+'-'+k+'" data-cell="'+k+'"';
    return '<fieldset data-schedule-row><legend>施工活动</legend><div class="eng-schedule-row">'+
      label('活动名称','<input '+name('title')+' required maxlength="150" value="'+safe(row.title||'')+'">')+
      label('开始日期','<input type="date" '+name('start')+' value="'+safe(row.start||'')+'">')+
      label('完成日期','<input type="date" '+name('finish')+' value="'+safe(row.finish||'')+'">')+
      label('责任人','<input '+name('owner')+' maxlength="80" value="'+safe(row.owner||'')+'">')+
      label('工期依据','<select '+name('fact')+'><option value="">人工编排</option>'+data.facts.map(f=>'<option value="'+safe(f.id)+'" '+(row.fact===f.id?'selected':'')+'>'+safe(f.title+' · '+f.text.slice(0,65))+'</option>').join('')+'</select>')+
      button('移除活动','schedule-remove')+'</div></fieldset>';
  }
  function scheduleRows(form){
    return Array.from(form.querySelectorAll('[data-schedule-row]'),el=>Object.fromEntries(
      Array.from(el.querySelectorAll('[data-cell]'),c=>[c.dataset.cell,c.value||(c.type==='date'?null:'')])
    ));
  }
  function rememberSchedule(form){
    localSchedules.set(target,{rows:scheduleRows(form),reviewer:form.elements.reviewer.value});
  }
  function schedulePanel(){
    const view=localSchedules.get(target)||data.schedule;
    const sources=data.schedule_candidates||[];
    return '<h3>施工进度计划</h3><p>可从已采纳的工程事实添加活动，核对日期后随施工组织设计导出 Word。仅有工期天数时，日期留待经办人填写。</p>'+
      '<div class="eng-row"><small>当前已保存的进度表：'+(data.schedule.rows.length?(data.schedule.current?'已确认':'待确认'):'暂无活动')+'</small></div>'+
      '<form data-form="schedule"><div data-schedule-rows>'+view.rows.map(scheduleFields).join('')+'</div>'+
      '<div class="eng-row">'+button('添加空白活动','schedule-add')+
      (sources.length?'<label>可引用的工期事实<select data-schedule-fact>'+sources.map((f,i)=>'<option value="'+i+'">'+safe(f.title+' · '+f.text.slice(0,100))+'</option>').join('')+'</select></label>'+button('从事实添加活动','schedule-fact'):'')+'</div>'+
      label('进度表核定人',input('reviewer',view.reviewer||'',80,false))+
      '<div class="eng-row"><button name="schedule-action" value="draft">保存进度草案</button><button name="schedule-action" value="approve">确认进度计划</button></div></form>';
  }
  function batchPanel(){
    return '<details open><summary>本标段写作偏好</summary><form data-form="preferences">'+label('可填写用词、结构和详略要求，清空后保存即可撤销',area('text',data.preferences,3,3200))+
      '<button>保存写作偏好</button></form></details><h3>按目录生成逐章预览</h3><form data-form="batch-start"><div class="eng-row">'+button('读取本机模型','models')+
      label('模型','<select required name="model"><option value="">请选择已安装的模型</option></select>')+'</div>'+
      label('生成范围','<select name="scope"><option value="all">整本 · 全部章节</option><option value="empty">仅无正文的章节</option></select>')+
      '<button '+(!data.chapters.length?'disabled':'')+'>开始批量生成</button></form><div class="eng-row"><label>查看生成记录<select data-jobs></select></label>'+button('刷新任务','jobs-refresh')+'</div>'+
      '<div data-job-progress role="status"></div><section data-job-preview hidden></section>';
  }
  async function listJobs(){
    const ticket=sequence, local=++loadNo, endpoint=base();
    clearTimeout(pollTimer);
    try {
      const jobs=await fetchResult(endpoint+'/batches');
      if(ticket!==sequence||local!==loadNo||tab!=='批量编写')return;
      const list=root.querySelector('[data-jobs]');
      if(!list)return;
      if(!jobs.some(j=>j.id===jobId)) jobId=jobs[0]?.id||'';
      list.innerHTML=jobs.length?jobs.map(j=>'<option value="'+safe(j.id)+'">'+safe(j.created+' · '+j.model+' · '+(labels[j.status]||j.status))+'</option>').join(''):'<option>暂无生成记录</option>';
      list.value=jobId;
      await pollJob();
    } catch(error){if(ticket===sequence&&tab==='批量编写')status(error.message,true);}
  }
  async function pollJob(){
    clearTimeout(pollTimer);
    const token=++loadNo, ticket=sequence, id=jobId;
    const host=root.querySelector('[data-job-progress]');
    if(!host||!id||tab!=='批量编写')return;
    try {
      const job=await fetchResult(base()+'/batches/'+id);
      if(token!==loadNo||ticket!==sequence||id!==jobId||tab!=='批量编写')return;
      const n=job.items.filter(i=>['adopted','preview'].includes(i.status)).length;
      const summary=labels[job.status]+' · 已生成 '+n+' / '+job.items.length+' 章';
      host.innerHTML='<p><b>'+safe(summary)+'</b></p>'+(job.error?'<p>'+safe(job.error)+'</p>':'')+
        (job.status==='running'?button('停止生成','job-stop'):'')+'<ol>'+job.items.map(ch=>'<li>'+safe(ch.title)+' · '+safe(labels[ch.status]||ch.status)+
        (['preview','adopted'].includes(ch.status)?' '+button('查看本章预览','job-preview','data-chapter="'+safe(ch.chapter)+'"'):'')+'</li>').join('')+'</ol>';
      if(job.status==='running')pollTimer=setTimeout(pollJob,1000);
    } catch(error){if(token===loadNo&&ticket===sequence)status(error.message,true);}
  }
  async function workflowAction(action,b){
    const form=b.closest('form');
    if(action.startsWith('schedule-')){
      if(action==='schedule-remove')b.closest('[data-schedule-row]').remove();
      else {
        const rows=form.querySelector('[data-schedule-rows]');
        const candidate=action==='schedule-fact'?data.schedule_candidates[Number(form.querySelector('[data-schedule-fact]').value)]:{};
        rows.insertAdjacentHTML('beforeend',scheduleFields(candidate,Date.now()));
      }
      rememberSchedule(form);
      return;
    }
    if(action==='jobs-refresh')return listJobs();
    const ticket=sequence,id=jobId,endpoint=base()+'/batches/'+id;
    if(action==='job-stop'){
      await post(endpoint+'/stop',{});
      if(ticket===sequence&&jobId===id)await pollJob();
    } else if(action==='job-preview'){
      const result=await fetchResult(endpoint+'/preview/'+b.dataset.chapter);
      if(ticket!==sequence||jobId!==id||tab!=='批量编写')return;
      const box=root.querySelector('[data-job-preview]');
      box.hidden=false;
      box.innerHTML='<h3>本章预览</h3><p class="eng-body">'+safe(result.body)+'</p>'+
        (result.status==='preview'?button('采用为本章草稿','job-adopt','data-chapter="'+safe(b.dataset.chapter)+'"'):'<p>该预览已采用。</p>');
    } else if(action==='job-adopt'){
      await mutate('/batches/'+id+'/adopt/'+b.dataset.chapter,{});
    }
  }
  root.addEventListener('input',e=>{
    const form=e.target.closest('[data-form="schedule"]');
    if(form)rememberSchedule(form);
  });
  root.addEventListener('change',e=>{
    if(e.target.matches('[data-jobs]')){
      jobId=e.target.value;
      const box=root.querySelector('[data-job-preview]');
      if(box){box.hidden=true;box.replaceChildren();}
      pollJob();
    }
  });
  function draw() {
    clearTimeout(pollTimer);
    root.innerHTML='<div class="eng-title"><h2>施工组织设计与工程报价</h2><small>'+safe(data.caseName)+' · 编制版本 '+data.revision+'</small></div>'+
      '<nav class="eng-tabs" aria-label="工程工具">'+['编制目录','事实与素材','批量编写','施工进度','报价核验'].map(t=>button(t,'tab','data-engineering-tab="'+t+'" aria-pressed="'+(tab===t)+'"')).join('')+'</nav>'+
      '<div class="eng-inner">'+(tab==='编制目录'?planning():tab==='事实与素材'?references():tab==='批量编写'?batchPanel():tab==='施工进度'?schedulePanel():pricing())+'</div><p data-eng-status role="status"></p>';
    drafts.mount();
    if(tab==='批量编写')listJobs();
    status(statusText,statusError);
  }
  async function select(next) {
    const ticket=++sequence;
    clearTimeout(pollTimer);
    if(target!==(next.caseId||''))jobId='';
    activeEdition=next.edition;
    root.hidden=activeEdition!=='engineering';
    if (root.hidden) { target=''; data=null; return; }
    const id=next.caseId||'';
    const changed=target!==id;
    if (changed) { chapterId=''; tab='编制目录'; statusText=''; }
    target=id;
    if (!target) { data=null; root.innerHTML='<h2>施工组织设计与工程报价</h2><p>请先选择或新建工程标段，再编制技术标、复用工法和核验报价。</p>'; return; }
    if (changed) root.innerHTML='<p role="status">正在读取工程标段…</p>';
    try {
      const fresh=await fetchResult(base());
      if (sequence!==ticket) return;
      data=fresh; draw();
    } catch(e) { if(sequence===ticket){data=null;root.innerHTML='<p role="status">'+safe(e.message)+'</p>'+button('刷新','refresh');} }
  }
  for(const evt of ['editionchange','editioncasechange']) window.addEventListener(evt,e=>select(e.detail));
  const initial=window.tenderEdition?.state();
  if (initial) select(initial);
  const versions=()=>({revision:data.revision,caseVersion:data.caseVersion});
  async function mutate(suffix,body,form) {
    const ticket=sequence;
    const fresh=await post(base()+suffix,{...versions(),...body});
    if (sequence!==ticket) return;
    if(form)drafts.commit(form);
    data=fresh; statusText='已保存。'; statusError=false; draw();
  }
  async function handle(fn) {
    const ticket=sequence;
    if(root.getAttribute('aria-busy')==='true') return;
    root.setAttribute('aria-busy','true');
    try { await fn(); }
    catch(e) { if(ticket===sequence){status(e.message,true);if(e.message.includes('刷新'))root.querySelector('[data-eng-status]')?.insertAdjacentHTML('beforeend',button('重新读取','refresh'));} }
    finally { root.removeAttribute('aria-busy'); }
  }
  root.addEventListener('click',event=>{
    const b=event.target.closest('[data-eng]');
    if (!b) return;
    handle(async()=>{
      const action=b.dataset.eng;
      const ticket=sequence;
      if(action.startsWith('schedule-')||action.startsWith('job-')||action==='jobs-refresh')return workflowAction(action,b);
      if (action==='refresh') return select({edition:activeEdition,caseId:target});
      if (!data) return;
      const route='/chapters/'+chapterId;
      if (action==='tab'||action==='select') {
        if(action==='tab')tab=b.dataset.engineeringTab;else chapterId=b.dataset.id;
        statusText=''; draw();
      } else if(action==='adopt') {
        const s=data.suggestions[Number(b.dataset.index)];
        await mutate('/facts',{title:s.label,text:s.evidence.quote,file:s.evidence.file,page:s.evidence.page});
      } else if(action==='reuse') {
        const m=data.library[Number(b.dataset.index)];
        await mutate('/reuse',{sourceCase:m.case_id,material:m.id});
      } else if(action==='restore') await mutate(route+'/restore/'+b.dataset.version,{});
      else if(action==='move') await mutate(route+'/move',{direction:Number(b.dataset.dir)});
      else if(action==='share-chapter') {
        const ch=data.chapters.find(v=>v.id===chapterId);
        await mutate('/materials',{title:ch.title,text:ch.body,kind:'历史施工组织设计',shared:true});
      } else if(action==='models') {
        const response=await fetchResult('/api/assistant/models');
        if(ticket!==sequence) return;
        const list=b.closest('form').elements.model;
        list.innerHTML=response.models.length?options(response.models):'<option value="">本机暂无可用模型</option>';
        status(response.models.length?'请选择润写模型。':'本机暂无可用模型，仍可手动编制。');
      } else if(action==='apply-preview') {
        root.querySelector('[data-form="chapter"]').elements.body.value=root.querySelector('[name="preview"]').value;
        drafts.mark(root.querySelector('[data-form="chapter"] textarea[name=body]'));
        root.querySelector('[data-preview]').hidden=true;
        status('已填入编辑框，请校对后保存。');
      }
    });
  });
  root.addEventListener('submit',event=>{
    const form=event.target.closest('[data-form]');
    if(!form) return;
    event.preventDefault();
    handle(async()=>{
      const fields=new FormData(form);
      const body=Object.fromEntries(fields);
      const kind=form.dataset.form;
      if(kind==='batch-start'){
        const ticket=sequence;
        const empty=data.chapters.filter(c=>!c.body.trim()).map(c=>c.id);
        if(body.scope==='empty'&&!empty.length){status('当前所有章节都已有正文。');return;}
        const job=await post(base()+'/batches',{...versions(),model:body.model,chapters:body.scope==='empty'?empty:[]});
        if(ticket!==sequence||tab!=='批量编写')return;
        jobId=job.id;root.querySelector('[data-job-preview]').hidden=true;await listJobs();
      } else if(kind==='schedule'){
        const rows=scheduleRows(form), previous=localSchedules.get(target), key=target;
        const approve=event.submitter?.value==='approve';
        if(approve&&!body.reviewer.trim()){status('确认进度计划前请填写核定人。',true);return;}
        localSchedules.delete(key);
        try {await mutate('/schedule',{rows,reviewer:approve?body.reviewer:''},form);}
        catch(error){if(previous)localSchedules.set(key,previous);throw error;}
      } else if(kind==='chapter'){
        body.action=event.submitter?.value||'保存';
        body.fact_ids=fields.getAll('fact_ids');
        body.material_ids=fields.getAll('material_ids');
        await mutate('/chapters/'+chapterId,body,form);
      } else if(kind==='rewrite'){
        const ticket=sequence;
        const response=await post(base()+'/chapters/'+chapterId+'/rewrite',{...versions(),...body});
        if(ticket!==sequence) return;
        root.querySelector('[name="preview"]').value=response.text;
        root.querySelector('[data-preview]').hidden=false;
        status('已生成预览，请确认后填入正文。');
      } else if(kind==='import-doc'){
        const ticket=sequence;
        for(const [k,v] of Object.entries(versions()))fields.append(k,v);
        const response=await fetchResult(base()+'/import-doc',{method:'POST',body:fields});
        if(ticket!==sequence) return;
        drafts.commit(form);data=response;statusText='已按 Word 标题导入素材。';statusError=false;draw();
      } else {
        if(kind==='materials') body.shared=fields.has('shared');
        await mutate('/'+kind,body,form);
      }
    });
  });
})();
