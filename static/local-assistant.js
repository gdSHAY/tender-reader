'use strict';
(() => {
 const host=document.getElementById('assistantTools');
 const h=escape;
 let cid='',revision=null,caseVersion=null,selected=new Map(),offset=0,serial=0;
 const endpoint=()=>'/api/assistant/cases/'+cid;
 const find=key=>host.querySelector('[data-a="'+key+'"]');
 const note=(value)=>{if(find('note'))find('note').textContent=value;};
 const run=async action=>{try{await action();}catch(error){note(error.message);}};
 function refs(){
  find('selected').innerHTML=[...selected.values()].map((e,i)=>'<li><button type="button" data-remove="'+h(e.id)+'" aria-label="移除第 '+(i+1)+' 条依据">×</button> ['+(i+1)+'] <a target="_blank" rel="noopener" href="/api/review/cases/'+cid+'/files/'+h(e.file)+'#page='+e.page+'">'+h(e.name)+' · 第 '+e.page+' 页</a> '+h(e.quote)+'</li>').join('');
 }
 async function load(reset=false){
  const ticket=++serial;
  const result=await fetchResult(endpoint()+'?q='+encodeURIComponent(find('search').value)+'&offset='+offset);
  if(ticket!==serial)return;
  if(reset){
   revision=result.draft.revision;caseVersion=result.case_version;
   selected=new Map(result.draft.sources.map(e=>[e.id,e]));find('title').value=result.draft.title||'投标响应说明';
   find('body').value=result.draft.body;find('download').hidden=!revision;refs();
  }
  find('results').replaceChildren(...result.sources.map(e=>{
   const label=document.createElement('label'),c=document.createElement('input');
   c.type='checkbox';c.checked=selected.has(e.id);c.dataset.uid=e.id;
   c.onchange=()=>{
    if(c.checked && selected.size===12){c.checked=false;note('一次最多选择 12 条原句');return;}
    if(c.checked)selected.set(e.id,e);else selected.delete(e.id);
    dirty();refs();
   };
   label.append(c,document.createTextNode(e.name+' · 第 '+e.page+' 页　'+e.quote));return label;
  }));
  find('prev').disabled=offset===0;find('next').disabled=offset+40>=result.total;
  find('count').textContent=result.total?'第 '+(offset+1)+'–'+Math.min(offset+40,result.total)+' 条，共 '+result.total+' 条':'暂无匹配原句';
 }
 function dirty(){find('download').hidden=true;}
 function payload(){return {case_version:caseVersion,revision,ids:[...selected.keys()],title:find('title').value,body:find('body').value};}
 function view(state){
  if(state.caseId===cid && state.caseVersion===caseVersion && host.children.length)return;
  ++serial;cid=state.caseId;caseVersion=state.caseVersion;revision=null;offset=0;selected=new Map();
  if(!cid){host.innerHTML='<div class="panel"><h2>本地写作</h2><p>先在上方选择项目，再引用标书原句起草正文。</p></div>';return;}
  host.innerHTML='<div class="panel draft-space"><h2>本地写作</h2><p>选取原文作为依据，编辑工作草稿并导出 Word。</p><details><summary>选择原文依据</summary><form data-a="filter"><label>搜索原句或文件名<input data-a="search" type="search"></label><button>查找</button></form><div class="draft-results" data-a="results"></div><div class="draft-pages"><button data-a="prev">上一页</button><span data-a="count"></span><button data-a="next">下一页</button></div></details><ol data-a="selected" class="draft-refs"></ol><label>草稿标题<input data-a="title" maxlength="160"></label><label>正文<textarea data-a="body" rows="9" maxlength="60000"></textarea></label><details><summary>用本机模型辅助起草</summary><label>写作要求<input data-a="instruction" maxlength="1200" placeholder="例如，根据已选择的原文编写服务响应说明"></label><button data-a="models">读取本机模型</button><select data-a="model" aria-label="本机模型"><option value="">请选择模型</option></select><button data-a="suggest">生成预览</button><section data-a="preview" hidden><h3>待采用草稿</h3><textarea data-a="result" rows="6" aria-label="模型生成预览"></textarea><button data-a="accept">采用到正文</button></section></details><div class="draft-pages"><button class="primary" data-a="save">保存草稿</button><a data-a="download" href="'+endpoint()+'/word" download hidden>导出已保存 Word</a></div><p data-a="note" role="status"></p></div>';
  find('filter').onsubmit=e=>{e.preventDefault();offset=0;run(()=>load());};
  find('next').onclick=()=>{offset+=40;run(()=>load());};find('prev').onclick=()=>{offset=Math.max(0,offset-40);run(()=>load());};
  find('selected').onclick=e=>{const b=e.target.closest('[data-remove]');if(b){selected.delete(b.dataset.remove);const c=host.querySelector('[data-uid="'+b.dataset.remove+'"]');if(c)c.checked=false;dirty();refs();}};
  find('title').oninput=find('body').oninput=dirty;
  find('models').onclick=()=>run(async()=>{const id=cid;const m=await fetchResult('/api/assistant/models');if(id!==cid)return;find('model').innerHTML=m.models.map(x=>'<option>'+h(x)+'</option>').join('');note(m.models.length?'请选择本机模型。':'未发现本机模型，可继续手动编辑和导出。');});
  find('suggest').onclick=()=>run(async()=>{
   if(!find('model').value||!find('instruction').value.trim()||!selected.size)throw Error('请选择原句、本机模型，并填写写作要求。');
   const id=cid,button=find('suggest');button.disabled=true;note('本机模型正在起草…');
   try{const r=await post(endpoint()+'/preview',{...payload(),model:find('model').value,instruction:find('instruction').value});if(id!==cid)return;find('result').value=r.body;find('preview').hidden=false;note('请核对预览后采用。');}finally{button.disabled=false;}
  });
  find('accept').onclick=()=>{find('body').value=find('result').value;find('preview').hidden=true;dirty();};
  find('save').onclick=()=>run(async()=>{
   const id=cid,button=find('save');button.disabled=true;
   try{const d=await fetchResult(endpoint(),{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload())});if(cid!==id)return;revision=d.revision;find('download').hidden=false;note('工作草稿 v'+revision+' 已保存。');}finally{button.disabled=false;}
  });
  run(()=>load(true));
 }
 window.addEventListener('editioncasechange',e=>view(e.detail));view(tenderEdition.state());
})();