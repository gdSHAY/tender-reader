'use strict';
(() => {
 const params=new URLSearchParams(location.search), fragment=new URLSearchParams(location.hash.slice(1));
 const cid=params.get('case'),fid=params.get('file'),edition=params.get('edition')==='general'?'general':'engineering';
 const $=id=>document.getElementById(id);
 const targetPage=Number(fragment.get('page'))||1, quote=fragment.get('quote')||'';
 let current=targetPage,ticket=0;
 if(![cid,fid].every(id=>/^[a-f0-9]{32}$/.test(id||''))){$('state').textContent='原件链接不完整，请从项目重新打开。';return;}
 $('back').href='/review.html?edition='+edition+'#review/'+cid;
 async function load(){
  const seq=++ticket,base='/api/evidence/'+cid+'/'+fid+'/'+current;
  $('state').textContent='正在读取原件…';$('marks').replaceChildren();$('sheet').removeAttribute('src');$('lines').replaceChildren();
  try{
   const res=await fetch(base);if(!res.ok)throw Error('未找到该标段原件或页码。');
   const p=await res.json();if(seq!==ticket)return;
   $('name').textContent=p.name+' · v'+p.version;$('counter').textContent=current+' / '+p.pages;
   $('prev').disabled=current<=1;$('next').disabled=current>=p.pages;
   $('original').href='/api/review/cases/'+cid+'/files/'+fid+'#page='+current;
   $('sheet').src=base+'/image';
   let matches=0;
   for(const line of p.lines){
    const row=document.createElement('p');
    const hit=quote && current===targetPage && (line.text.includes(quote)||quote.includes(line.text));
    if(hit){
     const tag=document.createElement('mark');tag.textContent=line.text;row.append(tag);matches++;
     if(line.bbox && p.width>0 && p.height>0){
      const [x,y,x2,y2]=line.bbox,mark=document.createElement('i');
      mark.style.left=100*x/p.width+'%';mark.style.top=100*y/p.height+'%';mark.style.width=100*(x2-x)/p.width+'%';mark.style.height=100*(y2-y)/p.height+'%';$('marks').append(mark);
     }
    }else row.textContent=line.text;
    $('lines').append(row);
   }
   $('state').textContent=matches?'已标出原文所在位置，共 '+matches+' 处。':current===targetPage&&quote?'该页没有匹配到引用文字，请核对原 PDF。':'物理页 '+current+' · '+p.method;
  }catch(e){if(seq===ticket)$('state').textContent=e.message;}
 }
 $('sheet').onerror=()=>{$('state').textContent='本页图像加载失败，可打开原 PDF 核对。';};
 $('prev').onclick=()=>{current--;load();};$('next').onclick=()=>{current++;load();};load();
})();