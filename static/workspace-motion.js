'use strict';
(() => {
 const engine = window.gsap;
 const reduce = window.matchMedia('(prefers-reduced-motion: reduce)');
 function active(){return Boolean(engine) && !reduce.matches;}
 reduce.addEventListener('change',event=>{
  if(!event.matches || !engine)return;
  const controls=document.querySelectorAll('main *, dialog, .lens, button');
  engine.getTweensOf(controls).forEach(tween=>{tween.progress(1);tween.kill();});
 });
 function enter(page){
  if(!active())return;
  engine.fromTo(page,{opacity:.72,y:5},{opacity:1,y:0,duration:.25,ease:'power2.out',clearProps:'transform,opacity',overwrite:true});
 }
 function rows(container){
  if(!active())return;
  const topRows=[...container.children].slice(0,5);
  engine.fromTo(topRows,{opacity:.62,y:3},{opacity:1,y:0,duration:.21,stagger:.017,ease:'power2.out',clearProps:'transform,opacity',overwrite:true});
 }
 function open(dialog){
  if(!active())return;
  const mobile=matchMedia('(max-width:740px)').matches;
  const timeline=engine.timeline({defaults:{ease:'power3.out',overwrite:'auto'}});
  timeline.fromTo(dialog,{x:mobile?0:20,y:mobile?30:0,opacity:.72},{x:0,y:0,opacity:1,duration:.26,clearProps:'transform,opacity'});
 }
 const navBars=[...document.querySelectorAll('.rail,.bottomnav')];
 const navPositions=new WeakMap();
 function navigation(animate=true) {
  for(const bar of navBars){
   const pill=bar.querySelector('.nav-pill');
   const link=bar.querySelector('[aria-current="page"]');
   if(!pill)continue;
   if(!link||!link.offsetWidth){
    if(active())engine.killTweensOf(pill);
    pill.style.opacity='0';
    navPositions.delete(pill);
    continue;
   }
   const x=link.offsetLeft,width=link.offsetWidth;
   const previous=navPositions.get(pill);
   if(animate&&previous?.x===x&&previous?.width===width)continue;
   navPositions.set(pill,{x,width});
   if(active()&&animate&&previous){
    engine.to(pill,{x,width,duration:.38,ease:'power3.out',overwrite:true});
   }else if(engine){
    engine.killTweensOf(pill);
    engine.set(pill,{x,width});
   }else{
    pill.style.transform='translateX('+x+'px)';
    pill.style.width=width+'px';
   }
   pill.style.opacity='1';
  }
 }
 if(navBars.length&&window.ResizeObserver){
  const observer=new ResizeObserver(()=>navigation());
  navBars.forEach(bar=>{observer.observe(bar);bar.querySelectorAll('[data-dest]').forEach(link=>observer.observe(link));});
 }
 reduce.addEventListener('change',()=>navigation(false));
 document.addEventListener('pointerdown',event=>{
  const control=event.target.closest('.lens:not(nav),button:not(.opp-main,.orbit-choice,.sourceitem),a.button');
  if(!control||control.disabled||!active())return;
  engine.to(control,{scale:.975,duration:.09,overwrite:'auto'});
  function release(){
   window.removeEventListener('pointerup',release);window.removeEventListener('pointercancel',release);window.removeEventListener('blur',release);
   if(!active()){engine.set(control,{clearProps:'scale'});return;}
   engine.to(control,{scale:1,duration:.24,ease:'back.out(1.15)',clearProps:'scale',overwrite:'auto'});
  }
  window.addEventListener('pointerup',release);window.addEventListener('pointercancel',release);window.addEventListener('blur',release);
 });
 window.workspaceMotion={enter,rows,open,navigation};
})();

// Generate a small displacement map for the rim of each glass control.
// A neutral center keeps the text behind the lens readable.
(() => {
 if (!window.ResizeObserver || !window.CSS?.supports('backdrop-filter','url(#lens)') ||
     !/(Chrome|Chromium|Edg)\//.test(navigator.userAgent)) return;
 const svgNS='http://www.w3.org/2000/svg';
 const svg=document.createElementNS(svgNS,'svg');
 svg.setAttribute('aria-hidden','true');
 svg.style.cssText='position:fixed;width:0;height:0;pointer-events:none';
 document.body.prepend(svg);
 const defs=document.createElementNS(svgNS,'defs');
 svg.append(defs);
 let nextId=0;
 const sizes=new WeakMap();
 function drawMap(width,height){
  const canvas=document.createElement('canvas');
  canvas.width=width;canvas.height=height;
  const ctx=canvas.getContext('2d');
  const pixels=ctx.createImageData(width,height);
  const radius=height/2;
  for(let y=0;y<height;y++)for(let x=0;x<width;x++){
   const cx=Math.max(radius,Math.min(width-radius,x+.5));
   const dx=x+.5-cx,dy=y+.5-radius;
   const dist=Math.hypot(dx,dy);
   const depth=radius-dist;
   const rim=depth>0&&depth<7?Math.sin(Math.PI*depth/7):0;
   const index=(y*width+x)*4;
   pixels.data[index]=128+Math.round(120*rim*dx/(dist||1));
   pixels.data[index+1]=128+Math.round(120*rim*dy/(dist||1));
   pixels.data[index+2]=128;pixels.data[index+3]=255;
  }
  ctx.putImageData(pixels,0,0);
  return canvas.toDataURL();
 }
 const observer=new ResizeObserver(entries=>{
  for(const {target} of entries){
   const w=target.offsetWidth,h=target.offsetHeight;
   if(!w||!h||sizes.get(target)===w+'x'+h)continue;
   sizes.set(target,w+'x'+h);
   const id=target.dataset.glassId || ('workspace-glass-'+(++nextId));
   target.dataset.glassId=id;
   let filter=document.getElementById(id);
   if(!filter){
    filter=document.createElementNS(svgNS,'filter');
    filter.id=id;
    for(const [key,value] of Object.entries({x:'0%',y:'0%',width:'100%',height:'100%','color-interpolation-filters':'sRGB'}))filter.setAttribute(key,value);
    const map=document.createElementNS(svgNS,'feImage');
    map.setAttribute('result','rim');map.setAttribute('preserveAspectRatio','none');
    const bend=document.createElementNS(svgNS,'feDisplacementMap');
    for(const [key,value] of Object.entries({in:'SourceGraphic',in2:'rim',scale:'10',xChannelSelector:'R',yChannelSelector:'G'}))bend.setAttribute(key,value);
    filter.append(map,bend);defs.append(filter);
   }
   filter.firstElementChild.setAttribute('href',drawMap(w,h));
   target.style.setProperty('--rim-filter','url(#'+id+')');
   target.classList.add('lens-refract');
  }
 });
 document.querySelectorAll('.lens').forEach(node=>observer.observe(node));
})();
