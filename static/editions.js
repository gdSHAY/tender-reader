'use strict';
(() => {
 const params = new URLSearchParams(location.search);
 const known = value => ['engineering','general'].includes(value);
 const query = params.get('edition');
 let previous;
 try { previous = localStorage.getItem('tender-edition'); } catch {}
 const edition = known(query) ? query : known(previous) ? previous : 'engineering';
 try { localStorage.setItem('tender-edition',edition); } catch {}
 const engineering = edition === 'engineering';
 const label = engineering ? '工程版' : '通用版';
 const review = document.getElementById('reviewPage');
 const routes = ['review','general','engineering','operations','preflight','assistant'];
 let caseId = '', caseVersion = null, lane = 'review';

 function url(path) {
  const result = new URL(path,location.origin);
  result.searchParams.set('edition',edition);
  return result.pathname + result.search + result.hash;
 }
 function state() { return {edition,caseId,caseVersion,lane}; }
 function openLane(target) {
  lane = routes.includes(target) && (engineering || target !== 'engineering') ? target : 'review';
  document.querySelectorAll('[data-workspace-lane]').forEach(button=>{
   button.setAttribute('aria-pressed',String(button.dataset.workspaceLane === lane));
  });
  document.querySelectorAll('[data-lane-panel]').forEach(panel=>{panel.hidden=panel.dataset.lanePanel !== lane;});
 }
 function updateCase(project) {
  const id=project?.id || '', version=project?.version ?? null;
  if(id===caseId && version===caseVersion)return;
  caseId=id;caseVersion=version;
  try { if(id)sessionStorage.setItem('tender-case-'+edition,id);else sessionStorage.removeItem('tender-case-'+edition); } catch {}
  window.dispatchEvent(new CustomEvent('editioncasechange',{detail:state()}));
 }
 function rememberedCase() {
  try { return sessionStorage.getItem('tender-case-'+edition) || ''; } catch { return ''; }
 }
 function selectCase(id) {
  if(!/^[a-f0-9]{32}$/.test(id))return;
  location.hash=lane==='review'?'review/'+id:'work/'+lane+'/'+id;
 }
 function evidenceUrl(id,ev) {
  const raw='/api/review/cases/'+encodeURIComponent(id)+'/files/'+encodeURIComponent(ev.file);
  if(!ev.page)return raw;
  const params=new URLSearchParams({case:id,file:ev.file,edition});
  return '/evidence-view.html?'+params+'#'+new URLSearchParams({page:ev.page,quote:ev.quote||''});
 }
 window.tenderEdition={state,url,evidenceUrl,openLane,updateCase,rememberedCase,selectCase};
 document.body.dataset.edition=edition;
 document.querySelectorAll('[data-edition-title]').forEach(node=>{node.textContent=label;});
 document.querySelectorAll('[data-for-edition]').forEach(node=>{node.hidden=node.dataset.forEdition!==edition;});
 document.querySelectorAll('[data-edition-select]').forEach(link=>{
  const selected=link.dataset.editionSelect===edition;
  if(selected) link.setAttribute('aria-current','true');
 });
 document.querySelectorAll('a[href="/"],a[href^="/review.html#"]').forEach(link=>{link.href=url(link.getAttribute('href'));});
 if(review){
  document.getElementById('workbenchTitle').textContent=engineering?'工程投标工作台':'通用投标工作台';
  document.getElementById('homeSummary').textContent=engineering?'从施工方案、工程量到补遗，把每次变更核对到原件。':'从公告筛选、企业资质到报价交付，逐项准备投标材料。';
  document.querySelector('[data-review-title]').textContent=engineering?'工程标段':'投标项目';
  document.getElementById('caseFieldLabel').textContent=engineering?'切换标段':'切换项目';
  document.getElementById('newCaseLabel').textContent=engineering?'新标段名称':'新项目名称';
  document.querySelector('#create button').lastChild.textContent=engineering?'新建标段':'新建项目';
  document.querySelector('#demo').lastChild.textContent=engineering?'打开工程示例':'打开通用示例';
  document.getElementById('module15Name').textContent=engineering?'清单差异':'报价差异';
  if(!engineering)document.querySelector('.module-tile.mod-05 small').textContent='对照采购要求与投标响应，核查服务、交付和质保时限及必备证明，点击证据回到 PDF 原页。';
  const module15=document.getElementById('module15Home');
  module15.textContent=engineering?'清单差异':'报价差异';
  if(!engineering)module15.nextElementSibling.textContent='对照采购清单与分项报价表，查找漏报、数量或单价差异，并核对各项合价。每条差异都可回到 Excel 原表。';
  if(!engineering){
   document.getElementById('caseName').placeholder='采购项目或包组名称';
   document.querySelector('#reviewEmpty h3').textContent='选择要处理的采购项目';
  }
  document.querySelectorAll('[data-workspace-lane]').forEach(button=>button.onclick=()=>{
   const target=button.dataset.workspaceLane;
   location.hash=target==='review'?('review'+(caseId?'/'+caseId:'')):'work/'+target+(caseId?'/'+caseId:'');
  });
  openLane('review');
 }
 window.dispatchEvent(new CustomEvent('editionchange',{detail:state()}));
})();