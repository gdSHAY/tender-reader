'use strict';
(() => {
 let serial=0;
 window.addEventListener('radarnoticeopen',evt=>{
  const root=document.getElementById('opportunityAssessment');
  if(!root)return;
  const ticket=++serial;
  const h=escape, id=evt.detail.id, edition=tenderEdition.state().edition;
  const path='/api/pursuit/'+edition+'/'+encodeURIComponent(id);
  root.innerHTML='<details><summary>评估这条公告是否值得投</summary><div class="pursuit-form"><form data-company><label>投标主体<input name="supplier" maxlength="180" list="pursuit-suppliers" placeholder="选择已有主体，或输入公司名" required></label><datalist id="pursuit-suppliers"></datalist><button>核对资格</button></form><div data-report></div><p data-pursuit-feedback role="status"></p></div></details>';
  const current=()=>ticket===serial && root.isConnected;
  const company=root.querySelector('[data-company]');
  const report=root.querySelector('[data-report]'), note=root.querySelector('[data-pursuit-feedback]');
  let seq=0,version=0,loaded='';
  const read=async(name,initial=false)=>{
   const request=++seq;const view=await fetchResult(path+'?supplier='+encodeURIComponent(name));
   if(!current()||request!==seq)return;
   root.querySelector('datalist').innerHTML=view.suppliers.map(x=>'<option value="'+h(x)+'"></option>').join('');
   if(initial)return;
   version=view.decision.version||0;loaded=name;
   const d=view.decision;
   const evidence=view.rows.map(row=>'<li><p>'+h(row.quote)+'</p><small>'+h(row.materials.length?row.materials.map(m=>m.title+' · '+m.status+(m.expiry?' '+m.expiry:'')).join(' / '):'未定位匹配材料，需人工核实')+'</small></li>').join('');
   report.innerHTML='<h4>'+h(name)+' · 资格依据</h4>'+(view.changed?'<p>公告或材料已更新，需重新核对上次决定。</p>':'')+(evidence?'<ul>'+evidence+'</ul>':'<p>'+(!view.checked?'先点“核对官网详情”读取资格原文。':'当前原文没有提取到明确资格条款，请核对官方文件。')+'</p>')+'<form data-decide><label>评估决定<select name="choice">'+['继续评估','拟投','暂缓','放弃'].map(x=>'<option '+(x===d.choice?'selected':'')+'>'+x+'</option>').join('')+'</select></label><label>负责人<input name="owner" required maxlength="80" value="'+h(d.owner)+'"></label><label>决定依据<textarea name="reason" required maxlength="1000">'+h(d.reason)+'</textarea></label><button>保存决定</button> <a download href="'+path+'/export?supplier='+encodeURIComponent(name)+'">导出评估单</a></form>';
   if(view.history.length){const history=document.createElement('details');history.innerHTML='<summary>评估历史（'+view.history.length+'）</summary>'+view.history.map(x=>'<p>'+h(x.time+' · '+x.choice+' · '+x.owner+' · '+x.reason)+'</p>').join('');report.append(history);}
  };
  const alert=e=>{if(current())note.textContent=e.message;};
  company.onsubmit=e=>{e.preventDefault();read(company.elements.supplier.value.trim()).catch(alert);};
  report.onsubmit=async e=>{
   e.preventDefault();const form=e.target;const b=form.querySelector('button');b.disabled=true;
   try{
    const r=await post(path,{...Object.fromEntries(new FormData(form)),supplier:loaded,version});
    if(!current())return;await read(loaded);note.textContent='评估决定 v'+r.version+' 已保存。';
   }catch(error){alert(error);}finally{b.disabled=false;}
  };
  root.querySelector('details').addEventListener('toggle',function init(){if(this.open){this.removeEventListener('toggle',init);read('',true).catch(alert);}});
 });
})();