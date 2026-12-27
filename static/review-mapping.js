'use strict';
let mappingPreview=null, sheetMappings={}, pairOptions=null;
const columnName=n=>{let result='';while(n>0){n--;result=String.fromCharCode(65+n%26)+result;n=Math.floor(n/26);}return result;};
function clearMapping(){
 mappingPreview=null;sheetMappings={};$('mapping').hidden=true;$('mappingState').textContent='';
}
function drawColumns(){
 if(!mappingPreview)return;
 const sheet=mappingPreview.sheets[Number($('mapSheet').value)];
 const header=Number($('mapHeader').value);
 const row=sheet.rows[header-1]||[];
 const saved=sheetMappings[sheet.name];
 $('columns').innerHTML=Object.entries(mappingPreview.aliases).map(([field,names])=>{
  const initial=saved?.header===header?saved.columns[field]:row.findIndex(v=>names.includes(v.trim()))+1;
  return '<label>'+escape(field)+'<select data-field="'+escape(field)+'"><option value="">忽略</option>'+row.map((v,i)=>'<option value="'+(i+1)+'" '+(initial===i+1?'selected':'')+'>'+columnName(i+1)+' · '+escape(v||'空')+'</option>').join('')+'</select></label>';
 }).join('');
 $('sampleRow').textContent='下一行预览：'+(sheet.rows[header]||[]).map((v,i)=>v?columnName(i+1)+' '+v:'').filter(Boolean).join(' / ');
}
function chooseSheet(){
 const sheet=mappingPreview.sheets[Number($('mapSheet').value)];
 const auto=sheet.rows.findIndex(row=>Object.values(mappingPreview.aliases).filter(names=>row.some(v=>names.includes(v.trim()))).length>=4);
 $('mapHeader').value=sheetMappings[sheet.name]?.header||(auto<0?1:auto+1);
 drawColumns();
}
$('previewFile').onclick=task(async()=>{
 const f=$('file').files[0];if(!f||!f.name.toLowerCase().endsWith('.xlsx'))throw Error('先选择一份 XLSX 清单。');
 const data=new FormData();data.append('file',f);
 mappingPreview=await fetchResult(path()+'/preview',{method:'POST',body:data});
 $('mapping').hidden=false;
 $('mapSheet').innerHTML=mappingPreview.sheets.map((s,i)=>'<option value="'+i+'">'+escape(s.name)+'</option>').join('');
 chooseSheet();message('可以更改表头行和列，再选择“采用本表映射”。');
});
$('mapSheet').onchange=chooseSheet;$('mapHeader').onchange=drawColumns;
$('applyMapping').onclick=task(async()=>{
 const name=mappingPreview.sheets[Number($('mapSheet').value)].name;
 const columns=Object.fromEntries(Array.from($('columns').querySelectorAll('select')).filter(s=>s.value).map(s=>[s.dataset.field,Number(s.value)]));
 if(!['编码','名称','单位','工程量'].every(k=>columns[k]))throw Error('请映射编码、名称、单位和工程量。');
 if(new Set(Object.values(columns)).size!==Object.keys(columns).length)throw Error('同一列不能分配两次。');
 sheetMappings[name]={header:Number($('mapHeader').value),columns};
 $('mappingState').textContent='已采用映射：'+Object.keys(sheetMappings).join('、');message('列映射已准备好，可以导入。');
});
$('file').addEventListener('change',clearMapping);
$('slot').addEventListener('change',()=>{clearMapping();$('previewFile').hidden=!['招标清单','报价清单'].includes($('slot').value);});
function updatePairs(){
 pairOptions=null;
 const visible=tab==='15'&&['招标清单','报价清单'].every(s=>project.files.some(f=>f.slot===s));
 $('pairing').hidden=!visible;$('pairing').open=false;
 if(!visible)return;
 const current=role=>project.files.filter(f=>f.slot===role).at(-1).id;
 const pairs=(project.pairs||[]).filter(p=>p.base_file===current('招标清单')&&p.offer_file===current('报价清单'));
 $('pairList').innerHTML=pairs.map(p=>'<p>'+escape(p.base.sheet+'!'+p.base.row+' ↔ '+p.offer.sheet+'!'+p.offer.row+' · '+p.owner)+' <button data-undo="'+p.id+'">撤销</button></p>').join('');
}
$('pairing').addEventListener('toggle',async()=>{if(!$('pairing').open||pairOptions)return;
 try{const before=project.id;const opts=await fetchResult(path()+'/pair-options');if(project.id!==before||!$('pairing').open)return;
 pairOptions=opts;for(const side of ['base','offer']){$('pair'+side).innerHTML=opts[side].map((row,i)=>'<option value="'+i+'">'+escape(row.sheet+'!'+row.row+' · '+row.label)+'</option>').join('');}}
 catch(e){message(e.message,true);}
});
$('pairForm').onsubmit=task(async()=>{if(!pairOptions)throw Error('请等待可配对行加载。');const payload={version:project.version,owner:$('pairOwner').value};
 for(const side of ['base','offer']){const r=pairOptions[side][Number($('pair'+side).value)];if(!r)throw Error('请分别选择两侧的行。');payload[side]={sheet:r.sheet,row:r.row};}
 project=await post(path()+'/pairs',payload);await render();message('已保存人工配对，并重新核查字段差异。');});
$('pairList').onclick=task(async e=>{const id=e.target.dataset.undo;if(!id)return;project=await fetchResult(path()+'/pairs/'+id+'?version='+project.version,{method:'DELETE'});await render();message('已撤销配对。');});
