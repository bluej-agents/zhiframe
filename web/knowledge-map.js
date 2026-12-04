// Proposed hierarchy only. No speech, media or video endpoints are used here.
export function createKnowledgeMap(dialog, request) {
  const $ = name => dialog.querySelector(`[data-knowledge="${name}"]`);
  const colors=['#c7e6ab','#9bd9ce','#eed397','#d7c7e9'];
  let snapshot,plan,validateCurrent,epoch=0,pollTimer,verifyTimer,frame,playing=false,stale=false,paths=[],selection;
  const path=()=>'/projects/'+encodeURIComponent(snapshot.project_id)+'/knowledge-groups';
  function el(tag,cls,text){const n=document.createElement(tag);n.className=cls;if(text!==undefined)n.textContent=text;return n;}
  function svg(tag,attrs={},text){const n=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);if(text!==undefined)n.textContent=text;return n;}
  function label(target,text,x,y,limit,rows,attrs={}){
    const chars=Array.from(text),n=svg('text',{x,y,...attrs});
    for(let i=0;i<rows&&chars.length;i++)n.append(svg('tspan',{x,dy:i?'1.4em':0},chars.splice(0,limit).join('')+(i===rows-1&&chars.length?'…':'')));
    target.append(n);
  }
  function stop(){playing=false;cancelAnimationFrame(frame);$('play').textContent='播放展开';}
  function evidence(pane,items){
    pane.append(el('h4','','原文依据'));
    items.forEach(e=>{const q=el('blockquote','knowledge-evidence');q.append(el('p','',e.quote),el('cite','',e.location));pane.append(q);});
  }
  function detail(kind,id,focus=false){
    if(!plan||stale)return;
    selection={kind,id};const pane=$('detail');pane.replaceChildren();pane.scrollTop=0;
    dialog.querySelectorAll('[data-node]').forEach(n=>n.setAttribute('aria-pressed',String(n.dataset.node===kind+':'+id)));
    if(kind==='group'){
      const g=plan.groups.find(g=>g.id===id);
      pane.append(el('p','knowledge-marker','分组建议 · 待核对'),el('h3','',g.title),el('p','knowledge-reason',g.reason));
      pane.append(el('h4','','包含的确认重点'));
      g.section_ids.forEach(sid=>{const s=plan.sections.find(s=>s.id===sid),b=el('button','knowledge-member',s.title);b.type='button';b.addEventListener('click',()=>detail('section',sid,true));pane.append(b);});
      evidence(pane,g.evidence);
    }else if(kind==='section'){
      const s=plan.sections.find(s=>s.id===id),g=plan.groups.find(g=>g.section_ids.includes(id));
      pane.append(el('p','knowledge-marker',g.title+' / 确认重点'),el('h3','',s.title),el('p','knowledge-body',s.body));evidence(pane,s.evidence);
    }else{
      pane.append(el('p','knowledge-marker','原确认内容'),el('h3','',plan.title),el('p','knowledge-body',plan.summary),el('p','knowledge-help','点击分组，检查归类理由和引用；点击末级重点，查看未改写的全文。'));
    }
    if(focus)pane.focus({preventScroll:true});
  }
  function draw(){
    if(!plan||stale)return;
    const mobile=matchMedia('(max-width:800px)').matches;
    const width=1100,height=Math.max(400,plan.sections.length*80+plan.groups.length*24+60);
    const tree=svg('svg',{viewBox:`0 0 ${width} ${height}`,role:'group','aria-label':'主题、分组与重点的层级全图'});
    paths=[];let cursor=30;
    function node(x,y,w,h,title,kind,id,color,caption,limit){
      const g=svg('g',{'data-node':kind+':'+id,role:'button',tabindex:0,'aria-label':caption+'：'+title,'aria-pressed':'false'});
      g.append(svg('rect',{x,y:y-h/2,width:w,height:h,rx:14,fill:kind==='group'?'#244d3b':'#173b2d',stroke:color,'stroke-opacity':'.6'}));
      if(caption)g.append(svg('text',{x:x+16,y:y-h/2+22,fill:color,'font-size':12},caption));
      label(g,title,x+16,y-h/2+(kind==='section'?40:46),limit,kind==='root'?3:2,{fill:'#f0f4e9','font-size':18,'font-weight':kind==='group'?650:500});
      g.append(svg('title',{},title));
      const choose=()=>{stop();revealAll();detail(kind,id,true);};
      g.addEventListener('click',choose);g.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();choose();}});
      return g;
    }
    function link(x1,y1,x2,y2,color){const p=svg('path',{d:`M${x1} ${y1}C${(x1+x2)/2} ${y1} ${(x1+x2)/2} ${y2} ${x2} ${y2}`,fill:'none',stroke:color,'stroke-width':2,pathLength:1});tree.append(p);return p;}
    const rootY=height/2,root=node(18,rootY,210,148,plan.title,'root','root','#c7e6ab','资料主题',9);
    plan.groups.forEach((group,gi)=>{
      const color=colors[gi%colors.length],start=cursor,gy=start+(group.section_ids.length-1)*80/2+36;
      const groupNode=node(318,gy,230,92,group.title,'group',group.id,color,'知识分组 '+(gi+1),10);
      const groupPath=link(228,rootY,318,gy,color);paths.push({path:groupPath,node:groupNode});
      group.section_ids.forEach(sid=>{
        const s=plan.sections.find(s=>s.id===sid),y=cursor+36,index=plan.sections.indexOf(s);
        const leaf=node(650,y,428,72,s.title,'section',sid,color,'重点 '+String(index+1).padStart(2,'0'),20);
        const p=link(548,gy,650,y,color);tree.append(leaf);paths.push({path:p,node:leaf});cursor+=80;
      });
      tree.append(groupNode);cursor+=24;
    });
    tree.append(root);$('canvas').replaceChildren(tree);$('canvas').classList.toggle('mobile',mobile);
    if(selection)detail(selection.kind,selection.id);
  }
  function revealAll(){paths.forEach(({path,node})=>{path.setAttribute('stroke-dashoffset',0);node.style.opacity=1;});}
  function play(){
    stop();if(!plan||stale)return;
    if(matchMedia('(prefers-reduced-motion:reduce)').matches){revealAll();return;}
    playing=true;$('play').textContent='暂停';const start=performance.now();
    function tick(now){if(!playing||!dialog.open)return;const t=(now-start)/900;paths.forEach(({path,node},i)=>{const p=Math.max(0,Math.min(1,t-i));path.setAttribute('stroke-dasharray',1);path.setAttribute('stroke-dashoffset',1-(1-(1-p)**3));node.style.opacity=.12+.88*p;});if(t>=paths.length){stop();return;}frame=requestAnimationFrame(tick);}
    frame=requestAnimationFrame(tick);
  }
  function clearResult(){stop();plan=null;selection=null;paths=[];$('canvas').replaceChildren();$('detail').replaceChildren();$('result').hidden=true;}
  function show(result){
    const job=result.grouping;
    $('generate').disabled=stale||job?.status==='running'||job?.status==='completed'||!result.model_ready;
    $('generate').textContent=job?.status==='running'?'正在整理知识分组…':job?.status==='completed'?'已生成分组建议':job?.status==='failed'?'重试知识分组':'整理知识分组';
    if(job?.status==='completed'){
      if(job.plan.project_id!==snapshot.project_id||job.plan.revision!==snapshot.revision)throw new Error('分组版本不一致，请重新打开。');
      plan=job.plan;$('result').hidden=false;$('status').textContent=`${plan.groups.length} 个分组 · ${plan.sections.length} 条重点完整保留 · 待核对`;
      $('count').textContent=`${plan.groups.length} 组 / ${plan.sections.length} 条重点`;
      selection=null;draw();detail('root','root');
    }else{
      clearResult();$('status').textContent=job?.status==='running'?'正在分析共同主题与引用依据，可以关闭后再回来查看。':result.model_ready?'点击整理，生成可核对的分组建议。':'DeepSeek待配置，已有确认内容保持不变。';
      if(job?.status==='failed'){$('error').textContent=job.error;$('error').hidden=false;}
    }
    return job?.status==='running';
  }
  async function load(token){
    try{const result=await request(path()+'?revision='+snapshot.revision,{cache:'no-store'});if(token!==epoch||stale)return;if(show(result))pollTimer=setTimeout(()=>void load(token),1000);}
    catch(error){if(token!==epoch)return;$('error').textContent=error.message;$('error').hidden=false;$('generate').disabled=true;}
  }
  async function verify(){
    if(!dialog.open||stale)return;const token=epoch;let valid=false;try{valid=await validateCurrent();}catch(_){}
    if(token!==epoch||valid)return;stale=true;clearTimeout(pollTimer);clearResult();$('generate').disabled=true;$('status').textContent='确认内容已变化或无法核实，已停止预览。请关闭并重新打开资料。';
  }
  $('generate').addEventListener('click',async()=>{
    if(stale||$('generate').disabled)return;const token=epoch;$('generate').disabled=true;$('error').hidden=true;$('status').textContent='正在开始整理…';
    try{const result=await request(path(),{method:'POST',body:JSON.stringify({revision:snapshot.revision})});if(token!==epoch||stale)return;if(show(result))void load(token);}
    catch(error){if(token!==epoch)return;$('error').textContent=error.message;$('error').hidden=false;$('generate').disabled=false;}
  });
  $('close').addEventListener('click',()=>dialog.close());
  $('play').addEventListener('click',()=>playing?stop():play());
  $('all').addEventListener('click',()=>{stop();revealAll();});
  dialog.addEventListener('close',()=>{epoch++;clearTimeout(pollTimer);clearInterval(verifyTimer);clearResult();snapshot=null;validateCurrent=null;});
  window.addEventListener('resize',()=>{if(dialog.open){stop();draw();}});
  window.addEventListener('focus',()=>{if(dialog.open){stop();void verify();}});
  document.addEventListener('visibilitychange',()=>{if(document.hidden)stop();else if(dialog.open)void verify();});
  return {open(value,check){epoch++;clearTimeout(pollTimer);clearInterval(verifyTimer);clearResult();snapshot=value;validateCurrent=check;stale=false;$('error').hidden=true;$('generate').disabled=true;$('generate').textContent='正在检查分组…';$('status').textContent='正在读取当前确认版本…';dialog.querySelector('#knowledge-title').textContent=value.draft.title;dialog.showModal();void load(epoch);verifyTimer=setInterval(()=>void verify(),5000);}};
}
