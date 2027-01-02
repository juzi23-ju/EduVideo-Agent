'use strict';
const $=id=>document.getElementById(id);
document.documentElement.classList.toggle('dark',localStorage['edu.theme']==='dark');
const kinds={image:'图片',video:'视频',animation:'动画'};
let items=[],tab='all',uploading=false,selected=null,draftToken=null,models=[];
function node(parent,tag,text='',cls=''){
 const el=document.createElement(tag);el.textContent=text;el.className=cls;parent.append(el);return el;
}
async function api(path,body){
 const data=body instanceof File?{method:'POST',body,headers:{'Content-Type':path.startsWith('studio/')?'video/mp4':body.type}}:
 body?{method:'POST',body:JSON.stringify(body),headers:{'Content-Type':'application/json'}}:{};
 const res=await fetch('/api/'+path,data);
 const result=await res.json();if(!res.ok)throw Error(result.detail||'请求失败');return result;
}
function title(item){return item.title||item.tags.slice(0,3).join(' · ')||kinds[item.kind]}
function preview(item){
 selected=item;$('editFields').hidden=true;$('detailStatus').textContent='';
 $('name').textContent=title(item);
 $('media').replaceChildren();
 const image=item.kind==='image';
 const el=node($('media'),image?'img':'video');
 el.src='/api/assets/file/'+item.id;
 if(!image){el.controls=true;el.playsInline=true;el.loop=true;el.muted=true;el.play().catch(()=>{})}
 $('info').textContent=[item.source,...item.tags].join(' · ');
 $('download').href=el.src;$('download').download=title(item)+(image?'.jpg':'.mp4');
 $('use').href='/?asset='+item.id;
 $('detail').showModal();
}
$('close').onclick=()=>$('detail').close();
$('detail').onclose=()=>{$('media').querySelector('video')?.pause();$('media').replaceChildren();selected=null};
$('editAsset').onclick=()=>{if(!selected)return;$('editName').value=title(selected);$('editTags').value=selected.tags.join('、');$('editFields').hidden=false};
$('cancelEdit').onclick=()=>$('editFields').hidden=true;
$('saveEdit').onclick=async()=>{if(!selected)return;const key=selected.id;$('saveEdit').disabled=true;
 try{const r=await api('assets/edit/'+key,{title:$('editName').value.trim(),tags:$('editTags').value.split(/[,，、\n]+/).map(x=>x.trim()).filter(Boolean)});
 await load();selected=r;$('name').textContent=title(r);$('info').textContent=[r.source,...r.tags].join(' · ');$('editFields').hidden=true;$('detailStatus').textContent='修改已保存';
 }catch(e){$('detailStatus').textContent=e.message}finally{$('saveEdit').disabled=false}};
$('deleteAsset').onclick=async()=>{if(!selected||!confirm('从素材库删除「'+title(selected)+'」？旧作品引用仍保留，不会清空历史文件。'))return;
 $('deleteAsset').disabled=true;try{await api('assets/delete/'+selected.id,{confirm:true});$('detail').close();await load();$('status').textContent='素材已删除（旧作品不受影响）'}
 catch(e){$('detailStatus').textContent=e.message}finally{$('deleteAsset').disabled=false}};

