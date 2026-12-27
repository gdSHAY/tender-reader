'use strict';
// Reuse the actual form so pending files, dynamically added rows and text survive tab changes.
window.editionFormDrafts = function editionFormDrafts(root, keyFor) {
  const drafts = new Map();
  const forms = new WeakMap();
  const signature = form => JSON.stringify([...new FormData(form)].filter(([,v])=>typeof v==='string'));

  function mark(element) {
    const form = element.closest('form');
    const key = forms.get(form);
    if (key) drafts.set(key.id,{form,base:key.base});
  }
  root.addEventListener('input',e=>mark(e.target));
  root.addEventListener('change',e=>mark(e.target));
  function commit(form) {
    const key=forms.get(form);
    if (key) drafts.delete(key.id);
  }
  function mount() {
    root.querySelectorAll('form').forEach(fresh=>{
      const id=keyFor(fresh);
      if (!id) return;
      const base=signature(fresh);
      forms.set(fresh,{id,base});
      const draft=drafts.get(id);
      if (!draft || fresh===draft.form) return;
      const old=draft.form;
      old.querySelector('[data-draft-conflict]')?.remove();
      fresh.replaceWith(old);
      forms.set(old,{id,base:draft.base});
      const details=old.closest('details');
      if(details) details.open=true;
      if(base===draft.base)return;
      const box=document.createElement('div');
      box.dataset.draftConflict='';box.className='draft-conflict';box.setAttribute('role','status');
      const note=document.createElement('span');
      note.textContent='保存的资料已更新。请选择保留本次编辑或载入已保存内容。';
      const keep=document.createElement('button'),reload=document.createElement('button');
      keep.type=reload.type='button';keep.textContent='保留本次编辑';reload.textContent='载入已保存内容';
      keep.onclick=()=>{draft.base=base;forms.set(old,{id,base});old.dispatchEvent(new CustomEvent('draftrebase',{bubbles:true,detail:{fresh}}));box.remove();};
      reload.onclick=()=>{drafts.delete(id);old.replaceWith(fresh);};
      box.append(note,keep,reload);old.prepend(box);
    });
  }
  root.addEventListener('submit',e=>{
    const conflict=e.target.querySelector('[data-draft-conflict]');
    if (!conflict)return;
    e.preventDefault();e.stopImmediatePropagation();conflict.querySelector('button').focus();
  },true);
  window.addEventListener('beforeunload',e=>{
    if(drafts.size){e.preventDefault();e.returnValue='';}
  });
  return {mount,mark,commit};
};
