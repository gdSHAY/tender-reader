'use strict';
(() => {
 const host=document.getElementById('materialSearch');
 let serial=0;
 function enter(){
  const ticket=++serial,{caseId}=tenderEdition.state();
  if(!caseId){host.replaceChildren();return;}
  host.innerHTML='<details class="panel"><summary>检索本项目投标主体的证书、业绩和方案</summary><form><label class="wide">待证明的条款、证书编号或方案关键词<input name="query" type="search" required maxlength="600"></label><label>检索方式<select name="model"><option value="">本地关键词</option></select></label><button type="button" data-local>读取本机模型</button><button class="primary">查找材料</button></form><p role="status"></p><div data-matches></div></details>';
  const form=host.querySelector('form'),note=host.querySelector('[role=status]'),results=host.querySelector('[data-matches]');
  host.querySelector('[data-local]').onclick=async()=>{
   try{const m=await fetchResult('/api/assistant/models');if(ticket!==serial)return;
    form.elements.model.innerHTML='<option value="">本地关键词</option>'+m.models.map(n=>'<option value="'+escape(n)+'">'+escape(n)+'</option>').join('');
    note.textContent=m.models.length?'可选择具有嵌入能力的模型进行混合检索。':'未发现本机模型，仍可按关键词或编号查找。';
   }catch(e){note.textContent=e.message;}
  };
  form.onsubmit=async e=>{
   e.preventDefault();const btn=form.querySelector('.primary');btn.disabled=true;note.textContent='正在查询…';results.replaceChildren();
   try{
    const v=await post('/api/material-search/'+caseId,Object.fromEntries(new FormData(form)));if(ticket!==serial)return;
    note.textContent=v.supplier+' · '+v.mode+' · '+v.items.length+' 条候选材料';
    results.innerHTML=v.items.map(m=>'<article class="item"><strong>'+escape(m.title)+'</strong><small>　'+escape(m.kind+' · v'+m.revision+' · '+m.methods.join(' / '))+'</small><p>'+escape(m.reference||'')+' '+escape(m.description)+'</p>'+(m.filename?'<a href="/api/general/materials/'+encodeURIComponent(m.id)+'/file?revision='+Number(m.revision)+'" download>下载该版原件</a>':'')+'</article>').join('');
   }catch(err){if(ticket===serial)note.textContent=err.message;}finally{btn.disabled=false;}
  };
 }
 window.addEventListener('editioncasechange',enter);enter();
})();