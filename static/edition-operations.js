(() => {
  'use strict';
  const host = document.getElementById('operationsTools');
  if (!host) return;
  const sheet = document.createElement('link');
  sheet.rel='stylesheet';
  sheet.href='/edition-operations.css';
  document.head.append(sheet);
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const safeUrl = value => /^https?:\/\//i.test(value || '') ? esc(value) : '#';
  const options = (items, selected) => items.map(x=>'<option'+(x===selected?' selected':'')+'>'+esc(x)+'</option>').join('');
  const stages=['待评估','准备中','审核中','待投递','已投递','已开标','已归档'];
  const blankRule = {name:'',keywords:'',region:'',kind:'',mode:'全部词',enabled:true};
  let edition='', caseId='', serial=0, panel='board', offset=0, ruleId='', message='';
  let overview, inbox, project;
  const drafts=window.editionFormDrafts(host,form=>{
    const kind=form.dataset.opsForm;
    return [edition,kind==='subscription'?'':caseId,kind,form.dataset.target||(kind==='subscription'?ruleId:'')].join('/');
  });
  const root = () => '/api/operations/'+edition;
  const projectUrl = () => root()+'/cases/'+encodeURIComponent(caseId);
  const status = () => host.querySelector('.ops-feedback');
  function feedback(text, problem=false) {
    const target=status();
    if(target){target.textContent=text;target.classList.toggle('error',problem);}
  }
  async function request(path, method='GET', body) {
    const init={method};
    if(body instanceof FormData) init.body=body;
    else if(body!==undefined){init.headers={'Content-Type':'application/json'};init.body=JSON.stringify(body);}
    const response=await fetch(path,init);
    const payload=await response.json();
    if(!response.ok) {
      const detail=Array.isArray(payload.detail) ? payload.detail.map(x=>x.msg.replace(/^Value error, /,'')).join('。') : payload.detail;
      throw new Error(detail||'读取失败，请重试');
    }
    return payload;
  }
  function field(label,name,value='',type='text',attrs='') {
    return '<label>'+esc(label)+'<input name="'+name+'" type="'+type+'" value="'+esc(value)+'" '+attrs+'></label>';
  }
  function select(label,name,items,value){
    return '<label>'+esc(label)+'<select name="'+name+'">'+options(items,value)+'</select></label>';
  }
  function paragraph(label,name,value=''){
    return '<label class="ops-wide">'+esc(label)+'<textarea name="'+name+'" rows="2" maxlength="2000">'+esc(value)+'</textarea></label>';
  }
  function metric(label,value){return '<div><small>'+esc(label)+'</small><strong>'+esc(value)+'</strong></div>';}
  function empty(text){return '<p class="ops-empty">'+esc(text)+'</p>';}
  function tag(label){return '<span class="ops-tag">'+esc(label)+'</span>';}
  function row(title,info,action=''){
    return '<div class="ops-row"><div><strong>'+esc(title)+'</strong><small>'+esc(info)+'</small></div>'+action+'</div>';
  }
  function hrefCase(id,title){
    return '<a class="ops-action" href="#review/'+encodeURIComponent(id)+'">'+esc(title)+'</a>';
  }
  function button(label,attrs=''){return '<button type="button" '+attrs+'>'+esc(label)+'</button>';}
  function renderBoard() {
    const next=overview.reminders;
    const headers='<div class="ops-metrics">'+metric('本版项目',overview.projects.length)+metric('中标 / 有胜负结果',overview.win_rate===null?'—':overview.win_rate+'%')+metric('待退保证金（元）',overview.deposit_outstanding)+metric('7 天内与逾期待办',next.length)+'</div>';
    const rows=overview.projects.map(p=>row(p.project,[p.owner||'待指定负责人',p.open_tasks+' 项待办',p.outcome].join(' · '),tag(p.stage)+hrefCase(p.case_id,'打开标段'))).join('');
    const reminders=next.map(n=>row(n.title,[n.due+(n.due<overview.today?' · 已逾期':''),n.project,n.owner].filter(Boolean).join(' · '),hrefCase(n.case_id,'跟进'))).join('');
    return headers+'<h3>项目阶段</h3><div class="ops-stage-strip">'+stages.map(s=>tag(s+' '+overview.stages[s])).join('')+'</div>'+(rows||empty('在当前版本建立标段后，会在这里按项目跟进。'))+
      '<h3>节点与退还提醒</h3>'+(reminders||empty('近期没有到期事项。可在项目登记中设置节点或保证金应退日期。'));
  }
  function profileForm() {
    if(!project) return empty('先选择一个本版标段，即可登记负责人、保证金、回执和开标结果。');
    const p=project.profile;
    return '<h3>'+esc(project.name)+'</h3><form data-ops-form="profile" class="ops-form">'+
      select('项目阶段','stage',stages,p.stage)+field('负责人','owner',p.owner,'text','maxlength="80"')+
      select('保证金状态','deposit',['无保证金','待缴','已缴','已退'],p.deposit)+field('保证金（元）','deposit_amount',p.deposit_amount,'number','min="0" step="0.01"')+
      field('应退日期','refund_by',p.refund_by,'date')+field('投递渠道','delivery',p.delivery)+field('实际投递日期','delivered',p.delivered,'date')+field('回执编号','receipt_number',p.receipt_number)+
      select('开标结果','outcome',['待公布','中标','未中标','流标','放弃'],p.outcome)+field('中标人','winner',p.winner)+field('中标金额（元）','result_amount',p.result_amount,'number','min="0" step="0.01"')+
      paragraph('复盘与备注','note',p.note)+'<div class="ops-wide"><button type="submit">保存项目登记</button></div></form>'+
      '<h3>投递回执</h3><form data-ops-form="receipt" class="ops-inline"><label>选择回执原件（最大 12 MB）<input type="file" name="file" required></label><button type="submit">存入回执</button></form>'+
      project.receipts.map(f=>row(f.name,Math.ceil(f.size/1024)+' KB · '+f.time.slice(0,10),'<a class="ops-action" href="'+projectUrl()+'/receipts/'+esc(f.id)+'" download>下载原件</a>')).join('');
  }
  function tasksPanel() {
    if(!project) return empty('先选择一个本版标段，再分配节点或整改任务。');
    const form='<h3>新建待办</h3><form data-ops-form="task" class="ops-form">'+
      select('类型','category',['节点','整改'],'节点')+field('事项','title','','text','required maxlength="180" placeholder="例如：提交通信机房工程报价"')+
      field('负责人','owner',project.profile.owner,'text','required maxlength="80"')+field('期限（北京时间）','due','','date','required')+
      '<label class="ops-wide">关联复核依据<select name="row"><option value="">手工登记</option>'+
      project.findings.map(f=>'<option value="'+esc(f.id)+'">'+esc(f.title+' · '+f.state)+'</option>').join('')+'</select></label>'+
      paragraph('处理说明','note')+'<div class="ops-wide"><button type="submit">登记待办</button></div></form>';
    const rows=project.tasks.map(t=>{
      const moves=t.status==='已完成'?['重新打开']:t.status==='待复检'?['通过复检','退回修改']:t.category==='节点'?['完成']:['提交复检'];
      return '<details class="ops-task"><summary>'+esc(t.title)+' '+tag(t.display_status)+'</summary><p>'+esc([t.category,t.owner,t.due,t.note].filter(Boolean).join(' · '))+'</p>'+
        (t.basis?'<ul>'+t.basis.locations.map(loc=>'<li>'+esc(loc)+'</li>').join('')+'</ul>':'')+
        '<form data-ops-form="transition" data-target="'+esc(t.id)+'" class="ops-form">'+select('处理动作','action',moves,moves[0])+field('经办人','actor','','text','required maxlength="80"')+
        field('处理依据或复检意见','note','','text','required maxlength="1000"')+'<div><button type="submit">记录处理</button></div></form></details>';
    }).join('');
    const logs=project.history.slice().reverse().map(h=>row(h.action,h.time+' · '+h.detail)).join('');
    return form+'<h3>节点与整改清单</h3>'+(rows||empty('该标段尚无待办。'))+
      '<details class="ops-task"><summary>操作记录（'+project.history.length+'）</summary>'+(logs||empty('登记操作后在这里查看历史。'))+'</details>';
  }
  function inboxPanel(){
    const rules=inbox.subscriptions;
    const rule=rules.find(r=>r.id===ruleId)||blankRule;
    const list=rules.map(r=>row(r.name,[r.enabled?'启用中':'已暂停',r.keywords,r.region,r.kind].filter(Boolean).join(' · '),
      button('编辑','data-edit="'+esc(r.id)+'"')+button(r.enabled?'暂停':'启用','data-toggle="'+esc(r.id)+'"'))).join('');
    const form='<details class="ops-task" '+(ruleId?'open':'')+'><summary>'+(ruleId?'编辑订阅':'新建公告订阅')+'</summary><form data-ops-form="subscription" class="ops-form">'+
      field('订阅名称','name',rule.name,'text','required maxlength="64"')+field('关键词（空格分隔）','keywords',rule.keywords,'text','maxlength="150"')+
      select('关键词条件','mode',['全部词','任一词'],rule.mode)+field('地区','region',rule.region,'text','maxlength="80"')+
      '<label>公告类型<select name="kind"><option value="">全部</option>'+options(['招标','更正'],rule.kind)+'</select></label>'+
      '<div><button type="submit">保存订阅</button> '+(ruleId?button('取消编辑','data-edit=""'):'')+'</div></form></details>';
    const hits=inbox.items.map(n=>row(n.title,[n.rule,n.region,n.published,n.seen?'已读':'未读'].filter(Boolean).join(' · '),
      '<a class="ops-action" href="'+safeUrl(n.url)+'" target="_blank" rel="noopener">公告原文</a>'+
      (!n.seen?button('标为已读','data-read="'+esc(n.rule_id)+'" data-notice="'+esc(n.id)+'"'):''))).join('');
    return '<h3>本版订阅</h3>'+form+(list||empty('设定关键词或地区，匹配本机雷达已收录的公告。'))+
      '<h3>公告提醒 · '+inbox.unread+' 条未读</h3>'+(hits||empty('暂无订阅命中。可前往投标雷达同步公告，再点此处刷新。'))+
      (inbox.total>24?'<div class="ops-inline">'+button('上一页','data-offset="'+Math.max(0,offset-24)+'" '+(!offset?'disabled':''))+
        '<span>'+Math.floor(offset/24+1)+' / '+Math.ceil(inbox.total/24)+'</span>'+
        button('下一页','data-offset="'+(offset+24)+'" '+(offset+24>=inbox.total?'disabled':''))+'</div>':'');
  }
  function render() {
    const tabs={board:'运营看板',profile:'项目登记',tasks:'节点与整改',inbox:'订阅提醒'};
    const content={board:renderBoard,profile:profileForm,tasks:tasksPanel,inbox:inboxPanel}[panel]();
    host.innerHTML='<div class="ops-heading"><div><h2>投标运营</h2><p>'+esc(edition==='engineering'?'工程版':'通用版')+' · '+esc(project?.name||'全部项目')+'</p></div>'+
      '<div>'+button('刷新','data-refresh')+' <a class="ops-action" href="'+root()+'/export" download>导出台账</a></div></div>'+
      '<div class="ops-tabs" role="group" aria-label="投标运营功能">'+Object.entries(tabs).map(([id,name])=>button(name,'data-panel="'+id+'" aria-pressed="'+(panel===id)+'"')).join('')+
      '</div><p role="status" class="ops-feedback">'+esc(message)+'</p><div class="ops-body">'+content+'</div>';
    drafts.mount();
  }
  async function load(){
    const ticket=++serial;
    try {
      const [boardData,mail,detail]=await Promise.all([request(root()+'/overview'),request(root()+'/inbox?offset='+offset),caseId?request(projectUrl()):null]);
      if(ticket!==serial) return;
      overview=boardData;inbox=mail;project=detail;
      if(offset>0&&!mail.items.length){offset=Math.max(0,offset-24);return load();}
      render();
    } catch(err) {
      if(ticket!==serial) return;
      if(!status()) host.innerHTML='<h2>投标运营</h2><p role="status" class="ops-feedback"></p>'+button('重试','data-refresh');
      feedback(err.message,true);
    }
  }
  function enter(state) {
    if(!state||!['general','engineering'].includes(state.edition))return;
    const next=state.caseId||'';
    if(edition===state.edition && caseId===next && overview) return;
    if(edition!==state.edition){panel='board';ruleId='';offset=0;}
    edition=state.edition;caseId=next;message='';overview=inbox=project=null;
    host.innerHTML='<h2>投标运营</h2><p class="ops-feedback" role="status">正在读取本版台账…</p>';
    load();
  }
  host.addEventListener('click',async e=>{
    const button=e.target.closest('button');
    if(!button||button.type==='submit')return;
    if(button.hasAttribute('data-refresh')){message='';return load();}
    if(!inbox)return;
    if(button.dataset.panel){panel=button.dataset.panel;message='';return render();}
    if(button.hasAttribute('data-edit')){if(!button.dataset.edit&&button.closest('form'))drafts.commit(button.closest('form'));ruleId=button.dataset.edit;return render();}
    if(button.hasAttribute('data-offset')){offset=Number(button.dataset.offset);return load();}
    const ticket=serial;
    button.disabled=true;
    try {
      if(button.dataset.toggle){
        const r=inbox.subscriptions.find(x=>x.id===button.dataset.toggle);
        const {id,...data}=r;
        await request(root()+'/subscriptions/'+id,'PUT',{...data,enabled:!r.enabled});
      } else if(button.dataset.read) await request(root()+'/subscriptions/'+button.dataset.read+'/read/'+button.dataset.notice,'PUT');
      else return;
      if(ticket!==serial)return;
      message='已保存';await load();
    } catch(err){if(ticket===serial)feedback(err.message,true);}
    finally{button.disabled=false;}
  });
  host.addEventListener('submit',async e=>{
    const form=e.target.closest('[data-ops-form]');
    if(!form)return;
    e.preventDefault();
    const ticket=serial;
    const button=form.querySelector('button[type=submit]');
    button.disabled=true;
    const fields=new FormData(form), values=Object.fromEntries(fields);
    let path,body,method='POST';
    switch(form.dataset.opsForm){
      case 'profile':
        path=projectUrl()+'/profile';method='PUT';
        for(const k of ['deposit_amount','refund_by','delivered','result_amount'])values[k]=values[k]||null;
        body={...values,version:project.version};break;
      case 'task':path=projectUrl()+'/tasks';body={...values,version:project.version};break;
      case 'transition':path=projectUrl()+'/tasks/'+form.dataset.target;body={...values,version:project.version};break;
      case 'receipt':path=projectUrl()+'/receipts';fields.append('version',project.version);body=fields;break;
      case 'subscription':
        path=root()+'/subscriptions'+(ruleId?'/'+ruleId:'');method=ruleId?'PUT':'POST';
        body={...values,enabled:inbox.subscriptions.find(r=>r.id===ruleId)?.enabled??true};break;
    }
    try{
      await request(path,method,body);
      if(ticket!==serial)return;
      drafts.commit(form);ruleId='';message='已保存';await load();
    }catch(err){if(ticket===serial)feedback(err.message,true);}
    finally{button.disabled=false;}
  });
  window.addEventListener('editionchange',e=>enter(e.detail));
  window.addEventListener('editioncasechange',e=>enter(e.detail));
  enter(window.tenderEdition?.state());
})();