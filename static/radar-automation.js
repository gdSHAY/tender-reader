'use strict';
(() => {
 const panel=document.getElementById('radarAutomation');
 if(!panel)return;
 const edition=window.tenderEdition?.state().edition || 'engineering';
 const api='/api/radar/automation/'+edition;
 panel.innerHTML=`<details><summary>定时同步与群通知</summary>
 <form data-auto="schedule" class="radar-auto-form">
  <label><input type="checkbox" name="enabled"> 定时同步公开公告</label>
  <label>间隔（分钟）<input type="number" name="minutes" min="5" max="1440" step="1" required></label>
  <small>两个版本共用。工作台服务运行期间生效。</small><button type="submit">保存同步计划</button>
  <p data-sync-status></p>
 </form><form data-auto="channel" class="radar-auto-form">
  <label><input type="checkbox" name="enabled"> 推送本版新命中的订阅公告</label>
  <label>群机器人地址<input type="password" name="webhook" maxlength="400" autocomplete="new-password" placeholder="企业微信 / 钉钉 / 飞书"></label>
  <label>签名密钥（选填）<input type="password" name="signing_key" maxlength="300" autocomplete="new-password"></label>
  <small>只发送新收录公告的标题和官方链接。已保存的地址留空即可沿用；凭据由当前 Windows 账户加密。</small>
  <button type="submit">保存群通知</button><button type="button" data-clear>清除机器人</button>
  <p data-channel-status></p>
 </form><p role="status" aria-live="polite" data-auto-feedback></p></details>`;
 const details=panel.querySelector('details');
 const schedule=panel.querySelector('[data-auto=schedule]');
 const channel=panel.querySelector('[data-auto=channel]');
 const feedback=panel.querySelector('[data-auto-feedback]');
 let current=null,saving=false;
 const date=epoch=>new Date(epoch*1000).toLocaleString('zh-CN',{hour12:false,timeZone:'Asia/Shanghai'});
 async function call(path,options){
  const response=await fetch(api+path,options);
  if(!response.ok){
   let detail;try{detail=(await response.json()).detail;}catch{}
   throw Error(typeof detail==='string'?detail:'设置未保存，请核对后重试。');
  }
  return response.json();
 }
 function draw(value,fields){
  if(fields){
   current=value;
   schedule.elements.enabled.checked=Boolean(value.schedule.enabled);
   schedule.elements.minutes.value=value.schedule.minutes;
   channel.elements.enabled.checked=Boolean(value.channel.enabled);
   channel.elements.webhook.value=channel.elements.signing_key.value='';
   channel.querySelector('[data-clear]').disabled=!value.channel.configured;
  }
  const a=value.schedule,c=value.channel;
  panel.querySelector('[data-sync-status]').textContent=a.status+(a.enabled&&a.next_run?' · 下次 '+date(a.next_run)+'（北京时间）':'');
  panel.querySelector('[data-channel-status]').textContent=(c.configured?c.brand+' · ':'')+c.status+(c.pending?' · 待发送 '+c.pending+' 条':'');
 }
 async function load(fields){
  try{const value=await call('');if(!saving)draw(value,fields);}catch(error){feedback.textContent=error.message;}
 }
 async function save(which,clear=false){
  if(!current||saving)return;
  const payload=which==='schedule'?
   {enabled:schedule.elements.enabled.checked,minutes:Number(schedule.elements.minutes.value),revision:current.schedule.revision}:
   {enabled:clear?false:channel.elements.enabled.checked,webhook:clear?'':channel.elements.webhook.value,
    signing_key:clear?'':channel.elements.signing_key.value,clear,revision:current.channel.revision};
  saving=true;feedback.textContent='正在保存…';
  try{
   const value=await call('/'+which,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
   draw(value,true);feedback.textContent='已保存。';
  }catch(error){feedback.textContent=error.message;if(error.message.includes('刷新')){current=null;await loadLater();}}
  finally{saving=false;}
 }
 async function loadLater(){
  try{draw(await call(''),true);}catch{}
 }
 details.addEventListener('toggle',()=>{if(details.open)load(true);});
 schedule.onsubmit=e=>{e.preventDefault();save('schedule');};
 channel.onsubmit=e=>{e.preventDefault();save('channel');};
 channel.querySelector('[data-clear]').onclick=()=>save('channel',true);
 setInterval(()=>{if(details.open&&!panel.closest('[hidden]')&&!document.hidden&&!saving)load(false);},30000);
})();
