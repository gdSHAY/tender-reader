'use strict';
window.radarPickers=(() => {
 const h=value=>escape(value);
 function catalogControl(host,data,onChange){
  let selected=new Set(),search='';
  const codeFor=(parent,child,domestic)=>{
   if(!domestic)return 'country:'+child.id;
   return 'city:'+child.code;
  };
  const panels=[
   {label:'国内',market:'domestic',nodes:data.china},
   {label:'海外',market:'overseas',nodes:data.overseas}
  ];
  function groupKey(panel,node){return (panel.market==='domestic'?'province:':'group:')+node.id;}
  function status(panel,node){
   const key=groupKey(panel,node);
   const all=selected.has('market:'+panel.market)||selected.has(key);
   const hits=node.children.filter(c=>selected.has(codeFor(node,c,panel.market==='domestic'))).length;
   return {all,partial:!all&&hits>0};
  }
  function check(value,text){
   const label=document.createElement('label'),input=document.createElement('input');
   input.type='checkbox';input.value=value;label.append(input,document.createTextNode(text));
   return label;
  }
  function set(input,checked,mixed=false){input.checked=checked;input.indeterminate=mixed;}
  function paint(){
   for(const input of host.querySelectorAll('input[type=checkbox]')){
    const panel=panels.find(p=>p.market===input.dataset.market);
    const node=panel?.nodes.find(n=>n.id===input.dataset.parent);
    if(input.value.startsWith('market:')){
     const all=selected.has(input.value);
     set(input,all,!all&&panel.nodes.some(n=>{const s=status(panel,n);return s.all||s.partial;}));
    }else if(input.dataset.branch){
     const s=status(panel,node);set(input,s.all,s.partial);
    }else if(node)set(input,status(panel,node).all||selected.has(input.value));
   }
   const entries=[...selected].map(value=>{
    const [type,...parts]=value.split(':');const key=parts.join(':');
    if(type==='market')return panels.find(p=>p.market===key)?.label||key;
    if(type==='province'||type==='group')return key;
    if(type==='country')return panels[1].nodes.flatMap(n=>n.children).find(c=>c.id===key)?.name||key;
    return data.china.flatMap(n=>n.children).find(c=>c.code===key)?.name||key;
   });
   host.querySelector('[data-location-count]').textContent=entries.length?'已选 '+entries.slice(0,4).join('、')+(entries.length>4?' 等 '+entries.length+' 项':''):'全部地区';
  }
  function change(input){
   const panel=panels.find(p=>p.market===input.dataset.market), domestic=panel.market==='domestic';
   const node=panel.nodes.find(n=>n.id===input.dataset.parent);
   const market='market:'+panel.market;
   if(input.value===market){
    for(const n of panel.nodes){
     selected.delete(groupKey(panel,n));
     n.children.forEach(c=>selected.delete(codeFor(n,c,domestic)));
    }
   }else{
    if(selected.delete(market))panel.nodes.forEach(n=>selected.add(groupKey(panel,n)));
    const parent=groupKey(panel,node);
    if(input.value===parent){
     node.children.forEach(c=>selected.delete(codeFor(node,c,domestic)));
    }else if(selected.delete(parent)){
     node.children.forEach(c=>selected.add(codeFor(node,c,domestic)));
    }
   }
   if(input.checked)selected.add(input.value);else selected.delete(input.value);
   if(node && input.value!==groupKey(panel,node) && node.children.every(c=>selected.has(codeFor(node,c,domestic)))){
    node.children.forEach(c=>selected.delete(codeFor(node,c,domestic)));selected.add(groupKey(panel,node));
   }
   if(panel.nodes.every(n=>selected.has(groupKey(panel,n)))){
    panel.nodes.forEach(n=>selected.delete(groupKey(panel,n)));selected.add(market);
   }
   paint();
  }
  function portals(container,links){
   for(const [title,url] of links||[]){
    if(!/^https?:\/\//.test(url))continue;
    const a=document.createElement('a');a.className='source-portal';a.href=url;a.target='_blank';a.rel='noopener';a.textContent=title;
    container.append(a);
   }
  }
  function renderRegions(){
   const target=host.querySelector('[data-location-tree]');
   const prior=new Set([...target.querySelectorAll('details[open][data-branch]')].map(n=>n.dataset.branch));
   const word=search.toLocaleLowerCase().trim();target.replaceChildren();
   for(const panel of panels){
    const section=document.createElement('section');
    const title=document.createElement('h3');title.textContent=panel.label;
    section.append(title);
    const all=check('market:'+panel.market,'全选'+panel.label);all.firstChild.dataset.market=panel.market;section.append(all);
    for(const node of panel.nodes){
     const domestic=panel.market==='domestic',parentMatches=node.name.toLocaleLowerCase().includes(word);
     const children=parentMatches?node.children:node.children.filter(c=>c.name.toLocaleLowerCase().includes(word)||c.id.toLocaleLowerCase().includes(word));
     if(word&&!parentMatches&&!children.length)continue;
     const branch=document.createElement('details');branch.dataset.branch=groupKey(panel,node);
     if(word||prior.has(branch.dataset.branch))branch.open=true;
     const summary=document.createElement('summary');summary.textContent=node.name+'（'+node.children.length+'）';
     const parent=check(groupKey(panel,node),'全选 '+node.name);
     Object.assign(parent.firstChild.dataset,{market:panel.market,parent:node.id,branch:'yes'});
     const contents=document.createElement('div');contents.className='location-children';contents.append(parent);
     const parentLinks=document.createElement('div');parentLinks.className='location-links';portals(parentLinks,node.portals);contents.append(parentLinks);
     for(const child of children){
      const row=document.createElement('div');row.className='location-entry';
      const control=check(codeFor(node,child,domestic),child.name);
      Object.assign(control.firstChild.dataset,{market:panel.market,parent:node.id});
      row.append(control);portals(row,child.portals);
      contents.append(row);
     }
     branch.append(summary,contents);section.append(branch);
    }
    target.append(section);
   }
   paint();
  }
  host.innerHTML='<div class="location-summary"><p data-location-count>全部地区</p><button type="button" data-open-locations>选择地区</button></div><dialog class="location-dialog"><div class="sectitle"><h2>选择项目地区</h2><button type="button" data-location-close>关闭</button></div><p class="muted">展开一级分类后可全选，或只勾选所需城市和国家。官网入口可直接打开查看。</p><input type="search" aria-label="搜索省份、城市、国家" placeholder="搜索省份、城市、国家"><div data-location-tree></div><div class="location-actions"><button type="button" data-location-clear>清空</button><button class="primary" type="button" data-location-apply>应用地区</button></div></dialog>';
  const dialog=host.querySelector('dialog');
  let saved='';
  host.querySelector('[data-open-locations]').onclick=()=>{
   selected=new Set(saved.split('|').filter(Boolean));
   search='';dialog.querySelector('input[type=search]').value='';renderRegions();dialog.showModal();
  };
  dialog.addEventListener('close',()=>{selected=new Set(saved.split('|').filter(Boolean));paint();});
  dialog.querySelector('[data-location-close]').onclick=()=>{dialog.close();};
  dialog.querySelector('[data-location-clear]').onclick=()=>{selected.clear();paint();};
  dialog.querySelector('[data-location-apply]').onclick=()=>{saved=[...selected].join('|');dialog.close();onChange(saved);};
  dialog.querySelector('input[type=search]').oninput=e=>{search=e.target.value;renderRegions();};
  dialog.onchange=e=>{if(e.target.matches('input[type=checkbox]'))change(e.target);};
  renderRegions();
  return {update(value){saved=value||'';if(dialog.open)return;selected=new Set(saved.split('|').filter(Boolean));paint();}};
 }
 function sourceDirectory(host,catalog,onApply){
  const portals=new Map();
  function add(links,market,area){
   for(const [name,url] of links||[]){
    if(!/^https?:\/\//i.test(url)||portals.has(url))continue;
    portals.set(url,{name,url,market,area});
   }
  }
  for(const [name,url] of catalog.shared){
   const domestic=/ccgp\.gov\.cn|ggzy\.gov\.cn/.test(url);
   add([[name,url]],domestic?'domestic':'international',domestic?'全国':'国际平台');
  }
  for(const province of catalog.china){
   add(province.portals,'domestic',province.name);
   for(const city of province.children)add(city.portals,'domestic',province.name+' · '+city.name);
  }
  for(const group of catalog.overseas){
   for(const country of group.children)add(country.portals,'overseas',group.name+' · '+country.name);
  }

  host.innerHTML=`<div class="source-summary">
   <p data-source-summary>全部同步渠道</p>
   <button type="button" data-open-sources>查看并选择来源</button>
   <details data-selected-portals hidden><summary>已选官网</summary><div class="location-links"></div></details>
  </div>
  <dialog class="source-directory" aria-labelledby="sourceDirectoryTitle">
   <div class="sectitle"><h2 id="sourceDirectoryTitle">公告来源</h2><button type="button" data-close-sources>关闭</button></div>
   <p class="muted" data-source-tally></p>
   <div class="source-filters">
    <input type="search" aria-label="搜索来源名称、地区或域名" placeholder="搜索来源、地区或域名">
    <select aria-label="来源区域"><option value="">全部地区</option><option value="domestic">国内</option><option value="overseas">海外</option><option value="international">国际平台</option></select>
   </div>
   <div class="source-directory-list" data-directory-list></div>
   <div class="source-directory-footer">
    <div><span data-source-selected aria-live="polite"></span><p class="progressmsg" data-source-feedback role="status"></p></div>
    <div class="source-directory-actions">
     <button type="button" data-source-clear>恢复全部渠道</button><button type="button" class="primary" data-source-apply>应用来源</button>
    </div>
   </div>
  </dialog>`;
  const dialog=host.querySelector('dialog');
  const list=dialog.querySelector('[data-directory-list]');
  const search=dialog.querySelector('input[type=search]');
  const region=dialog.querySelector('select');
  let channels=[],saved=new Set(),draft=new Set(), savedPortals=new Set(),draftPortals=new Set(),openedPortals=new Set();
  const selectedPortals=host.querySelector('[data-selected-portals]');
  const apply=dialog.querySelector('[data-source-apply]');
  const feedback=dialog.querySelector('[data-source-feedback]');

  function link(url){
   return '<a class="source-portal" target="_blank" rel="noopener" href="'+h(url)+'">打开官网</a>';
  }
  function showSelection(){
   const names=channels.filter(c=>saved.has(c.id)).map(c=>c.name);
   host.querySelector('[data-source-summary]').textContent=names.length?
     names.slice(0,2).join('、')+(names.length>2?' 等 '+names.length+' 个渠道':''):'全部同步渠道';
   const countText=draft.size?'已选 '+draft.size+' 个同步渠道':'显示全部同步渠道';
   dialog.querySelector('[data-source-selected]').textContent=countText+' · 已选 '+draftPortals.size+' 个官网';
   for(const [key,values] of [['source',draft],['portal',draftPortals]]){
    const all=list.querySelector('[data-'+key+'-all]');
    if(!all)continue;
    const visible=[...list.querySelectorAll('input[data-'+key+'-id]')];
    const count=visible.filter(input=>values.has(input.value)).length;
    all.checked=count===visible.length;
    all.indeterminate=count>0&&count<visible.length;
    for(const input of visible)input.checked=values.has(input.value);
   }
  }
  function paintSavedPortals(){
   const sites=[...savedPortals].map(url=>portals.get(url)).filter(Boolean);
   selectedPortals.hidden=!sites.length;
   selectedPortals.querySelector('summary').textContent='已选官网（'+sites.length+'）';
   selectedPortals.querySelector('.location-links').innerHTML=sites.map(site=>
    '<a class="source-portal" target="_blank" rel="noopener" href="'+h(site.url)+'">'+h(site.name)+'</a>').join('');
  }
  function render(){
   const query=search.value.trim().toLocaleLowerCase();
   const accepts=(item)=> (!region.value||item.market===region.value||item.market==='international'&&region.value==='overseas') &&
     (item.name+' '+(item.area||'')+' '+item.url).toLocaleLowerCase().includes(query);
   const active=channels.filter(accepts);
   const external=[...portals.values()].filter(accepts);
   const auto=active.map(item=>{
    const health=item.error?'最近同步失败':item.success?'最近同步成功':'等待首次同步';
    return '<div class="directory-row"><label><input type="checkbox" data-source-id value="'+h(item.id)+'"><span><strong>'+h(item.name)+'</strong>'+
      '<small>'+h((item.market==='domestic'?'国内':'海外')+' · 已收录 '+(item.cached||0)+' 条 · '+health)+'</small></span></label>'+link(item.url)+'</div>';
   }).join('');
   const official=external.map(item=>'<div class="directory-row"><label><input type="checkbox" data-portal-id value="'+h(item.url)+'"><span><strong>'+h(item.name)+'</strong><small>'+h(item.area)+' · 勾选后保存到已选官网</small></span></label>'+link(item.url)+'</div>').join('');
   list.innerHTML=(auto?'<section><div class="directory-group"><h3>自动同步渠道</h3><label><input type="checkbox" data-source-all>全选本组</label></div>'+auto+'</section>':'')+
     (official?'<section><div class="directory-group"><h3>官网入口</h3><label><input type="checkbox" data-portal-all>全选官网</label></div>'+official+'</section>':'')+(!auto&&!official?'<p class="emptyresult">没有匹配的来源</p>':'');
   showSelection();
  }
  const areas={central:'全国 中央',local:'全国 地方 各省','beijing-works':'北京 工程建设 市政',just:'江苏 镇江 高校',uk:'英国 UK 欧洲',ted:'欧盟 欧洲 EU',boamp:'法国 欧洲 BOAMP'};
  function update(items,ids,urls=[]){
   channels=items.map(c=>({...c,area:areas[c.id]||''}));
   saved=new Set(ids.filter(id=>channels.some(c=>c.id===id)));
   savedPortals=new Set(urls.filter(url=>portals.has(url)));
   paintSavedPortals();
   dialog.querySelector('[data-source-tally]').textContent=channels.length+' 个同步渠道和 '+portals.size+' 个官网入口都可勾选。渠道用于筛选和同步公告。官网保存到“已选官网”，可随时打开。';
   if(dialog.open)render();else showSelection();
  }
  function open(){
   if(dialog.open)return;
   draft=new Set(saved);openedPortals=new Set(savedPortals);draftPortals=new Set(openedPortals);region.value='';search.value='';feedback.textContent='';
   render();dialog.showModal();
  }
  host.querySelector('[data-open-sources]').onclick=open;
  dialog.querySelector('[data-close-sources]').onclick=()=>dialog.close();
  search.oninput=render;region.onchange=render;
  list.onchange=e=>{
   for(const [key,values] of [['source',draft],['portal',draftPortals]]){
    const control=e.target;
    const inputs=control.matches('[data-'+key+'-all]')?[...list.querySelectorAll('input[data-'+key+'-id]')]:
     control.matches('[data-'+key+'-id]')?[control]:[];
    for(const input of inputs){
     if(control.checked)values.add(input.value);else values.delete(input.value);
    }
   }
   showSelection();
  };
  dialog.querySelector('[data-source-clear]').onclick=()=>{draft.clear();showSelection();};
  apply.onclick=async()=>{
   apply.disabled=true;feedback.textContent='';
   const ids=[...draft];
   const add=[...draftPortals].filter(url=>!openedPortals.has(url));
   const remove=[...openedPortals].filter(url=>!draftPortals.has(url));
   try{
    const urls=await onApply(ids,{add,remove});
    saved=new Set(ids);savedPortals=new Set(urls);
    paintSavedPortals();showSelection();dialog.close();
   }catch(error){feedback.textContent=error.message;}
   finally{apply.disabled=false;}
  };
  return {open,update};
 }
 return {catalogControl,sourceDirectory};
})();