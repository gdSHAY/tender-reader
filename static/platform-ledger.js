'use strict';
(() => {
  const host=document.getElementById('platformLedger');
  if(!host)return;
  const styles=document.createElement('link');
  styles.rel='stylesheet';styles.href='/platform-ledger.css';document.head.append(styles);
  const h=value=>String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
  const opts=(values,selected)=>values.map(s=>'<option value="'+h(s)+'"'+(s===selected?' selected':'')+'>'+h(s)+'</option>').join('');
  const input=(name,label,value,attrs='')=>'<label>'+label+'<input name="'+name+'" value="'+h(value)+'" '+attrs+'></label>';
  const select=(name,label,values,choice)=>'<label>'+label+'<select name="'+name+'">'+opts(values,choice)+'</select></label>';
  const button=(label,verb,id='')=>'<button type="button" data-ledger-action="'+verb+'" data-id="'+h(id)+'">'+label+'</button>';
  let edition='', items=[], edited='', formOpen=false, ticket=0, busy=false, note='';
  let filter='在用', company='', term='';
  const base=()=>'/api/platform-ledger/'+edition;
  const drafts=window.editionFormDrafts(host,()=>edition+'/'+(edited||'new'));
  async function request(path,method='GET',body){
    const res=await fetch(path,body?{method,headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{method});
    const payload=await res.json();
    if(!res.ok){
      const msg=Array.isArray(payload.detail)?payload.detail.map(x=>x.msg.replace(/^Value error, /,'')).join('。'):payload.detail;
      throw Error(msg||'台账读取失败');
    }
    return payload;
  }
  function message(text){
    note=text;
    const target=host.querySelector('[data-ledger-status]');
    if(target)target.textContent=text;
  }
  function form(){
    const row=items.find(x=>x.id===edited)||{};
    return '<form data-ledger-form data-revision="'+h(row.revision||0)+'"><h3>'+(edited?'修订平台登记':'新增平台登记')+'</h3>'+
      input('supplier','投标主体',row.supplier,'required maxlength="180"')+input('platform','交易平台',row.platform,'required maxlength="180"')+
      input('url','平台网址',row.url,'type="url" maxlength="512" placeholder="https://"')+
      select('registration','注册状态',['已注册','申请中','未注册'],row.registration)+input('account','账号标识',row.account,'maxlength="100" autocomplete="off"')+
      select('cert','CA 类型',['未办理','单位证书','法定代表人证书','经办人证书','其他'],row.cert)+input('holder','证书持有人',row.holder,'maxlength="100"')+
      input('expiry','有效期至',row.expiry,'type="date"')+
      '<p>仅登记平台账号标识和证书信息。密码、PIN、私钥由持有人保管。</p><div class="ledger-actions"><button type="submit">保存登记</button>'+
      button('取消编辑','cancel')+'</div></form>';
  }
  function renderRows(){
    const list=host.querySelector('[data-ledger-list]');
    if(!list)return;
    const q=term.trim().toLowerCase();
    const selected=items.filter(row=>
      (!company||row.supplier===company)&&(!q||[row.platform,row.account,row.holder].join(' ').toLowerCase().includes(q))&&
      (filter==='已归档'?row.archived:!row.archived&&(filter==='在用'||row.status===filter)));
    list.innerHTML=selected.map(row=>{
      const days=row.days===null?'':row.days===0?'今天到期':row.days<0?'已过期 '+(-row.days)+' 天':'剩余 '+row.days+' 天';
      const link=row.url?'<a target="_blank" rel="noopener" href="'+h(row.url)+'">打开平台</a>':'';
      const ops=row.archived?button('恢复','restore',row.id):button('编辑','edit',row.id)+button('归档','archive',row.id);
      return '<article data-ledger-id="'+h(row.id)+'"><div><strong>'+h(row.platform)+'</strong><span class="ledger-badge" data-status="'+h(row.status)+'">'+h(row.status)+'</span></div>'+
        '<p>'+h([row.supplier,row.registration,row.account].filter(Boolean).join(' · '))+'</p><p>'+h([row.cert,row.holder,row.expiry,days].filter(Boolean).join(' · '))+'</p>'+
        '<div class="ledger-actions">'+link+ops+'</div></article>';
    }).join('')||'<p class="ledger-empty">当前条件下没有平台登记。</p>';
  }
  function draw(){
    const suppliers=[...new Set(items.map(x=>x.supplier))].sort((a,b)=>a.localeCompare(b,'zh-CN'));
    if(!suppliers.includes(company))company='';
    const count=status=>items.filter(x=>x.status===status).length;
    const actions=(label,status)=>'<button type="button" data-ledger-filter="'+status+'" aria-pressed="'+(filter===status)+'">'+label+' '+count(status)+'</button>';
    host.innerHTML='<div class="ledger-heading"><div><h2>交易平台与 CA 台账</h2><p>按投标主体跟踪平台注册和证书期限。到期提醒按北京时间提前 30 天显示。</p></div>'+
      '<div class="ledger-actions">'+button('新增登记','create')+button('刷新','refresh')+'<a href="'+base()+'/export" download>导出台账 Excel</a></div></div>'+
      '<p role="status" data-ledger-status>'+h(note)+'</p><div class="ledger-filters">'+actions('即将到期','即将到期')+actions('已过期','已过期')+actions('待核到期日','待核到期日')+'</div>'+
      '<div class="ledger-filters"><label>投标主体<select data-ledger-supplier><option value="">全部主体</option>'+opts(suppliers,company)+'</select></label>'+
      '<label>查看范围<select data-ledger-scope>'+opts(['在用','即将到期','已过期','待核到期日','已归档'],filter)+'</select></label>'+
      '<label>查找登记<input type="search" data-ledger-search value="'+h(term)+'" placeholder="平台、账号或持有人"></label></div>'+
      (formOpen?form():'')+'<div data-ledger-list></div>';
    drafts.mount();renderRows();
  }
  async function load(){
    const id=++ticket;
    try{
      const result=await request(base());
      if(id!==ticket)return;
      items=result.items;
      if(edited&&!items.some(x=>x.id===edited && !x.archived)){edited='';formOpen=false;}
      draw();
    }catch(e){
      if(id!==ticket)return;
      if(!host.querySelector('[data-ledger-status]'))host.innerHTML='<h2>交易平台与 CA 台账</h2><p role="status" data-ledger-status></p>'+button('重试','refresh');
      message(e.message);
    }
  }
  host.addEventListener('input',e=>{
    if(e.target.matches('[data-ledger-search]')){term=e.target.value;renderRows();}
  });
  function filterRows(next){
    filter=next;host.querySelector('[data-ledger-scope]').value=next;
    host.querySelectorAll('[data-ledger-filter]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.ledgerFilter===next)));
    renderRows();
  }
  host.addEventListener('change',e=>{
    if(e.target.matches('[data-ledger-scope]'))filterRows(e.target.value);
    if(e.target.matches('[data-ledger-supplier]')){company=e.target.value;renderRows();}
  });
  host.addEventListener('click',async e=>{
    const b=e.target.closest('button');if(!b||busy)return;
    if(b.dataset.ledgerFilter){filterRows(b.dataset.ledgerFilter);return;}
    const verb=b.dataset.ledgerAction;
    if(!verb)return;
    if(verb==='refresh'){await load();return;}
    if(verb==='create'||verb==='edit'){
      edited=b.dataset.id;formOpen=true;note='';draw();
      host.querySelector('[name=supplier]').focus();return;
    }
    if(verb==='cancel'){const f=host.querySelector('form');if(f)drafts.commit(f);edited='';formOpen=false;note='';draw();return;}
    if(verb==='archive'||verb==='restore'){
      const row=items.find(x=>x.id===b.dataset.id);
      const stamp=ticket;busy=true;
      try{
        await request(base()+'/'+row.id+'/archive','PUT',{revision:row.revision,archived:verb==='archive'});
        if(stamp!==ticket)return;
        if(edited===row.id){const f=host.querySelector('form');if(f)drafts.commit(f);edited='';formOpen=false;}
        note=verb==='archive'?'登记已归档，可在已归档范围中恢复。':'登记已恢复。';await load();
      }catch(error){if(stamp===ticket)message(error.message);}finally{busy=false;}
    }
  });
  host.addEventListener('draftrebase',e=>{e.target.dataset.revision=e.detail.fresh.dataset.revision;});
  host.addEventListener('submit',async e=>{
    if(!e.target.matches('[data-ledger-form]'))return;e.preventDefault();if(busy)return;
    const fields=Object.fromEntries(new FormData(e.target));fields.expiry=fields.expiry||null;
    const row=items.find(x=>x.id===edited);
    // Keep the revision the editor actually opened, including forms restored after another tab changed the record.
    if(row)fields.revision=Number(e.target.dataset.revision);
    const stamp=ticket;busy=true;
    try{
      await request(base()+(row?'/'+row.id:''),row?'PUT':'POST',fields);
      if(stamp!==ticket)return;
      drafts.commit(e.target);edited='';formOpen=false;note='平台登记已保存。';await load();
    }catch(error){if(stamp===ticket)message(error.message);}finally{busy=false;}
  });
  function enter(s){
    if(!s||s.edition===edition)return;
    edition=s.edition;items=[];edited='';formOpen=false;company=term=note='';filter='在用';load();
  }
  window.addEventListener('editionchange',e=>enter(e.detail));
  enter(window.tenderEdition?.state());
})();