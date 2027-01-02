'use strict';
const $=id=>document.getElementById(id);
const paths={
 panel:'M3 4h18v16H3zM9 4v16',plus:'M12 5v14M5 12h14',film:'M3 5h18v14H3zM10 9l5 3-5 3z',
 folder:'M2 6V4h8l2 3h10v13H2z',search:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6',
 chart:'M4 19V9m8 10V4m8 15v-7',settings:'M12 3l3 2 4 1 1 4 2 2-2 3-1 4-4 1-3 2-3-2-4-1-1-4-2-3 2-2 1-4 4-1zM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
 flow:'M9 3h6v5H9zM3 16h6v5H3zM15 16h6v5h-6zM12 8v4M6 16v-4h12v4',
 magic:'M10 4l2.2 6L18 12l-5.8 2L10 20l-2-6-6-2 6-2zM19 2v6m-3-3h6',
 sliders:'M3 7h4m4 0h10M3 17h10m4 0h4M7 5h4v4H7zM13 15h4v4h-4z',
 arrow:'M12 20V4m-7 7 7-7 7 7',play:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M10 8l6 4-6 4z',
 curve:'M3 3v18h18M6 5q6 24 15 0',doc:'M5 3h10l4 4v14H5zM9 11h6m-6 4h5',
 cut:'M9 6a3 3 0 1 1-6 0 3 3 0 1 1 6 0M9 18a3 3 0 1 1-6 0 3 3 0 1 1 6 0M8 8l13 12M8 16L21 4',
 wide:'M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6',x:'M5 5l14 14M19 5L5 19'
};
for(const el of document.querySelectorAll('[data-icon]')){
 const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg'),path=document.createElementNS(ns,'path');
 for(const [k,v] of Object.entries({viewBox:'0 0 24 24',fill:'none',stroke:'currentColor','stroke-linecap':'round','stroke-linejoin':'round','stroke-width':1.7}))svg.setAttribute(k,v);
 path.setAttribute('d',paths[el.dataset.icon]);svg.append(path);el.prepend(svg);
}
function node(parent,tag,text='',cls=''){
 const el=document.createElement(tag);el.textContent=text;el.className=cls;parent.append(el);return el;
}
function btn(parent,label,fn,cls=''){
 const b=node(parent,'button',label,cls);b.type='button';b.onclick=()=>run(fn);return b;
}
async function api(path,data){
 const res=await fetch('/api/'+path,data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
 const body=await res.json();if(!res.ok)throw Error(body.detail||'请求失败');return body;
}
const names={classic:'经典深蓝',paper:'方格讲义',chalk:'黑板课堂',focus:'聚焦推导'};
const demos={circle:'圆的方程',physics:'速度与时间图像',series:'等比数列求和'};
const statusNames={queued:'等待执行',running:'正在执行',done:'已完成',failed:'执行失败',cancelled:'已取消',cancelling:'正在停止'};
const mobile=()=>matchMedia('(max-width:760px)').matches;
let semi=false,attachment=null,busy=false,job=null,review=null,jobs=[],events=[],view='flow',timer,epoch=0,shots=[],edit=null;
const active=()=>job&&['queued','running','cancelling'].includes(job.status);
function message(text,error=false){$('hint').textContent=text;$('hint').classList.toggle('error',error)}
function hint(){
 message(active()?'任务进行中，可打开完整链路查看进度':review?'可直接编辑，或输入「第三幕旁白改为：…」「换成黑板风格」':
 attachment?.asset?'素材将用于第一幕 · 请输入普通旁白，在线配音可能收费':
 attachment?.demo?'本地演示 · 无需密钥，缺少缓存时生成静音版':
 attachment?.video?'本地分析长停顿，保留原片':semi?'先确认脚本、分镜和风格，再出片 · 在线生成可能收费':'自动规划、编排并出片 · 在线生成与配音可能收费');
}
async function run(fn){
 if(busy)return;
 busy=true;$('send').disabled=true;
 try{hint();await fn()}catch(e){message(e.message,true)}
 finally{busy=false;$('send').disabled=!!active()||!!edit}
}
function mode(value){
 semi=value;$('auto').setAttribute('aria-pressed',!semi);$('semi').setAttribute('aria-pressed',semi);hint();
}
$('auto').onclick=()=>mode(false);$('semi').onclick=()=>mode(true);
$('collapse').onclick=()=>document.body.classList.add('collapsed');
$('expand').onclick=()=>document.body.classList.remove('collapsed');
if(mobile())$('collapse').click();
$('find').onclick=()=>{$('filter').hidden=!$('filter').hidden;$('filter').value='';historyList();$('filter').focus()};
$('filter').oninput=historyList;
function historyList(){
 $('history').replaceChildren();
 const ancestors=new Set(jobs.flatMap(j=>[j.parent,j.revision,j.retry_of]).filter(Boolean));
 for(const j of jobs.filter(j=>j.topic.includes($('filter').value))){
  if(ancestors.has(j.id)&&!$('filter').value&&j.id!==job?.id)continue;
  const b=btn($('history'),j.topic,()=>openJob(j.id),j.id===job?.id?'active':'');
  b.title=j.created_at+' · '+statusNames[j.status]+' · '+j.topic;
 }
 if(!$('history').childElementCount)node($('history'),'small','暂无创作记录');
}
function prefs(){
 for(const k of ['duration','audience','theme'])if(localStorage['edu.'+k])$(k).value=localStorage['edu.'+k];
 document.documentElement.classList.toggle('dark',$('theme').value==='dark');
}
prefs();
$('settings').onclick=()=>{$('options').returnValue='';$('options').showModal()};
$('options').onclose=()=>{
 for(const k of ['duration','audience','theme']){
  if($('options').returnValue==='save')localStorage['edu.'+k]=$(k).value;
  else $(k).value=$(k).defaultValue|| (k==='theme'?'light':'');
 }
 prefs();
};
function attach(item){
 attachment=item;$('attachment').replaceChildren();$('attachment').hidden=!item;
 if(item)btn($('attachment'),item.name+'   ×',()=>{attach(null);$('prompt').value='';$('prompt').placeholder='描述你的创作想法'});
 hint();graph();
}
$('sample').onclick=()=>$('samples').showModal();
$('dismiss').onclick=()=>$('samples').close();
for(const [id,name] of Object.entries(demos)){
 btn($('choices'),name,()=>{$('samples').close();attach({demo:id,name:'离线示例'});$('prompt').value=name;$('prompt').focus()});
}
$('math').onclick=()=>{attach(null);$('prompt').value='用两分钟给初中生讲清楚二次函数，用动画展示抛物线如何变化。';$('prompt').focus()};
function pick(accept){$('file').accept=accept;$('file').click()}
$('cut').onclick=()=>pick('.mp4');$('script').onclick=()=>pick('.txt,.md');$('attach').onclick=()=>pick('.txt,.md,.mp4');
$('file').onchange=()=>run(async()=>{
 const f=$('file').files[0];if(!f)return;$('file').value='';
 if(/\.mp4$/i.test(f.name)){
  if(f.size>250*1024*1024)throw Error('视频不能超过 250 MB');
  attach({video:f,name:f.name});$('prompt').value='分析并剪除长停顿';
 }else{
  if(f.size>24000)throw Error('讲稿最多 6000 字');
  const manuscript=await f.text();if(manuscript.length>6000)throw Error('讲稿最多 6000 字');
  attach({manuscript,name:f.name});$('prompt').value=f.name.replace(/\.[^.]+$/,'').slice(0,36);
 }
});
function reset(){
 if(edit?.url)URL.revokeObjectURL(edit.url);
 clearTimeout(timer);stopReplay();epoch++;job=review=edit=null;events=[];shots=[];
 document.body.classList.remove('chat');$('thread').replaceChildren();$('current').textContent='';
 $('prompt').value='';$('prompt').placeholder='描述你的创作想法，例如「用两分钟讲清楚自由落体」';
 $('aspect').value='16:9';$('send').disabled=false;$('attach').hidden=false;$('prompt').disabled=false;
 $('auto').disabled=$('semi').disabled=false;
 attach(null);historyList();graph();if(mobile())$('collapse').click();
}
$('create').onclick=()=>run(()=>{reset();$('prompt').focus()});
function chat(title){
 document.body.classList.add('chat');$('current').textContent=title;$('attach').hidden=true;
 $('thread').replaceChildren();node($('thread'),'div',title,'bubble');
 return node($('thread'),'div','','card');
}
function duration(text){
 const m=text.match(/(\d+|一|二|两|三|四|五)\s*(分钟|秒)/);
 if(!m)return +$('duration').value;
 const n=Number(m[1])||({一:1,二:2,两:2,三:3,四:4,五:5})[m[1]];
 return Math.min(300,Math.max(30,n*(m[2]==='分钟'?60:1)));
}
function style(text){
 return Object.keys(names).find(k=>text.includes(names[k].slice(0,2)))||(/讲义/.test(text)?'paper':/深蓝/.test(text)?'classic':'');
}
async function submit(data){
 const j=await api('jobs',data);
 jobs.unshift(j);await openJob(j.id);
}
async function send(){
 const text=$('prompt').value.trim();
 if(attachment?.video)return analyze(attachment.video);
 if(!text&&!attachment)throw Error('请输入创作需求');
 if(job?.status==='done')return revise(text);
 if(!attachment&&/(位置图|示意图|排列图|顺序图|插画|图片|动画素材)/.test(text)&&!/(视频|课程|讲解|分钟)/.test(text)){
  location.href='/assets?'+new URLSearchParams({prompt:text,kind:/动画/.test(text)?'animation':'image'});
  return;
 }
 const aspect=/竖屏/.test(text)?'9:16':/横屏/.test(text)?'16:9':$('aspect').value;
 const common={aspect,duration:duration(text),audience:$('audience').value,preferred_preset:style(text),director:true,draft:semi};
 if(attachment?.asset){
  if(!text)throw Error('请填写旁白');
  return submit({topic:attachment.name.slice(0,36),asset_id:attachment.asset,manuscript:text,match:true,
    aspect,render:!semi,confirmed:true,silent:false,preset:'classic'});
 }
 if(attachment?.demo){
  if(text!==demos[attachment.demo])throw Error('离线演示使用固定主题，移除示例即可自由创作');
  return submit({...common,demo:attachment.demo});
 }
 if(attachment?.manuscript!==undefined)return submit({topic:text,manuscript:attachment.manuscript,match:true,aspect,render:!semi,confirmed:true,silent:false,preset:style(text)||(aspect==='9:16'?'focus':'paper')});
 return submit({...common,topic:text});
}
$('composer').onsubmit=e=>{e.preventDefault();run(send)};
$('prompt').onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();$('composer').requestSubmit()}};
async function openJob(id){
 reset();
 const token=epoch;
 async function refresh(){
  if(token!==epoch)return;
  try{
   const [next,trace]=await Promise.all([api('jobs/'+id),api('jobs/'+id+'/trace')]);
   if(token!==epoch)return;
   job=next;
   events=trace.previous.flatMap(p=>[{name:'历史版本 · '+p.topic,id:p.id},...p.events]).concat(trace.events);
   jobs=jobs.map(j=>j.id===id?job:j);
   historyList();$('aspect').value=job.aspect;mode(!!job.draft);
   $('auto').disabled=$('semi').disabled=!!job.draft||!!active();
   $('prompt').disabled=$('send').disabled=!!active();
   $('prompt').placeholder=active()?'正在执行，请等待任务完成…':'继续修改，例如「换成黑板风格」或「改成竖屏」';
   if(job.status==='done'&&job.draft)await loadReview();
   if(token!==epoch)return;
   render();graph();
   if(active())timer=setTimeout(refresh,1700);
  }catch(e){
   if(token!==epoch)return;
   message(e.message+' · 点击历史记录重新加载',true);
   if(active())timer=setTimeout(refresh,4000);
  }
 }
 await refresh();
}
function player(parent,name){
 const video=node(parent,'video');video.src='/videos/'+encodeURIComponent(name);video.controls=true;video.playsInline=true;
 const a=node(parent,'a','下载视频 ↓');a.href=video.src;a.download=name;
}
function render(){
 const card=chat(job.topic);
 if(job.revision||job.parent||job.retry_of){
  const parent=jobs.find(j=>j.id===(job.parent||job.revision||job.retry_of));
  if(parent)btn(card,'← 上一版 · '+parent.topic.slice(0,30),()=>openJob(parent.id));
 }
 if(review){approval(card);return}
 const result=job.result;
 node(card,'h3',job.stage||statusNames[job.status]);
 if(active()){
  node(card,'p',events.slice(-3).map(e=>e.name).join('  →  ')||'正在提交任务');
  const row=node(card,'div','','row');
  btn(row,'查看完整链路',()=>drawer(true));
  if(job.status!=='cancelling')btn(row,'停止任务',()=>api('jobs/'+job.id+'/cancel',{confirm:true}));
 }else if(result?.video){
  player(card,result.video);
  node(card,'p',[names[result.preset],result.seconds+' 秒',result.voice==='fake'?'静音':'有声','复用 '+result.reused+' 幕'].join(' · '));
  btn(card,'编辑脚本与分镜',async()=>{await loadReview();mode(true);render();graph();$('stage').scrollTop=0});
 }else{
  node(card,'p',job.error||'任务已停止');
  if(job.status==='failed')btn(card,'重新执行',()=>{if(confirm('重试可能产生新的模型费用，继续吗？'))return submit({retry:job.id,confirmed:true})});
 }
}
const steps=['脚本确认','分镜编排','风格选择','出片确认'];
async function loadReview(){
 const id=job.id;
 const [board,saved]=await Promise.all([api('jobs/'+id+'/storyboard'),api('jobs/'+id+'/approval')]);
 if(job?.id!==id)return;
 const scenes=board.scenes.map((s,i)=>({...s,index:i}));
 if(scenes.some(s=>s.template==='narrative'))shots=await api('studio/shots?q=');
 if(job?.id!==id)return;
 review=saved||{scenes,step:0,preset:job.preset||'classic',voice:job.demo||job.local?'local':job.silent&&!job.imported?'silent':'online',log:[],aspect:job.aspect};
 $('aspect').value=review.aspect;hint();
}
let writes=Promise.resolve();
function save(){
 if(!review)return;
 const id=job.id,copy=structuredClone(review);
 writes=writes.catch(()=>{}).then(()=>api('jobs/'+id+'/approval',copy));
 writes.catch(()=>message('审批草稿保存失败，请检查连接',true));
 return writes;
}
function field(parent,obj,key,label,tag='textarea'){
 const input=node(parent,tag);input.value=obj[key]||'';input.setAttribute('aria-label',label);
 input.onchange=()=>{obj[key]=input.value;save()};
 input.oninput=()=>{obj[key]=input.value;clearTimeout(input.timer);input.timer=setTimeout(()=>{if(input.isConnected)save()},350)};
 return input;
}
function dropdown(parent,options,selected,fn){
 const list=node(parent,'select');
 for(const [value,title] of Object.entries(options))list.add(new Option(title,value));
 list.value=selected;list.onchange=()=>{fn(list.value);save()};return list;
}
function sceneEditor(card,s,i){
 const box=node(card,'div','','scene');
 const row=node(box,'div','','row');
 node(row,'b','第 '+(i+1)+' 幕');
 if(review.step===0){
  node(row,'span',s.title);
  for(const p of s.steps)field(box,p,'say','旁白');
  return;
 }
 for(const d of [-1,1]){
  const dest=i+d;
  if(review.scenes[dest])btn(row,d===1?'下移':'上移',()=>{
   const a=review.scenes;[a[i],a[dest]]=[a[dest],a[i]];save();render();
  });
 }
 node(row,'small',s.route+' · '+s.template);
 field(box,s,'title','分镜标题','input');
 for(const p of s.steps){
  node(box,'small',p.say);
  for(const k of ['latex','text'])if(k in p)field(box,p,k,k,'input');
 }
 if(s.template==='narrative'){
  const options={'':'不使用素材'};
  for(const shot of shots)options[shot.id]=(shot.title||shot.tags.join(' / '))+' · '+shot.id.slice(-6);
  if(s.shot&&!options[s.shot])options[s.shot]='原镜头';
  dropdown(box,options,s.shot||'',v=>{s.shot=v;render()});
  if(s.shot){
   const selected=shots.find(x=>x.id===s.shot);
   if(selected?.kind==='image')node(box,'img').src='/api/studio/thumb/'+encodeURIComponent(s.shot);
   else{
    const v=node(box,'video');v.src='/api/assets/file/'+encodeURIComponent(s.shot);v.controls=true;v.preload='metadata';
   }
  }
 }
}
function approval(card){
 const r=review;
 node(card,'h3',(r.step+1)+' / 4　'+steps[r.step]);
 if(r.step<2){
  node(card,'p',r.step?'调整标题、画面内容和镜头顺序。':'逐句修改旁白，确认后检查分镜。');
  const list=node(card,'div','','scenes');
  r.scenes.forEach((s,i)=>sceneEditor(list,s,i));
 }else if(r.step===2){
  node(card,'p','推荐使用'+names[job.preset]+' · 以下为配色示意');
  const grid=node(card,'div','','style');
  for(const [k,label] of Object.entries(names)){
   const b=btn(grid,label,()=>{r.preset=k;save();render()},k===r.preset?'selected':'');
   node(b,'span',r.scenes[0].title.slice(0,18));
  }
 }else{
  node(card,'p',r.scenes.length+' 幕 · '+names[r.preset]+' · '+r.aspect);
  dropdown(card,{local:'本地配音（缓存不足时静音）',silent:'静音预览',online:'在线配音（可能收费）'},r.voice,v=>r.voice=v);
 }
 const row=node(card,'div','','row');
 if(r.step)btn(row,'上一步',()=>advance(-1));
 if(r.step<3)btn(row,'剩余步骤自动完成',()=>finish(true));
 btn(row,r.step===3?'确认出片':'确认并继续 →',()=>r.step===3?finish(false):advance(1),'primary');
}
async function advance(d){
 if(d>0)review.log.push({at:Date.now()/1000,name:steps[review.step],status:'已确认'});
 review.step+=d;await save();render();graph();$('stage').scrollTop=0;
}
async function finish(skip){
 if(skip&&review.voice==='online'&&!confirm('自动完成剩余审批并使用在线配音，可能收费。继续吗？'))return;
 const r=review;
 r.log.push({at:Date.now()/1000,name:skip?'自动完成剩余步骤':'提交出片',status:'已确认'});
 await save();
 await submit({parent:job.id,confirmed:true,aspect:r.aspect,order:r.scenes.map(s=>s.index),preset:r.preset,
  fields:r.scenes.map(({title,steps,shot,kicker})=>({title,steps,shot,kicker})),local:r.voice==='local',silent:r.voice!=='online'});
}
$('aspect').onchange=()=>{if(review){review.aspect=$('aspect').value;save();render()}};
async function revise(text){
 const preset=style(text),aspect=text.includes('竖屏')?'9:16':text.includes('横屏')?'16:9':$('aspect').value;
 const match=text.match(/第([一二三四五六七八九十]|\d+)幕(?:的)?(旁白|标题|讲稿)?(?:修改为|改为|改成|换成)[：: ]*(.+)/);
 if(!match&&!preset&&!/[横竖]屏/.test(text)&&aspect===job.aspect){
  if(!confirm('将原稿与本次要求发送给在线导演重新编排，可能收费。继续吗？'))return;
  await writes;
  return submit({topic:'根据原稿修改：'+text,revision:job.id,use_approval:!!review,director:true,draft:semi,aspect,duration:job.duration,preferred_preset:review?.preset||job.preset});
 }
 if(!review)await loadReview();
 review.aspect=$('aspect').value=aspect;
 if(preset)review.preset=preset;
 if(match){
  const n=Number(match[1])||'零一二三四五六七八九十'.indexOf(match[1]);
  const scene=review.scenes[n-1];if(!scene)throw Error('找不到这一幕');
  if(match[2]==='标题')scene.title=match[3];else scene.steps[0].say=match[3];
  review.step=match[2]==='标题'?1:0;
 }else review.step=preset?2:3;
 $('prompt').value='';await save();render();graph();
 if(!semi)await finish(true);
}

