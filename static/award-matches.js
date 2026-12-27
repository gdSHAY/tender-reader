'use strict';
(()=>{
 const host=document.getElementById('awardMatches');
 if(!host)return;
 const panel=host.closest('[data-lane-panel]') || host;
 let epoch=0,scheduled=false;
 const h=escape;
 const active=()=>!panel.hidden&&!document.getElementById('reviewPage')?.hidden;
 async function load(){
  const state=window.tenderEdition.state(), ticket=++epoch;
  if(!active())return;
  if(!state.caseId){host.innerHTML='';return;}
  try{
   const data=await fetchResult('/api/awards/'+encodeURIComponent(state.edition)+'/cases/'+encodeURIComponent(state.caseId));
   if(epoch!==ticket||!active())return;
   host.innerHTML='<div class="panel"><div class="sectionhead"><div><h2>中标结果候选</h2><p>本地 '+data.total_checked+' 条结果公告中匹配 '+data.items.length+' 条。请核对原文中的包号和中标单位，再登记投标结果。</p></div><button type="button" data-awards-refresh>重新匹配</button></div>'+
    (data.items.length?data.items.map(n=>'<article class="item"><h3><a href="'+h(n.url)+'" target="_blank" rel="noopener">'+h(n.title)+'</a></h3><p>'+h([n.source,n.buyer,n.published].filter(Boolean).join(' · '))+'</p><p>'+h(n.reason.join(' · '))+'</p></article>').join(''):
     '<p>暂无符合条件的候选。可在商务资料登记采购人和项目编号，并在投标雷达同步最新公告。</p>')+'</div>';
  }catch(err){if(epoch===ticket)host.innerHTML='<div class="panel"><p role="status">'+h(err.message)+'</p><button type="button" data-awards-refresh>重新匹配</button></div>';}
 }
 function schedule(){if(scheduled)return;scheduled=true;queueMicrotask(()=>{scheduled=false;load();});}
 host.addEventListener('click',e=>{if(e.target.closest('[data-awards-refresh]'))schedule();});
 const observer=new MutationObserver(schedule);
 for(const el of [panel,document.getElementById('reviewPage')].filter(Boolean))observer.observe(el,{attributes:true,attributeFilter:['hidden']});
 window.addEventListener('editionchange',schedule);window.addEventListener('editioncasechange',schedule);schedule();
})();