function render(){
 for(const b of document.querySelectorAll('[data-tab]')){
  b.classList.toggle('chosen',b.dataset.tab===tab);b.setAttribute('aria-pressed',b.dataset.tab===tab);
 }
 const q=$('search').value.trim().toLowerCase().split(/\s+/);
 const rows=items.filter(i=>{
  const text=[title(i),i.source,...i.tags].join(' ').toLowerCase();
  return (tab==='all'||tab===i.kind||(tab==='favorite'&&i.favorite))&&
   (!$('source').value||$('source').value===i.source)&&text.includes($('subject').value)&&q.every(v=>text.includes(v));
 });
 const sort=$('sort').value;
 rows.sort((a,b)=>(sort==='star'&&Number(b.favorite)-Number(a.favorite))||(sort==='old'?a.date-b.date:b.date-a.date));
 $('status').textContent=rows.length?'共 '+rows.length+' 份素材':'暂无匹配素材，可以上传、生成或调整筛选条件。';
 $('grid').replaceChildren();
 for(const i of rows){
  const card=node($('grid'),'article');
  const button=node(card,'button','','preview');button.onclick=()=>preview(i);
  const img=node(button,'img');img.src='/api/studio/thumb/'+i.id;img.loading='lazy';img.alt=title(i);
  node(button,'span',kinds[i.kind]+(i.kind==='image'?'':' · '+(i.end-i.start).toFixed(1)+' s'));
  const star=node(card,'button',i.favorite?'★':'☆','star');
  star.setAttribute('aria-pressed',i.favorite);star.title=i.favorite?'取消收藏':'收藏';
  star.onclick=async()=>{
   star.disabled=true;
   try{const r=await api('assets/star/'+i.id,{favorite:!i.favorite});i.favorite=r.favorite;render()}
   catch(e){star.disabled=false;$('status').textContent=e.message}
  };
  node(card,'b',title(i)).title=title(i);
  node(card,'small',i.source+'  ·  '+new Date(i.date*1000).toLocaleDateString('zh-CN')+'  ·  '+i.tags.slice(0,2).join(' / '));
 }
}
async function load(){
 items=await api('assets');
 $('source').replaceChildren(new Option('全部来源',''));
 for(const src of new Set(items.map(i=>i.source)))$('source').add(new Option(src,src));
 render();
}
for(const b of document.querySelectorAll('[data-tab]'))b.onclick=()=>{tab=b.dataset.tab;render()};
for(const id of ['subject','source','sort','search'])$(id).oninput=render;
function clearDraft(){draftToken=null;$('draft').hidden=true;$('draftImage').removeAttribute('src')}
function cloudPrice(){const model=models.find(x=>x.id===$('model').value);$('modelCost').textContent=model?'北京地域参考价 ¥'+model.price_cny.toFixed(2)+'/张，实际以百炼账单为准。每次生成／重抽都可能收费。':'未加载模型列表';$('cloudConsent').checked=false}
async function loadModels(){try{const r=await api('assets/models');models=r.models;$('model').replaceChildren(...models.map(m=>new Option(m.label+' · ¥'+m.price_cny.toFixed(2),m.id)));cloudPrice();if(!r.configured)$('message').textContent='请在服务端配置百炼 API Key'}catch(e){$('message').textContent=e.message}}
function openEditor(upload){
 uploading=upload;clearDraft();$('title').textContent=upload?'上传素材':'生成素材';
 $('message').textContent='';$('uploadFields').hidden=!upload;$('createFields').hidden=upload;
 $('kind').onchange();$('editor').showModal();
}
$('generate').onclick=()=>openEditor(false);$('upload').onclick=()=>openEditor(true);
$('cancel').onclick=()=>{$('editor').close();clearDraft()};
$('kind').onchange=()=>{
 const k=$('kind').value,local=k==='image'||k==='animation';
 clearDraft();$('examples').hidden=!local;$('localPrompt').hidden=k!=='comfy';$('cloudModel').hidden=k!=='bailian';
 $('submit').textContent=uploading?'上传并入库':local?'应用模板并保存':'生成预览';
 $('note').textContent=local?'固定模板按关键词选用下面四类主题，并非 AI 生图；行星运动不代表真实星历。':k==='comfy'?'本机 SDXL Turbo 使用英文绘图词，可先转换、编辑，再预览。首次启动可能需要两分钟。':'百炼支持直接中文生图；生成前需确认费用，系统预算不足时拒绝请求。';
 if(k==='bailian'&&!models.length)loadModels();else cloudPrice();
};
$('kind').onchange();$('model').onchange=()=>{clearDraft();cloudPrice()};
$('prompt').oninput=()=>{clearDraft();$('visual').value='';$('cloudConsent').checked=false};
$('visual').oninput=clearDraft;
$('translate').onclick=async()=>{try{const r=await api('assets/prompt',{prompt:$('prompt').value.trim()});$('visual').value=r.text;clearDraft();$('message').textContent='请确认英文绘图词，再点击生成预览'}catch(e){$('message').textContent=e.message}};
for(const label of ['太阳系八大行星','自由落体','二次函数','正弦函数']){
 const b=node($('examples'),'button',label);b.type='button';b.onclick=()=>{$('prompt').value=label;$('prompt').oninput()};
}
function busy(value){for(const id of ['submit','cancel','reroll','saveDraft','translate','kind','prompt','visual','model','cloudConsent'])$(id).disabled=value;$('editor').oncancel=value?ev=>ev.preventDefault():null}
async function added(r){tab='all';$('subject').value=$('search').value='';$('sort').value='new';await load();$('editor').close();clearDraft();$('status').textContent=r.reused?'已复用相同素材，无需重复入库':'已保存 '+(r.count||1)+' 份素材';const item=items.find(i=>i.id===r.item.id);if(item)preview(item)}
async function generate(vary=false){
 busy(true);$('message').textContent='处理中，请稍候…';
 try{
  let r;
  if(uploading){
   const f=$('file').files[0];if(!f)throw Error('请选择文件');
   const tags=$('tags').value;
   if(/\.mp4$/i.test(f.name)){
    const params=new URLSearchParams({kind:'asset',tags:tags||f.name.slice(0,-4)});
    const result=await api('studio/upload?'+params,f);r={item:result.shots[0],count:result.shots.length};
   }else{
    const params=new URLSearchParams({title:f.name.replace(/\.[^.]+$/,'').slice(0,100),tags});
    r=await api('assets/image?'+params,f);
   }
   await added(r);return;
  }
  const kind=$('kind').value,prompt=$('prompt').value.trim(),isAI=kind==='comfy'||kind==='bailian';
  if(!prompt)throw Error('请先输入素材需求');
  let body={prompt,kind,preview:isAI,vary:vary||!!draftToken};
  if(kind==='comfy'){body.visual=$('visual').value.trim();if(!body.visual){body.visual=(await api('assets/prompt',{prompt})).text;$('visual').value=body.visual}}
  if(kind==='bailian'){
    if(!$('cloudConsent').checked)throw Error('请先确认该次百炼生成及费用');
    body.model=$('model').value;body.confirm=true;$('cloudConsent').checked=false;
  }
  r=await api('assets/generate',body);
  if(isAI){draftToken=r.token;$('draftImage').src=r.image;$('draft').hidden=false;$('message').textContent='预览已完成，可重抽或确认入库';return}
  await added(r);
 }catch(error){$('message').textContent=error.message}
 finally{busy(false)}
}
$('form').onsubmit=e=>{e.preventDefault();generate()};
$('reroll').onclick=()=>generate(true);
$('saveDraft').onclick=async()=>{if(!draftToken)return;busy(true);try{await added(await api('assets/preview/save',{token:draftToken}))}catch(e){$('message').textContent=e.message}finally{busy(false)}};
load().then(()=>{
 const params=new URLSearchParams(location.search);
 if(params.has('prompt')){
  $('prompt').value=params.get('prompt').slice(0,400);
  $('kind').value=params.get('kind')==='animation'?'animation':'image';
  openEditor(false);history.replaceState(null,'','/assets');
 }
}).catch(e=>$('status').textContent=e.message);
