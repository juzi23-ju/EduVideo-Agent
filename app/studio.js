async function requestJSON(url,options){
  const res=await fetch(url,options);
  const data=await res.json();
  if(!res.ok) throw Error(typeof data.detail==='string'?data.detail:'请检查输入');
  return data;
}
function action(button,msg,fn){
  byId(button).onclick=async()=>{
    byId(button).disabled=true;
    byId(msg).textContent='处理中…';
    try{await fn()}catch(err){byId(msg).textContent=err.message}
    finally{byId(button).disabled=false}
  };
}
const getShots=q=>requestJSON('/api/studio/shots?q='+encodeURIComponent(q));
for(const btn of document.querySelectorAll('#modeBar button')){
  btn.onclick=()=>{
    const tab=btn.dataset.pane;
    for(const el of document.querySelectorAll('#modeBar button'))el.classList.toggle('secondary',el!==btn);
    for(const id of ['script','assets','edit','stats'])byId(id+'Panel').hidden=id!==tab;
    byId('create').hidden=byId('directorPanel').hidden=tab!=='lesson';
    byId('presetPanel').hidden=!['lesson','script'].includes(tab);
    for(const radio of document.querySelectorAll('input[name=preset]'))radio.disabled=tab==='lesson'&&byId('director').checked;
    document.querySelector('.styles').style.opacity=tab==='lesson'&&byId('director').checked?'.48':'1';
    if(tab==='stats')byId('reloadMetrics').click();
    if(tab==='assets')showShots().catch(e=>byId('assetMsg').textContent=e.message);
  };
}
byId('exampleScript').onclick=()=>{
  byId('scriptTitle').value='自由落体与位移';
  byId('scriptText').value='【提问】小球从静止释放，两秒后下落多远？\n【关键条件】忽略空气阻力，取重力加速度为每秒平方十米。\n【公式】s=\\frac{1}{2}gt^2｜位移等于二分之一乘以重力加速度，再乘以时间的平方。\n【总结】代入两秒，得到下落距离为二十米。';
};
byId('scriptFile').onchange=async e=>{
  const file=e.target.files[0];
  if(!file)return;
  if(file.size>30000){byId('scriptMsg').textContent='请导入不超过 6000 字的文本';return}
  byId('scriptText').value=await file.text();
  if(!byId('scriptTitle').value)byId('scriptTitle').value=file.name.replace(/\.[^.]+$/,'').slice(0,36);
};
const postJSON=(url,data)=>requestJSON(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
action('splitScript','scriptMsg',async()=>{
  const multimodal=byId('useHybrid').checked;
  if(multimodal&&!confirm('逐句发送讲解文字到百炼进行混合检索，可能收费。继续吗？')){
    byId('scriptMsg').textContent='已取消';return;
  }
  const job=await postJSON('/api/jobs',{multimodal,confirm:multimodal,manuscript:byId('scriptText').value,topic:byId('scriptTitle').value,
    aspect:byId('scriptAspect').value,match:byId('useShots').checked,preset:document.querySelector('input[name=preset]:checked').value});
  for(let i=0;i<30;i++){
    const result=await requestJSON('/api/jobs/'+job.id);
    if(result.status==='done'){
      byId('scriptMsg').textContent='已保存分镜草稿 '+job.id;
      await edit(job.id,job.preset);await refresh();return;
    }
    if(result.status==='failed')throw Error(result.error);
    await new Promise(resolve=>setTimeout(resolve,250));
  }
  byId('scriptMsg').textContent='任务排队中，完成后可在任务记录里打开。';
});
async function upload(kind){
  const edit=kind==='edit', file=byId(edit?'editFile':'assetFile').files[0];
  if(!file||file.size>250*1024*1024)throw Error('请选择 250 MB 以内的 MP4 文件');
  const query=new URLSearchParams({kind,asr:edit&&byId('editAsr').checked,
    vision:!edit&&byId('assetVision').checked,tags:edit?'':byId('assetTags').value});
  return requestJSON('/api/studio/upload?'+query,{method:'POST',headers:{'Content-Type':'video/mp4'},body:file});
}
async function showShots(results){
  const items=results??await getShots(byId('shotQuery').value);
  const grid=byId('assetsList');
  grid.replaceChildren();
  if(!items.length)line(grid,'没有匹配素材');
  for(const s of items){
    const card=document.createElement('article'), pic=document.createElement('img');
    pic.src='/api/studio/thumb/'+s.id;pic.alt=s.tags.join('、');card.append(pic);
    line(card,s.tags.join(' · '));line(card,s.kind==='image'?'图片':s.start+'–'+s.end+' 秒');
    if(s.matches)line(card,'匹配依据 · '+s.matches.join('、'));
    grid.append(card);
  }
}
action('indexAsset','assetMsg',async()=>{
  const data=await upload('asset');
  byId('shotQuery').value='';
  await showShots();
  byId('assetMsg').textContent='已登记 '+data.shots.length+' 段，相同文件和选项会复用记录。';
});
action('findShots','assetMsg',async()=>{await showShots();byId('assetMsg').textContent=''});
let source,objectURL;
function addCut(item){
  const row=document.createElement('div');
  row.className='cut';
  const box=document.createElement('input');
  box.type='checkbox';box.checked=false;box.setAttribute('aria-label','删除此段');
  row.append(box);
  for(const key of ['start','end']){
    const input=document.createElement('input');
    input.type='number';input.min=0;input.max=source.duration;input.step=.01;
    input.setAttribute('aria-label',key==='start'?'起点':'终点');
    input.value=item[key];row.append(input);
  }
  const seek=document.createElement('button');
  seek.className='secondary';seek.textContent='试听';
  seek.onclick=()=>{const v=byId('original');v.currentTime=Math.max(0,row.children[1].valueAsNumber-.4);v.play().catch(()=>{})};
  row.append(seek);
  line(row,[item.reason,item.text].filter(Boolean).join(' · '));
  byId('cuts').append(row);
  byId('cutConfirm').checked=false;
}
byId('cuts').oninput=()=>byId('cutConfirm').checked=false;
byId('newCut').onclick=()=>{
  const start=Math.min(byId('original').currentTime,source.duration-.2);
  addCut({start:Number(start.toFixed(2)),end:Math.min(source.duration,Number((start+1).toFixed(2))),reason:'手动标记'});
};
byId('editFile').onchange=()=>{byId('timeline').hidden=true;source=null;byId('cutMsg').textContent=''};
action('analyze','cutMsg',async()=>{
  byId('editFile').disabled=true;byId('timeline').hidden=true;
  try{source=await upload('edit')}finally{byId('editFile').disabled=false}
  if(objectURL)URL.revokeObjectURL(objectURL);
  objectURL=URL.createObjectURL(byId('editFile').files[0]);
  byId('original').src=objectURL;
  byId('edited').removeAttribute('src');byId('edited').load();
  byId('downloads').replaceChildren();
  byId('cuts').replaceChildren();source.cuts.forEach(addCut);
  byId('timeline').hidden=false;
  byId('cutConfirm').checked=false;
  byId('cutMsg').textContent='';
  byId('cutInfo').textContent='原片 '+source.duration+' 秒 · '+source.cuts.length+' 个建议区间 · '+source.transcript.length+' 句转写';
});
action('exportCut','cutMsg',async()=>{
  if(!byId('cutConfirm').checked)throw Error('请先确认删除区间');
  const cuts=[...document.querySelectorAll('.cut')].filter(el=>el.children[0].checked)
    .map(el=>({start:el.children[1].valueAsNumber,end:el.children[2].valueAsNumber}));
  if(!cuts.length)throw Error('请勾选需要删除的区间');
  const url='/api/studio/'+source.id+'/';
  byId('cutConfirm').checked=false;
  byId('analyze').disabled=byId('editFile').disabled=true;
  let result;
  try{result=await postJSON(url+'export',{cuts,confirm:true})}
  finally{byId('analyze').disabled=byId('editFile').disabled=false}
  byId('edited').src='/videos/'+result.video;
  byId('cutMsg').textContent='导出 '+result.seconds+' 秒，缩短 '+(result.original_seconds-result.seconds).toFixed(2)+' 秒';
  if(result.subtitle_review?.length)
    byId('cutMsg').textContent+=' · '+result.subtitle_review.length+' 处字幕跨切点，请按剪辑清单校对';
  const links=byId('downloads');links.replaceChildren();
  for(const name of result.subtitles?['edl.json','subtitles.srt']:['edl.json']){
    const link=document.createElement('a');
    link.href=url+result.export+'/'+name;link.textContent='下载 '+name;links.append(link);
  }
  refresh();
});
function displayStats(jobs){
  const completed=jobs.filter(j=>j.status==='done'),failed=jobs.filter(j=>j.status==='failed');
  const movies=completed.filter(j=>j.result?.video);
  const timed=movies.filter(j=>typeof j.result.elapsed==='number');
  const calls=jobs.flatMap(j=>j.trace?.steps||[]).filter(s=>s.status!=='running');
  const rate=(n,d)=>d?(100*n/d).toFixed(1)+'%':'暂无数据';
  const data={'完成率（不含取消）':rate(completed.length,completed.length+failed.length),
    '已取消':jobs.filter(j=>j.status==='cancelled').length,'失败任务':failed.length,'分镜草稿':completed.length-movies.length,
    '有声成片':movies.filter(j=>j.result.voice&&j.result.voice!=='fake').length,
    '静音预览':movies.filter(j=>j.result.voice==='fake').length,
    '成片平均渲染用时':timed.length?(timed.reduce((n,j)=>n+j.result.elapsed,0)/timed.length).toFixed(1)+' 秒':'暂无数据',
    '已插入图片和空镜':movies.reduce((n,j)=>n+(j.result.shots||0),0),
    '累计复用幕数':movies.reduce((n,j)=>n+(j.result.reused||0),0),
    'MCP 调用成功率':rate(calls.filter(c=>c.status==='done').length,calls.length)};
  const stats=byId('studioStats');stats.replaceChildren();
  for(const [key,v] of Object.entries(data))line(stats,key+' · '+v);
}

action('searchNotes','notesMsg',async()=>{
  const file=byId('notesFile').files[0];
  if(!file||file.size>800000)throw Error('请选择 20 万字以内的讲义');
  const hits=await postJSON('/api/knowledge',{query:byId('topic').value,text:await file.text()});
  byId('noteResults').replaceChildren();
  for(const hit of hits)line(byId('noteResults'),'第 '+hit.line+' 行 · '+hit.text);
  byId('notesMsg').textContent='命中 '+hits.length+' 段';
});

byId('sweepScript').onclick=()=>{
  byId('scriptTitle').value='二次函数的开口变化';
  byId('scriptText').value='【提问】二次函数的开口大小由什么决定？\n【动画】二次函数演示｜观察抛物线，当系数从 0.5 增大到 2，开口逐渐变窄。\n【总结】在这个例子中，系数越大，开口越窄，顶点位置保持不变。';
};

const retrieve=(mode,data)=>postJSON('/api/studio/retrieval/'+mode,data);
action('syncImages','assetMsg',async()=>{
  const r=await retrieve('sync',{});
  byId('shotQuery').value='';
  await showShots();
  byId('assetMsg').textContent=r.missing?'未找到图片库，保留现有清单':'已同步 '+r.imported+' 张，合并重复 '+r.duplicates+' 张，跳过 '+r.skipped+' 张';
});
action('indexVectors','assetMsg',async()=>{
  if(!confirm('发送全部尚未索引的图片、视频代表帧和描述到百炼，可能收费。继续吗？')){
    byId('assetMsg').textContent='已取消';return;
  }
  const r=await retrieve('index',{confirm:true});
  byId('assetMsg').textContent='已索引 '+r.indexed+' / '+r.total+' 条素材';
});
action('hybridSearch','assetMsg',async()=>{
  const query=byId('shotQuery').value.trim();
  if(!query)throw Error('请先输入查询');
  const results=await retrieve('search',{confirm:true,query});
  await showShots(results);
  byId('assetMsg').textContent='混合检索返回 '+results.length+' 条';
});

function metricTable(id,headers,rows){
  const target=byId(id);
  target.replaceChildren();
  if(!rows.length){line(target,'暂无记录');return}
  const table=document.createElement('table');
  for(const [i,values] of [headers,...rows].entries()){
    const row=table.insertRow();
    for(const value of values){
      const cell=document.createElement(i?'td':'th');
      if(value instanceof Node)cell.append(value);
      else cell.textContent=value??'—';
      row.append(cell);
    }
  }
  target.append(table);
}
function ratioCell(n){
  if(n==null)return '—';
  const group=document.createElement('span'), bar=document.createElement('progress');
  bar.max=1;bar.value=n;group.append(bar,(n*100).toFixed(1)+'%');
  return group;
}
let traceToken=0;
async function loadTrace(){
  const id=byId('tracePick').value, token=++traceToken;
  byId('traceTable').replaceChildren();
  byId('traceInfo').textContent='';
  if(!id){byId('traceInfo').textContent='暂无可追踪的任务';return}
  const data=await requestJSON('/api/jobs/'+encodeURIComponent(id)+'/trace');
  if(token!==traceToken)return;
  byId('traceInfo').textContent=[id,data.parent?'父任务 '+data.parent:'',data.retry_of?'重试自 '+data.retry_of:''].filter(Boolean).join(' · ');
  metricTable('traceTable',['时间','环节','状态','耗时/秒','Token','估算/元','关联信息','执行编号','请求编号'],
    data.events.map(x=>[x.at?new Date(x.at*1000).toLocaleTimeString('zh-CN',{hour12:false})+'.'+String(Math.floor(x.at*1000)%1000).padStart(3,'0'):null,
      x.name,x.status,x.seconds,x.tokens,x.cost??x.reserved,x.recovery||x.model||x.skills?.join(' / '),x.run_id,x.request_id]));
}
byId('tracePick').onchange=()=>loadTrace().catch(e=>byId('traceInfo').textContent=e.message);
action('reloadMetrics','metricsStatus',async()=>{
  const [m,jobs,cache]=await Promise.all([requestJSON('/api/metrics'),requestJSON('/api/jobs'),requestJSON('/api/scene-cache')]);
  const mb=n=>(n/1048576).toFixed(1);
  byId('cacheStatus').textContent='渲染缓存 '+mb(cache.bytes)+' MB · '+cache.entries+' 组 · '+
    (cache.automatic?'启动时自动清理，目标 ':'仅预估，目标 ')+mb(cache.quota)+' MB · 可回收 '+mb(cache.reclaimable)+' MB';
  displayStats(jobs);
  const box=byId('evalOverview');box.replaceChildren();
  line(box,'有技能轨迹的任务 · '+m.traced);
  line(box,'调整后完成的任务 · '+m.recovered);
  line(box,'平均排队 · '+(m.queue_seconds==null?'暂无记录':m.queue_seconds+' 秒'));
  const r=m.repairs;
  line(box,'字幕遮挡修复采纳率 · '+(r.attempts?(r.accepted/r.attempts*100).toFixed(1)+'%（'+r.accepted+'/'+r.attempts+' 幕）':'暂无修复样本'));
  metricTable('usageTable',['服务','模型','结算次数','有 Token 记录','合计 Token','估算/元'],
    Object.entries(m.services).map(([k,v])=>[k,v.models.join(" / "),v.count,v.reported,v.reported?v.tokens:null,v.cost.toFixed(6)]));
  metricTable('skillTable',['技能','选中任务','选择率','关联任务完成率','关联调用','失败','工具耗时/秒'],
    Object.entries(m.skills).map(([k,v])=>[k,v.selected,ratioCell(m.traced?v.selected/m.traced:null),
      ratioCell(v.selected?v.completed/v.selected:null),v.calls,v.failed,v.seconds]));
  metricTable('retrievalTable',['检索器','有答案题','Recall@1','Recall@3','MRR@3','无答案题','正确拒答率'],
    [['讲义',m.retrieval.notes],['素材',m.retrieval.assets]].map(([k,v])=>
      [k,v.positive,ratioCell(v.recall1),ratioCell(v.recall3),v.mrr3,v.negative,ratioCell(v.rejection)]));
  metricTable('caseTable',['查询','期望','讲义 Top 3','素材 Top 3'],
    m.retrieval.cases.map(v=>[v.query,...[v.expected,v.notes,v.assets].map(a=>a.join(' / ')||'空')]));
  const ab=m.experiment;
  byId('abTable').replaceChildren();byId('subjectTable').replaceChildren();
  byId('abStatus').textContent=ab?'实验 '+m.experiment_id+' · 配对 '+ab.pairs+'/'+ab.planned+' · 未配对 '+ab.incomplete+' · 调用失败 '+ab.failed+' · 待核账 '+ab.pending_cny+' 元':'尚无在线实验。刷新统计不会调用模型。';
  if(ab){
    metricTable('abTable',['提示词','审核通过率','平均秒数','平均估算/元','预计时长绝对偏差（%）'],
      ['baseline','fewshot'].map(k=>[k,ratioCell(ab[k].pass_rate),ab[k].seconds,ab[k].cost,ab[k].abs_deviation]));
    metricTable('subjectTable',['学科','配对题','基础提示通过率','带示例通过率'],
      Object.entries(ab.by_subject).map(([s,v])=>[s,v.pairs,ratioCell(v.baseline),ratioCell(v.fewshot)]));
  }
  const select=byId('tracePick'), previous=select.value;
  select.replaceChildren(...jobs.map(j=>new Option(j.id+' · '+j.topic,j.id)));
  if(jobs.some(j=>j.id===previous))select.value=previous;
  await loadTrace();
  byId('metricsStatus').textContent='更新于 '+new Date().toLocaleTimeString();
});

function openStudioSection(){
  const section=location.hash.slice(1);
  const title={assets:"素材空间",stats:"用量与统计",library:"我的作品",edit:"智能剪辑"}[section];
  document.body.classList.toggle("single",!!title);
  document.body.classList.toggle("gallery",section==="library");
  document.querySelector("h1").textContent=title||"教学视频工作台";
  if(section==="library")document.querySelector("[data-pane=lesson]").click();
  if(title)requestAnimationFrame(()=>window.scrollTo(0,0));
  if(['script','assets','edit','stats','create','offline'].includes(section)){
    const pane=['create','offline'].includes(section)?'lesson':section;
    document.querySelector('[data-pane="'+pane+'"]').click();
    (section==='offline'?byId('sample'):byId('modeBar')).scrollIntoView({block:section==='offline'?'center':'start'});
  }
}
window.addEventListener('hashchange',openStudioSection);
openStudioSection();
