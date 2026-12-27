'use strict';
(() => {
 const base='/api/radar', blankFilters=()=>({q:'',source:'',source_ids:'',region:'',kind:'',scope:'all',industry:'',places:'',price_basis:'budget',currency:'CNY',order:'latest'});
 let filters=blankFilters(),summary=null,page=1,revision=0,overviewRevision=0,opened='',detailRev=0,route='',autoTried=false,reloading=false,timer,toastTimer;
 const el=id=>document.getElementById(id),safe=escape;
 const glyph=name=>'<i aria-hidden="true" class="ic i-'+name+'"></i>';
 const opt=(value,label)=>'<option value="'+safe(value)+'">'+safe(label)+'</option>';
 const params=()=>new URLSearchParams(Object.entries(filters).filter(([,value])=>value!==""&&value!=null));
 function toast(text,bad=false){clearTimeout(toastTimer);el('flash').textContent=text;el('flash').classList.toggle('bad',bad);el('flash').hidden=false;toastTimer=setTimeout(()=>el('flash').hidden=true,4500);}
 async function json(url,method='GET',body){
  const options={method};if(body!==undefined){options.headers={'Content-Type':'application/json'};options.body=JSON.stringify(body);}
  return fetchResult(tenderEdition.url(base+url),options);
 }
 function noticeError(e){toast(e.message,true);}
 function dateText(value){return value?value.slice(0,16).replace('T',' '):'从未同步';}
 function setSelect(id,options,value){const select=el(id);select.innerHTML=options;select.value=value;}
 function setControls(){
  el('rq').value=filters.q;
  if(summary){
   setSelect('rRegion',opt('','全部地区')+summary.regions.map(x=>opt(x,x)).join(''),filters.region);
   sourcePicker?.update(summary.channels,(filters.source_ids||filters.source).split(',').filter(Boolean),summary.portals);
  }
  el('rScope').value=filters.scope;
  el('quickIndustry').value=filters.industry;
  if(!reloading)syncLabel();
  for(const input of el('radarAdvanced').elements){
   if(input.name)input.value=filters[input.name]||blankFilters()[input.name]||'';
  }
  locations?.update(filters.places);
  const industry=industries.find(x=>x.id===filters.industry);
  const ch=el('industrySelection');
  ch.hidden=!industry;
  ch.innerHTML=industry?'<span>'+safe(industry.name)+'</span><button type="button" data-clear-industry>清除专业</button>':'';
  wheel.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.industry===filters.industry)));
  const shown=industries.find(i=>i.id===highlightedIndustry);
  if(shown)el('ringCaption').textContent=shown.id===filters.industry?'当前筛选专业':'专业预览';
  const filtered=Object.entries(filters).some(([key,value])=>key!=='q'&&value&&value!==blankFilters()[key]);
  el('toggleFilter').classList.toggle('on',filtered);
  el('toggleFilter').title=filtered?'当前已启用筛选':'设置筛选条件';
 }
 function label(id){return summary?.channels.find(c=>c.id===id)?.name||id;}
 let industries=[],highlightedIndustry='';
 const wheel = el('blips');
 const plot = el('plot');
 const playButton = el('ringPlay');
 const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
 const motion = window.gsap;
 const rotateWheel = value => wheel.style.setProperty('--orbit-angle', value+'deg');
 const dwellMs = 6000;
 let angle = 0, elapsed = 0, playing = false, paused = false;
 let inView = false, pressedPointer = null, keyboardFocus = false;


 function tickOrbit(_time, deltaMs) {
  const dt = Math.min(deltaMs, 100);
  angle = (angle - dt * 360 / (dwellMs * industries.length)) % 360;
  rotateWheel(angle);
  elapsed += dt;
  if (elapsed >= dwellMs) {
   elapsed %= dwellMs;
   stepIndustry(1);
  }
 }

 function updatePlayback() {
  const available = Boolean(motion) && industries.length > 1 && !reducedMotion.matches;
  const shouldPlay = available && inView && !el('radarPage').hidden && !document.hidden &&
   !paused && pressedPointer === null && !keyboardFocus && !document.querySelector('dialog[open]');
  playButton.disabled = !available;
  playButton.textContent = !motion ? '手动浏览' : reducedMotion.matches ? '已减弱动态效果' : paused ? '继续轮播' : '暂停轮播';
  el('ringCenter').setAttribute('aria-live', shouldPlay ? 'off' : 'polite');
  if (playing === shouldPlay) return;
  playing = shouldPlay;
  if (playing) motion.ticker.add(tickOrbit);
  else motion?.ticker.remove(tickOrbit);
 }

 playButton.onclick = () => { paused = !paused; updatePlayback(); };
 new IntersectionObserver(([entry]) => {
  inView = entry.isIntersecting;
  updatePlayback();
 }).observe(plot);
 const dialogObserver = new MutationObserver(updatePlayback);
 document.querySelectorAll('dialog').forEach(dialog =>
  dialogObserver.observe(dialog, {attributes:true, attributeFilter:['open']}));
 reducedMotion.addEventListener('change', updatePlayback);
 document.addEventListener('visibilitychange', updatePlayback);
 plot.addEventListener('pointerdown', event => {
  if (!event.isPrimary) return;
  pressedPointer = event.pointerId;
  keyboardFocus = false;
  updatePlayback();
 }, true);
 function releasePointer(event) {
  if (event.pointerId !== pressedPointer) return;
  pressedPointer = null;
  updatePlayback();
 }
 window.addEventListener('pointerup', releasePointer, true);
 window.addEventListener('pointercancel', releasePointer, true);
 window.addEventListener('blur', () => { pressedPointer = null; updatePlayback(); });
 plot.addEventListener('focusin', event => {
  keyboardFocus = event.target !== playButton && event.target.matches(':focus-visible');
  updatePlayback();
 });
 plot.addEventListener('focusout', () => { keyboardFocus = false; updatePlayback(); });

 const industryColors=['cobalt','umber','violet','slate','coral'];
 function chooseIndustry(index,focusTile=false){
  const count=industries.length;
  if(!count)return;
  const at=(index+count)%count;
  const item=industries[at];
  highlightedIndustry=item.id;
  wheel.querySelectorAll('button').forEach((button,i)=>{
   button.tabIndex=i===at?0:-1;
   button.dataset.highlighted=String(i===at);
   button.setAttribute('aria-pressed',String(button.dataset.industry===filters.industry));
   if(focusTile&&i===at)button.focus({preventScroll:true});
  });
  el('ringCaption').textContent=filters.industry===item.id?'当前筛选专业':'专业预览';
  el('ringTitle').textContent=item.name;
  el('ringBuyer').textContent=item.description;
  el('ringCount').textContent=(at+1)+' / '+count;
  el('ringOpen').hidden=false;
 }
 function renderIndustryRing(items){
  industries=items;
  wheel.replaceChildren(...items.map((item,i)=>{
   const angle=2*Math.PI*i/items.length-Math.PI/2;
   const button=document.createElement('button');
   button.type='button'; button.className='orbit-choice';button.dataset.industry=item.id;
   button.title=item.name;button.setAttribute('aria-label','筛选'+item.name);
   button.style.left=(50+43*Math.cos(angle))+'%';button.style.top=(50+43*Math.sin(angle))+'%';
   button.innerHTML='<span class="industry-slip '+industryColors[i%industryColors.length]+'">'+glyph(item.icon)+'</span>';
   return button;
  }));
  chooseIndustry(Math.max(0,items.findIndex(i=>i.id===filters.industry)));
  updatePlayback();
 }
 function stepIndustry(step,focus=false){
  if(industries.length)chooseIndustry(industries.findIndex(item=>item.id===highlightedIndustry)+step,focus);
 }
 function selectIndustry(id){
  const limit=industries.findIndex(item=>item.id===id);
  if(limit<0)return;
  filters.industry=id;page=1;elapsed=0;
  chooseIndustry(limit);
  list().catch(noticeError);
 }
 function manualStep(step,focus=false){elapsed=0;stepIndustry(step,focus);}
 el('ringPrev').onclick=()=>manualStep(-1);el('ringNext').onclick=()=>manualStep(1);
 el('ringOpen').onclick=()=>selectIndustry(highlightedIndustry);
 el('quickIndustry').onchange=e=>{if(e.target.value)selectIndustry(e.target.value);else{filters.industry='';page=1;list().catch(noticeError);}};
 wheel.onclick=e=>{const choice=e.target.closest('[data-industry]');if(choice)selectIndustry(choice.dataset.industry);};
 wheel.onkeydown=e=>{
  if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();manualStep(e.key==='ArrowLeft'?-1:1,true);}
 };
 let locations=null,sourcePicker=null,noticeIds=[];
 async function loadCatalog(){
  if(locations)return;
  const data=await json('/catalog');
  if(locations)return;
  renderIndustryRing(data.industries);
  setSelect('rIndustry',opt('','全部专业')+data.industries.map(x=>opt(x.id,x.name)).join(''),filters.industry);
  setSelect('quickIndustry',el('rIndustry').innerHTML,filters.industry);
  setSelect('rMethod',opt('','全部采购方式')+data.methods.map(x=>opt(x,x)).join(''),filters.method||'');
  setSelect('rCurrency',data.currencies.map(x=>opt(x,x==='CNY'?'CNY 人民币':x)).join(''),filters.currency||'CNY');
  locations=radarPickers.catalogControl(el('geographyPicker'),data,selection=>{
   filters.places=selection;filters.region='';page=1;list().catch(noticeError);
  });
  sourcePicker=radarPickers.sourceDirectory(el('sourcePortals'),data,async(ids,changes)=>{
   let saved=summary?.portals||[];
   if(changes.add.length||changes.remove.length){
    const result=await json('/portals','PUT',changes);
    saved=result.portals;
    if(summary)summary.portals=saved;
   }
   if(ids.join(',')!==(filters.source_ids||filters.source)){
    filters.source='';filters.source_ids=ids.join(',');page=1;list().catch(noticeError);
   }
   return saved;
  });
  setControls();
 }
 async function overview(){
  const ticket=++overviewRevision;
  const value=await json('/overview');if(ticket!==overviewRevision)return;
  summary=value;el('mTotal').textContent=summary.total.toLocaleString();el('mStar').textContent=summary.stars;el('mCase').textContent=summary.linked;el('navStars').textContent=summary.stars||'';
  const last=summary.channels.map(c=>c.checked||'').sort().at(-1);
  el('syncTime').textContent=last?'上次同步 '+dateText(last)+' · 北京时间':'等待首次同步';
  const ok=summary.channels.filter(c=>c.success&&!c.error).length;
  el('sourceState').textContent='列表只统计本机从已接入栏目收录的招标公告。'+(last?'最近一次同步成功的渠道有 '+ok+' 个，共 '+summary.channels.length+' 个。':'同步后可离线查看已收录的公告。');
  el('savedViews').innerHTML=summary.views.length?summary.views.map(v=>'<div class="saveditem"><button class="sourceitem" data-view="'+v.id+'">'+glyph('list-filter')+safe(v.name)+'</button><button class="textbtn" data-remove="'+v.id+'" aria-label="删除筛选 '+safe(v.name)+'">'+glyph('x')+'</button></div>').join(''):'<p class="savedempty">设置关键词和地区后，可将常用组合保存在这里。</p>';
  setControls();
 }
 function item(n){
  const isChange=n.kind==='更正', buyer=n.buyer||label(n.source);
  const m=n.meta||{};
  const industryNames=(m.industry||[]).filter(id=>id!=='other').map(id=>industries.find(i=>i.id===id)?.name||'').filter(Boolean);
  const qualification=m.checked?'':' · 详情待补';
  const metadata=[m.city&&m.city!==n.region?m.city:'',m.method,m.budget!=null?new Intl.NumberFormat('zh-CN').format(m.budget)+' '+m.currency:'',...industryNames.slice(0,2)].filter(Boolean).join(' · ');
  return '<article class="opp"><span class="opp-icon '+(isChange?'amend':'')+'" aria-hidden="true">'+glyph(isChange?'activity':'file-search')+'</span><button class="opp-main" data-open="'+n.id+'"><span class="otitle">'+safe(n.title)+'</span><span class="opp-meta"><span class="kind '+(isChange?'amend':'')+'">'+safe(n.kind)+'</span><span>'+safe(n.region)+'</span><span class="sep">·</span><time>'+safe(n.published)+'</time>'+(n.deadline?'<span class="due-line">截止 '+safe(n.deadline)+'</span>':'')+(n.case_id?'<span class="kind">已转标段</span>':'')+'</span><span class="oppbuyer">'+safe(buyer+qualification)+'</span>'+(metadata?'<span class="opp-meta radar-extra">'+safe(metadata)+'</span>':'')+'</button><button class="starbtn" data-star="'+n.id+'" aria-label="'+(n.starred?'取消关注':'关注公告')+'" aria-pressed="'+Boolean(n.starred)+'">'+glyph('bookmark')+'</button></article>';
 }
 async function list(){
  const ticket=++revision;const query=params();query.set('page',page);el('results').setAttribute('aria-busy','true');
  el('radarExport').href=tenderEdition.url(base+'/export?'+params());setControls();
  try{
   const data=await json('/notices?'+query);if(ticket!==revision)return;
   noticeIds=data.items.map(item=>item.id);el('completePage').hidden=!data.items.some(item=>!item.meta?.checked);
   page=data.page;const pages=Math.max(1,Math.ceil(data.total/data.size));
   el('feedCount').textContent=data.total+' 条已收录招标公告 · '+({latest:'按发布时间降序',deadline:'按截标时间排序',price_asc:'按金额从低到高',price_desc:'按金额从高到低'}[filters.order]||'按发布时间降序');
   el('results').innerHTML=data.items.length?data.items.map(item).join(''):'<div class="emptyresult"><div class="emptyicon">'+glyph('inbox')+'</div><strong>'+(!summary?.total?'暂无已收录公告':filters.scope==='star'?'暂无符合条件的关注公告':'没有符合条件的公告')+'</strong><p>'+(!summary?.total?'点击“同步公告”从公开来源获取列表。':filters.scope==='star'?'点击公告旁的书签即可关注。':filters.scope==='due'?'只计入已核对的递交截止时间。在公告详情点击“核对官网详情”可更新。':'试试其他关键词或重置筛选条件。')+'</p></div>';
   window.workspaceMotion?.rows(el('results'));
   el('pages').textContent='第 '+page+' / '+pages+' 页';el('rPrev').disabled=page<=1;el('rNext').disabled=page>=pages;
  }finally{if(ticket===revision)el('results').setAttribute('aria-busy','false');}
 }
 function syncLabel(){
  el('syncRadar').querySelector('span').textContent=(filters.source_ids||filters.source)?'同步所选渠道':'同步公告';
 }
 async function sync(){
  if(reloading)return;reloading=true;const b=el('syncRadar');b.disabled=true;b.querySelector('span').textContent='同步中';el('plot').classList.add('scanning');
  try{const ids=filters.source_ids||filters.source;const r=await json('/sync'+(ids?'?'+new URLSearchParams({source_ids:ids}):''),'POST');await overview();await list();toast(r.success?'同步 '+r.success+' / '+r.channels+' 个渠道，新增 '+r.added+' 条公告。':'来源暂未更新，保留已收录公告。',!r.success);}
  catch(e){noticeError(e);}finally{reloading=false;b.disabled=false;syncLabel();el('plot').classList.remove('scanning');}
 }
 function jump(scope){
  filters.scope=scope;page=1;
  const dest=scope==='star'?'star':'radar';
  if(location.hash!=='#'+dest){history.pushState(null,'','#'+dest);showPage(false).catch(noticeError);}else list().catch(noticeError);
 }
 const destinations = {home:'主页',about:'工作台简介',radar:'投标雷达',star:'我的关注',review:'标段复核',reader:'单文件读标'};
 function paintNav(dest){
  document.querySelectorAll('[data-dest]').forEach(a=>{
   if(a.dataset.dest===dest)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current');
   a.setAttribute('aria-label',destinations[a.dataset.dest]);
  });
  window.workspaceMotion?.navigation();
 }
 async function showPage(resetScope=true){
  const hash=location.hash.slice(1);
  const section=hash.split('/')[0];
  const dest=section==='work'?'review':Object.hasOwn(destinations,section)&&section!=='reader'?section:'home';
  const changed=dest!==route;
  route=dest;paintNav(dest);
  const visiblePage=dest==='star'?'radar':dest;
  for(const page of ['home','about','radar','review'])el(page+'Page').hidden=page!==visiblePage;
  document.body.dataset.page=dest;
  updatePlayback();
  document.title=destinations[dest]+' · 阅标';
  if(changed){
   window.scrollTo({top:0,behavior:'instant'});
   window.workspaceMotion?.enter(el(visiblePage+'Page'));
  }
  if(dest==='home'||dest==='about'){
   if(section==='guide')el('startGuide').scrollIntoView({block:'start'});
   return;
  }
  if(dest==='review'){
   const pieces=hash.split('/');
   const workspace=section==='work';
   tenderEdition.openLane(workspace ? pieces[1] : 'review');
   const target=workspace?pieces[2]:pieces[1];
   const module=workspace?'':pieces[2];
   const chosenModule=['05','06','15'].includes(target)?target:module;
   if(['05','06','15'].includes(chosenModule)){tab=chosenModule;document.body.dataset.module=tab;}
   const explicitId=target&&/^[a-f0-9]{32}$/.test(target);
   const id=explicitId?target:!project&&!working?tenderEdition.rememberedCase():null;
   if(chosenModule===target){document.querySelectorAll('[data-tab]').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.tab===tab)));if(project)await render();}
   if(id&&/^[a-f0-9]{32}$/.test(id)){
    const stale = () => location.hash.slice(1)!==hash || (!explicitId && (working || Boolean(project)));
    let selected;
    try{selected=await fetchResult(api+'/'+id);}catch(error){
     if(stale())return;
     if(explicitId)throw error;
     sessionStorage.removeItem('tender-case-'+tenderEdition.state().edition);
     return;
    }
    if(stale())return;
    if(selected.edition!==tenderEdition.state().edition){
     if(explicitId)location.replace('?edition='+selected.edition+location.hash);
     return;
    }
    await listCases(id);if(stale())return;
    project=selected;clearMapping();el('file').value='';await render();message('已打开项目。');
   }
   el('reviewEmpty').hidden=Boolean(project);
   if(!project&&chosenModule)el('message').textContent='已选'+({'05':'响应矩阵','06':'补遗影响','15':'清单差异'})[chosenModule]+'，请选择或新建标段。';
   return;
  }
  if(resetScope&&changed){filters.scope=dest==='star'?'star':(filters.scope==='star'?'all':filters.scope);page=1;}
  el('radarTitle').textContent=dest==='star'?'我的关注':'投标雷达';el('feedHead').textContent=dest==='star'?'关注的招标公告':'招标公告';
  el('radarSub').textContent=dest==='star'?'查看收藏的公告、跟进备注与关联标段。':'先选专业，再按地区、预算和投标截止时间缩小范围。轮播只预览专业，点选才应用筛选。';
  await Promise.all([overview(),loadCatalog()]);if(route!==dest)return;await list();
  if(!autoTried&&summary&&!summary.channels.some(c=>c.checked)){autoTried=true;sync();}
 }
 function deadlineNote(n){
  const d=n.details||{};
  if(!d.checked)return '核对官网详情后，可查看原文列出的递交截止时间。';
  if(d.deadline)return '原文依据：'+d.deadline_evidence;
  if(n.kind==='更正')return '更正公告可能同时出现新旧时间，请核对官方原文。'+(d.deadline_evidence?' 原文摘录：'+d.deadline_evidence:'');
  if(d.deadline_evidence)return '原文出现不同的递交时间，请核对标段。'+d.deadline_evidence;
  return '已核对 '+dateText(d.checked)+'，空缺字段请查看原文。';
 }
 function extraFacts(d,m){
  return [['项目编号',m.code],['采购方式',m.method],['最高限价',d.ceiling],['中标供应商',m.winner],['履约期限或要求',m.contract],['投标保证金',m.bond],['中小企业预留',m.sme==='yes'?'专门面向或预留':m.sme==='no'?'公告明确不限定':''],['联合体',m.joint==='yes'?'接受':m.joint==='no'?'不接受':''],['中标金额',d.award||m.award!=null&&m.award+' '+m.currency]].filter(([,value])=>value).map(([title,value])=>'<dt>'+safe(title)+'</dt><dd>'+safe(value)+'</dd>').join('');
 }
 function detailHtml(n){
  const d=n.details||{},url=safe(n.url),m=n.meta||{};
  return '<div class="dcontent"><p class="dtype">'+safe(label(n.source))+' / '+safe(n.kind)+'</p><h2>'+safe(n.title)+'</h2><div class="doperations"><a class="primary button" target="_blank" rel="noopener" href="'+url+'">查看官方原文</a><button data-dstar aria-pressed="'+Boolean(n.starred)+'">'+glyph('bookmark')+(n.starred?'已关注':'关注')+'</button></div><dl><dt>发布时间</dt><dd>'+safe(n.published)+'（北京时间）</dd><dt>地区</dt><dd>'+safe(n.region)+'</dd><dt>采购人</dt><dd>'+safe(n.buyer)+'</dd><dt>项目预算</dt><dd data-budget>'+safe(d.budget||'待核原文')+'</dd><dt>投标截止</dt><dd data-deadline>'+safe(d.deadline?d.deadline+'（北京时间）':'待核原文')+'</dd><dt>采购品目</dt><dd data-category>'+safe(d.category||'待核原文')+'</dd><div class="notice-extra" data-extra>'+extraFacts(d,m)+'</div></dl><div class="dsection"><button data-inspect class="glass">'+glyph('refresh-cw')+'核对官网详情</button><p class="progressmsg" id="sourceDetailNote">'+safe(deadlineNote(n))+'</p></div><div class="dsection" id="opportunityAssessment"></div><div class="dsection"><h3>跟进备注</h3><label><textarea id="opNote" aria-label="公告跟进备注" rows="3" maxlength="2000" placeholder="记录报名条件、资料或跟进事项">'+safe(n.note)+'</textarea></label><button data-note class="glass">保存备注</button></div><div class="dsection"><h3>转入标段复核</h3>'+(n.case_id?'<button class="primary" data-gocase="'+safe(n.case_id)+'">打开已关联标段</button>':'<select id="caseTarget" aria-label="目标标段">'+opt('','按公告名称新建标段')+'</select><button class="primary" data-convert>确认转入</button>')+'<p class="progressmsg" id="detailStatus" role="status"></p></div></div>';
 }
 async function openNotice(id){
  opened=id;const token=++detailRev;const dlg=el('radarDetail');
  if(!dlg.open){dlg.showModal();window.workspaceMotion?.open(dlg);}el('detailBody').innerHTML='<div class="dcontent">正在读取公告…</div>';
  try{
   const [n,cases]=await Promise.all([json('/notices/'+id),fetchResult(tenderEdition.url(api))]);
   if(token!==detailRev||!dlg.open)return;
   el('detailBody').innerHTML=detailHtml(n);window.dispatchEvent(new CustomEvent('radarnoticeopen',{detail:{id:n.id}}));if(el('caseTarget'))el('caseTarget').innerHTML+=cases.map(c=>opt(c.id,c.name)).join('');
  }catch(e){if(token===detailRev)el('detailBody').textContent=e.message;}
 }
 async function refreshList(){await overview();await list();}
 el('detailBody').addEventListener('click',async e=>{
  const b=e.target.closest('button');if(!b||b.disabled||b.closest('#opportunityAssessment'))return;
  const id=opened,token=detailRev,npath='/notices/'+id;const status=el('detailStatus');b.disabled=true;
  try{
   if(b.hasAttribute('data-dstar')){
    const n=await json(npath+'/star','PUT',{starred:b.getAttribute('aria-pressed')!=='true'});
    b.setAttribute('aria-pressed',Boolean(n.starred));b.innerHTML=glyph('bookmark')+(n.starred?'已关注':'关注');await refreshList();
   }else if(b.hasAttribute('data-note')){await json(npath+'/note','PUT',{note:el('opNote').value});status.textContent='备注已保存到本机。';}
   else if(b.hasAttribute('data-inspect')){
    const msg=el('sourceDetailNote');msg.textContent='正在读取官网详情…';
    const n=await json(npath+'/inspect','POST');if(token!==detailRev)return;
    const d=n.details;el('detailBody').querySelector('[data-budget]').textContent=d.budget||'待核原文';el('detailBody').querySelector('[data-deadline]').textContent=d.deadline?d.deadline+'（北京时间）':'待核原文';el('detailBody').querySelector('[data-category]').textContent=d.category||'待核原文';el('detailBody').querySelector('[data-extra]').innerHTML=extraFacts(d,n.meta||{});msg.textContent=deadlineNote(n);window.dispatchEvent(new CustomEvent('radarnoticeopen',{detail:{id:n.id}}));await list();
   }else if(b.hasAttribute('data-convert')||b.hasAttribute('data-gocase')){
    const target=b.dataset.gocase||(await json(npath+'/case','POST',{case_id:el('caseTarget').value})).case_id;
    if(token!==detailRev)return;
    el('radarDetail').close();location.hash='review/'+target;
   }
  }catch(error){if(token===detailRev){status.textContent=error.message;if(b.hasAttribute('data-inspect'))el('sourceDetailNote').textContent='详情更新失败，可查看官方原文。';}}
  finally{b.disabled=false;}
 });
 el('results').onclick=async e=>{const b=e.target.closest('button');if(!b)return;
  if(b.dataset.open){await openNotice(b.dataset.open);return;}
  if(b.dataset.star){b.disabled=true;try{await json('/notices/'+b.dataset.star+'/star','PUT',{starred:b.getAttribute('aria-pressed')!=='true'});await refreshList();}catch(error){noticeError(error);}finally{b.disabled=false;}}
 };
 document.querySelectorAll('[data-close-dialog]').forEach(b=>b.onclick=()=>b.closest('dialog').close());
 document.querySelectorAll('dialog').forEach(d=>d.addEventListener('click',e=>{if(e.target===d){const r=d.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)d.close();}}));
 el('radarDetail').addEventListener('close',()=>{opened='';detailRev++;});
 el('syncRadar').onclick=sync;
 el('findForm').onsubmit=e=>{e.preventDefault();clearTimeout(timer);filters.q=el('rq').value.trim();page=1;list().catch(noticeError);};
 el('rq').oninput=()=>{filters.q=el('rq').value;page=1;clearTimeout(timer);timer=setTimeout(()=>list().catch(noticeError),160);};
 function showFilters(show){el('filterBox').hidden=el('radarAdvanced').hidden=!show;el('toggleFilter').setAttribute('aria-expanded',String(show));}
 el('toggleFilter').onclick=()=>showFilters(el('filterBox').hidden);
 el('focusSources').onclick=()=>sourcePicker?.open();
 el('focusGeography').onclick=()=>el('geographyPicker').querySelector('[data-open-locations]')?.click();
 el('industrySelection').onclick=e=>{if(e.target.matches('[data-clear-industry]')){filters.industry='';page=1;list().catch(noticeError);}};
 el('radarAdvanced').onsubmit=e=>{
  e.preventDefault();const next={...filters,...Object.fromEntries(new FormData(e.currentTarget))};
  for(const [lo,hi] of [['price_min','price_max'],['duration_min','duration_max'],['published_from','published_to'],['deadline_from','deadline_to']]){
   if(next[lo]&&next[hi]&&(lo.endsWith('_min')?Number(next[lo])>Number(next[hi]):next[lo]>next[hi])){noticeError(Error('请检查日期或金额范围，起点不能大于上限。'));return;}
  }
  filters=next;page=1;
  const at=industries.findIndex(x=>x.id===filters.industry);if(at>=0)chooseIndustry(at);
  list().catch(noticeError);
 };
 el('completePage').onclick=async()=>{
  const b=el('completePage');b.disabled=true;b.textContent='正在核对本页原文…';
  try{
   const done=await json('/details/complete','POST',{ids:noticeIds});
   toast('补齐 '+done.updated+' 条，已有资料 '+done.cached+' 条，暂不可读 '+done.unavailable+' 条。');
   await list();
  }catch(e){noticeError(e);}finally{b.disabled=false;b.textContent='补齐本页公告字段';}
 };
 for(const [id,key] of [['rRegion','region'],['rScope','scope']])el(id).onchange=()=>{filters[key]=el(id).value;if(key==='region')filters.places='';page=1;if(key==='scope')jump(filters.scope);else list().catch(noticeError);};
 el('resetFilters').onclick=()=>{filters=blankFilters();jump(route==='star'?'star':'all');};
 document.querySelectorAll('[data-metric]').forEach(b=>b.onclick=()=>{filters=blankFilters();jump(b.dataset.metric);});
 el('rPrev').onclick=()=>{if(page>1){page--;list().catch(noticeError);}};el('rNext').onclick=()=>{page++;list().catch(noticeError);};
 el('saveView').onclick=()=>{el('viewName').value='';el('viewDialog').showModal();};
 el('viewForm').onsubmit=async e=>{e.preventDefault();try{await json('/views','POST',{name:el('viewName').value,filters});el('viewDialog').close();await overview();toast('筛选方案已保存。');}catch(error){noticeError(error);}};
 el('savedViews').onclick=async e=>{const b=e.target.closest('button');if(!b)return;
  try{if(b.dataset.view){const v=summary.views.find(x=>x.id===b.dataset.view);filters={...blankFilters(),...v.filters,kind:''};if(!summary.channels.some(c=>c.id===filters.source))filters.source='';filters.source_ids=filters.source_ids.split(',').filter(id=>summary.channels.some(c=>c.id===id)).join(',');if(filters.price_basis==='award'){filters.price_basis='budget';filters.price_min=filters.price_max='';}delete filters.winner;jump(filters.scope);showFilters(true);}
   else if(b.dataset.remove){await json('/views/'+b.dataset.remove,'DELETE');await overview();toast('筛选方案已删除。');}}
  catch(error){noticeError(error);}
 };
 document.querySelector('.skiplink').onclick=e=>{e.preventDefault();el('mainWorkspace').focus();};
 window.addEventListener('hashchange',()=>showPage().catch(noticeError));showPage().catch(noticeError);
})();