const tools={plan_lesson:'教学规划',write_storyboard:'编写分镜',inspect_storyboard:'审核分镜',render_video:'渲染视频',evaluate_video:'质量评估',finish:'交付成品'};
let zoom=100,replay=null,limit=Infinity;
function scale(n){
 zoom=Math.min(180,Math.max(60,n));$('nodes').style.zoom=zoom+'%';$('scale').textContent=zoom+'%';
}
$('out').onclick=()=>scale(zoom-10);$('in').onclick=()=>scale(zoom+10);$('scale').onclick=()=>scale(100);
function stopReplay(){
 clearInterval(replay);replay=null;limit=Infinity;$('playback').textContent='回放';
}
$('playback').onclick=()=>{
 if(replay){stopReplay();graph();return}
 limit=1;$('playback').textContent='结束回放';graph();$('graph').scrollTop=0;
 replay=setInterval(()=>{
  if(++limit>=events.length+(review?.log.length||0)+(review?1:0))stopReplay();
  graph();$('graph').scrollTop=$('graph').scrollHeight;
 },750);
};
let drag;
$('graph').onpointerdown=e=>{
 if(e.target.closest('details')||e.pointerType==='touch')return;
 drag=[e.clientX,e.clientY,$('graph').scrollLeft,$('graph').scrollTop];
 $('graph').setPointerCapture(e.pointerId);
};
$('graph').onpointermove=e=>{
 if(drag)$('graph').scrollTo(drag[2]+drag[0]-e.clientX,drag[3]+drag[1]-e.clientY);
};
$('graph').onlostpointercapture=()=>drag=null;
function drawer(show){
 stopReplay();
 $('drawer').hidden=!show;$('trace').setAttribute('aria-expanded',show);graph();
}
$('trace').onclick=()=>drawer($('drawer').hidden);
$('close').onclick=()=>drawer(false);
$('wide').onclick=()=>$('drawer').classList.toggle('wide');
for(const b of document.querySelectorAll('[data-view]'))b.onclick=()=>{stopReplay();view=b.dataset.view;graph()};
function graph(){
 if($('drawer').hidden)return;
 const g=$('nodes'),expanded=[...g.querySelectorAll('details')].map(d=>d.open),top=$('graph').scrollTop;
 $('controls').hidden=view!=='flow';$('playback').disabled=active()||!events.length;
 g.replaceChildren();
 for(const b of document.querySelectorAll('[data-view]'))b.classList.toggle('active',view===b.dataset.view);
 let i=0;
 function item(label,data){
  const d=node(g,'details');d.open=expanded[i++]||false;
  node(d,'summary',label);node(d,'pre',typeof data==='string'?data:JSON.stringify(data,null,2));
 }
 if(!job&&!edit){
  if(view!=='flow'){node(g,'p','开始创作后显示实际记录。');return}
  node(g,'p','流程预览 · 尚未执行');
  const plan=attachment?.video?['分析原片','检测停顿',...(semi?['确认删除区间']:[]),'导出视频']:
   [attachment?.demo?'读取离线分镜':attachment?.manuscript?'拆分讲稿并匹配素材':'导演规划与分镜生成',...(semi?steps:[]),'配音与画面渲染','合成字幕与质量报告'];
  for(const name of plan)item(name,'等待提交任务');return;
 }
 if(view==='details'){
  item('任务参数',job||{duration:edit.duration,cuts:edit.cuts});
  if(job?.result)item('输出与质量',job.result);
  if(job?.billing)item('费用',job.billing);
  return;
 }
 const records=events.concat(review?.log||[]);
 if(review)records.push({name:steps[review.step],status:'等待审批'});
 for(const e of records.slice(0,limit)){
  if(view==='calls'&&!e.request_id&&!e.model)continue;
  const at=e.at?new Date(e.at*1000).toLocaleTimeString('zh-CN')+'　':'';
  const tool=job?.trace?.steps?.find(t=>t.at===e.at&&t.tool===e.name);
  const label=e.recovered?'已重试恢复':statusNames[e.status]||e.status||'';
  item(at+(tools[e.name]||e.name)+'  '+label+(e.seconds!=null?' · '+e.seconds+'s':''),tool||e);
  g.lastChild.dataset.state=e.recovered?'recovered':e.status||'recorded';
 }
 if(!i)node(g,'p','暂无调用记录');
 $('graph').scrollTop=top;
}
async function analyze(file){
 const card=chat(file.name);
 edit={};events=[{at:Date.now()/1000,name:'上传并分析原片'}];graph();
 node(card,'p','正在本地分析停顿…');
 const res=await fetch('/api/studio/upload?kind=edit&asr=false',{method:'POST',headers:{'Content-Type':'video/mp4'},body:file});
 const data=await res.json();
 if(!res.ok){reset();throw Error(data.detail)}
 edit=data;card.replaceChildren();
 events.push({at:Date.now()/1000,name:'停顿检测完成',cuts:data.cuts});graph();
 node(card,'h3','检测到 '+data.cuts.length+' 处可剪停顿');
 const video=node(card,'video');video.controls=true;edit.url=video.src=URL.createObjectURL(file);
 $('prompt').disabled=true;$('prompt').value='';$('prompt').placeholder='点击新建创作，开始下一个项目';
 attach(null);
 if(!data.cuts.length){node(card,'p','已保留原片。如需手动剪辑，请使用高级工作台。');node(card,'a','手动剪辑 ↗').href='/studio#edit';return}
 const checks=data.cuts.map(c=>{
  const row=node(card,'div','','row'),check=node(row,'input');check.type='checkbox';check.checked=true;check.style.width='auto';
  btn(row,c.start+' – '+c.end+' 秒 · 试听',()=>{video.currentTime=Math.max(0,c.start-.5);video.play()});return check;
 });
 async function generate(){
  const cuts=data.cuts.filter((_,i)=>checks[i].checked).map(({start,end})=>({start,end}));
  if(!cuts.length)throw Error('请选择要删除的片段');
  events.push({name:'导出精剪版',at:Date.now()/1000,cuts});graph();
  const result=await api('studio/'+data.id+'/export',{cuts,confirm:true});
  events.push({name:'导出完成',at:Date.now()/1000,...result});graph();
  URL.revokeObjectURL(video.src);card.replaceChildren();node(card,'h3','精剪完成 · '+result.seconds+' 秒');player(card,result.video);
 }
 btn(card,'确认并导出',generate,'primary');
 if(!semi)await generate();
}
$('auto').addEventListener('click',graph);$('semi').addEventListener('click',graph);
mode(false);
const selectedAsset=new URLSearchParams(location.search).get('asset');
if(selectedAsset)run(async()=>{
 const asset=(await api('assets')).find(a=>a.id===selectedAsset);
 if(!asset)throw Error('素材不存在，请重新选择');
 mode(true);attach({asset:asset.id,name:asset.title||asset.tags.slice(0,2).join(' · ')||'视频素材'});
 $('prompt').placeholder='在此输入旁白，按句拆分分镜，第一幕使用所选素材。';
 history.replaceState(null,'','/');
});
api('jobs').then(list=>{jobs=list;historyList()}).catch(e=>message(e.message,true));
