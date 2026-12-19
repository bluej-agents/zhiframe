// Confirmed content only. This preview does not request a model, speech or video job.
export function createMindmapPreview(dialog, request) {
  const $ = name => dialog.querySelector(`[data-map="${name}"]`);
  const ns = 'http://www.w3.org/2000/svg';
  const colors = ['#c7e6ab', '#9bd9ce', '#eed397'];
  let plan, groups = [], frame, timer, time = 0, playing = false, origin = 0;
  let selected = -2, stale = false, epoch = 0, validateCurrent;
  const output = createProjectVideoControls(dialog, request, pause);
  const clock = t => `${String(Math.floor(t / 60)).padStart(2, '0')}:${String(Math.floor(t % 60)).padStart(2, '0')}`;
  function html(tag, className, text) {
    const n = document.createElement(tag); n.className = className;
    if (text !== undefined) n.textContent = text;
    return n;
  }
  function svgNode(tag, attrs = {}, text) {
    const n = document.createElementNS(ns, tag);
    for (const [key, value] of Object.entries(attrs)) n.setAttribute(key, value);
    if (text !== undefined) n.textContent = text;
    return n;
  }
  function label(target, value, x, y, limit, rows, attrs = {}) {
    const letters = Array.from(value), text = svgNode('text', {x, y, ...attrs});
    for (let row = 0; row < rows && letters.length; row++) {
      const line = letters.splice(0, limit).join('');
      text.append(svgNode('tspan', {x, dy: row ? '1.35em' : 0}, line + (row === rows - 1 && letters.length ? '…' : '')));
    }
    target.append(text);
  }
  function detail(index) {
    if (selected === index) return;
    selected = index;
    const pane = $('detail'); pane.replaceChildren(); pane.scrollTop = 0;
    const item = index >= 0 ? plan.sections[index] : null;
    pane.append(html('p', 'mindmap-detail-marker', item ? `重点 ${index + 1} / ${plan.sections.length}` : '资料概述'));
    pane.append(html('h3', '', item ? item.title : plan.title));
    pane.append(html('p', 'mindmap-body', item ? item.body : plan.summary));
    if (item) {
      pane.append(html('h4', '', '原文依据'));
      item.evidence.forEach(e => {
        const block = html('blockquote', 'mindmap-evidence');
        block.append(html('p', '', e.quote), html('cite', '', e.location)); pane.append(block);
      });
    } else pane.append(html('p', 'mindmap-detail-help', '点击播放，或直接选择分支。每条完整正文与原文依据都可以在这里查看。'));
    pane.dataset.sectionId = item?.id || '';
  }
  function draw() {
    if (!plan || stale) return;
    const mobile = matchMedia('(max-width: 800px)').matches;
    const rows = Math.ceil(plan.sections.length / 2);
    const height = mobile ? 190 + plan.sections.length * 104 : Math.max(540, rows * 112 + 80);
    const width = mobile ? 480 : 1040;
    const svg = svgNode('svg', {viewBox: `0 0 ${width} ${height}`, role: 'group', 'aria-label': '已确认重点的内容全图'});
    const rootX = mobile ? 72 : 520, rootY = mobile ? 70 : height / 2;
    const root = svgNode('g');
    root.append(svgNode('circle', {cx: rootX, cy: rootY, r: mobile ? 44 : 70, fill: '#264f3b', stroke: '#789f73', 'stroke-width': 1.5}));
    root.append(svgNode('path', {d: `M${rootX-15} ${rootY-23}h22l11 11v37h-33ZM${rootX+7} ${rootY-23}v12h11M${rootX-7} ${rootY-3}h17m-17 9h17m-17 9h12`, stroke: '#d3e8c0', fill: 'none', 'stroke-width': 2}));
    label(root, mobile ? plan.title : '资料主题', mobile ? 145 : rootX, mobile ? 47 : rootY + 48, mobile ? 19 : 8, mobile ? 3 : 1,
      {'text-anchor': mobile ? 'start' : 'middle', fill: '#edf4e7', 'font-size': 19, 'font-weight': 650});
    root.append(svgNode('title', {}, plan.title));
    groups = [];
    plan.sections.forEach((section, i) => {
      const right = i % 2 === 0, row = Math.floor(i / 2);
      const rowCount = right ? rows : Math.floor(plan.sections.length / 2);
      const y = mobile ? 192 + i * 104 : height / 2 + (row - (rowCount - 1) / 2) * 112;
      const x = mobile ? 150 : right ? 675 : 42;
      const endX = mobile ? x - 18 : right ? x - 20 : x + 330;
      const d = mobile ? `M72 115V${y}Q72 ${y+8} 92 ${y+8}H${endX}`
        : `M${rootX+(right?70:-70)} ${rootY}C${right?640:400} ${rootY} ${right?605:435} ${y} ${endX} ${y}`;
      const color = colors[i % colors.length];
      const path = svgNode('path', {d, fill:'none', stroke:color, 'stroke-width':2, pathLength:1, 'stroke-dasharray':1, 'stroke-dashoffset':1});
      svg.append(path);
      const group = svgNode('g', {'data-section-id': section.id, role:'button', tabindex:0, 'aria-label': `重点${i+1}：${section.title}`, 'aria-disabled':'false'});
      // Hit area has no visible card; branches remain a single growing outline.
      group.append(svgNode('rect', {x:x-8, y:y-31, width:mobile?306:338, height:96, rx:12, fill:'transparent'}));
      group.append(svgNode('circle', {cx: mobile || right ? x-16 : x+330, cy: y, r:4, fill:color}));
      label(group, `${String(i+1).padStart(2,'0')}  ${section.title}`, x, y-9, mobile?15:17, 3, {fill:color, 'font-size':19, 'font-weight':600});
      group.append(svgNode('title', {}, section.title));
      const choose = () => { if (stale) return; pause(); seek(section.start + .9); $('detail').focus({preventScroll:true}); };
      group.addEventListener('click', choose);
      group.addEventListener('keydown', e => {if(e.key==='Enter'||e.key===' '){e.preventDefault();choose();}});
      svg.append(group); groups.push({group, path, section});
    });
    svg.append(root); $('canvas').replaceChildren(svg);
    seek(time, false);
  }
  function seek(value, updateDetail = true) {
    if (!plan || stale) return;
    time = Math.max(0, Math.min(plan.duration, value));
    const ending = time >= plan.sections.at(-1).end;
    let active = -1;
    groups.forEach(({group, path, section}, i) => {
      const progress = Math.max(0, Math.min(1, (time-section.start)/.8));
      path.setAttribute('stroke-dashoffset', 1-(1-(1-progress)**3));
      group.style.opacity = time < section.start ? '.2' : '1';
      const current = time >= section.start && time < section.end;
      group.classList.toggle('mindmap-active', current);
      group.setAttribute('aria-pressed', String(current));
      if (current) active = i;
    });
    $('count').textContent = `${ending ? plan.sections.length : plan.sections.filter(s => time >= s.start).length} / ${plan.sections.length} 条重点`;
    $('seek').value = time;
    $('clock').textContent = `${clock(time)} / ${clock(plan.duration)}`;
    if (updateDetail) detail(ending ? plan.sections.length-1 : active);
    dialog.dataset.time = time.toFixed(3);
    dialog.dataset.complete = String(ending);
  }
  function pause() {playing = false; cancelAnimationFrame(frame); $('play').textContent = time >= (plan?.duration || Infinity) ? '重播' : '播放';}
  function tick(now) {
    if (!playing || stale || !dialog.open) return;
    seek((now-origin)/1000);
    if (time >= plan.duration) pause(); else frame = requestAnimationFrame(tick);
  }
  function play() {
    if (stale || !dialog.open) return;
    if (time >= plan.duration) seek(0);
    playing = true; origin = performance.now() - time*1000;
    $('play').textContent = '暂停'; frame = requestAnimationFrame(tick);
  }
  async function verify() {
    if (!dialog.open || stale || !validateCurrent) return;
    const token = epoch;
    let current;
    try {current = await validateCurrent();} catch (_) {current = false;}
    if (token !== epoch || !dialog.open || current) return;
    pause(); stale = true;
    output.stop('确认内容已变化或无法核实，请重新打开资料。');
    $('canvas').replaceChildren(html('p','mindmap-invalid','当前确认版本已变化或暂时无法核实。请关闭预览，重新打开资料。'));
    $('detail').replaceChildren(); $('status').textContent = '已停止预览：请重新核实确认内容。';
    ['play','restart','overview','seek'].forEach(name => {$(name).disabled=true;});
    ['export-svg','export-png'].forEach(name => { if ($(name)) $(name).disabled = true; });
    ['export-md','export-mmd'].forEach(name => { if ($(name)) $(name).removeAttribute('href'); });
  }
  function buildStandaloneSvg() {
    const sourceSvg = $('canvas')?.querySelector('svg');
    if (!sourceSvg || !plan) return null;
    const clone = sourceSvg.cloneNode(true);
    const vb = (clone.getAttribute('viewBox') || '0 0 1040 540').split(/\s+/).map(Number);
    const [vx, vy, vw, vh] = vb.length === 4 ? vb : [0, 0, 1040, 540];
    clone.setAttribute('xmlns', ns);
    clone.setAttribute('width', String(vw));
    clone.setAttribute('height', String(vh));
    // Reveal all branches at full opacity for clean static export
    clone.querySelectorAll('path[stroke-dashoffset]').forEach(p => p.setAttribute('stroke-dashoffset', '0'));
    clone.querySelectorAll('g[data-section-id]').forEach(g => { g.style.opacity = '1'; });
    const bg = svgNode('rect', {x: vx, y: vy, width: vw, height: vh, rx: 16, fill: '#173428'});
    const styleEl = svgNode('style', {}, 'text{font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;}');
    clone.prepend(bg);
    clone.prepend(styleEl);
    return { svgText: '<?xml version="1.0" encoding="UTF-8"?>\n' + new XMLSerializer().serializeToString(clone), width: vw, height: vh };
  }
  function triggerBlobDownload(blob, filename) {
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url; link.download = filename;
    document.body.append(link); link.click(); link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  function safeName(ext) {
    const stem = String(plan?.title || 'zhiframe-mindmap').replace(/[\\/:*?"<>|\r\n\t]+/g, '_').slice(0, 50) || 'zhiframe-mindmap';
    return `${stem}-思维导图.${ext}`;
  }
  $('export-svg')?.addEventListener('click', () => {
    if (stale || !plan) return;
    const built = buildStandaloneSvg();
    if (!built) return;
    triggerBlobDownload(new Blob([built.svgText], {type: 'image/svg+xml;charset=utf-8'}), safeName('svg'));
  });
  $('export-png')?.addEventListener('click', () => {
    if (stale || !plan) return;
    const built = buildStandaloneSvg();
    if (!built) return;
    const url = URL.createObjectURL(new Blob([built.svgText], {type: 'image/svg+xml;charset=utf-8'}));
    const img = new Image();
    img.onload = () => {
      const scale = 2;
      const canvas = document.createElement('canvas');
      canvas.width = built.width * scale;
      canvas.height = built.height * scale;
      const ctx = canvas.getContext('2d');
      ctx.scale(scale, scale);
      ctx.drawImage(img, 0, 0);
      URL.revokeObjectURL(url);
      canvas.toBlob(blob => { if (blob) triggerBlobDownload(blob, safeName('png')); }, 'image/png');
    };
    img.onerror = () => URL.revokeObjectURL(url);
    img.src = url;
  });
  $('close').addEventListener('click', () => dialog.close());
  $('play').addEventListener('click', () => playing ? pause() : play());
  $('restart').addEventListener('click', () => {pause();seek(0);play();});
  $('overview').addEventListener('click', () => {pause();seek(plan.duration);});
  $('seek').addEventListener('input', () => {pause();seek(Number($('seek').value));});
  $('detail').addEventListener('focus', pause);
  dialog.addEventListener('close', () => {pause();clearInterval(timer);epoch++;plan=null;validateCurrent=null;output.stop();$('canvas').replaceChildren();$('detail').replaceChildren();});
  document.addEventListener('visibilitychange', () => {if(document.hidden) pause();else void verify();});
  window.addEventListener('focus', () => {if(dialog.open){pause();void verify();}});
  window.addEventListener('resize', draw);
  window.addEventListener('pagehide', () => {pause();clearInterval(timer);});
  return {
    open(value, checkCurrent) {
      pause();clearInterval(timer);epoch++;
      plan=value;validateCurrent=checkCurrent;time=0;selected=-2;stale=false;
      ['play','restart','overview','seek'].forEach(name => {$(name).disabled=false;});
      ['export-svg','export-png'].forEach(name => { if ($(name)) $(name).disabled = false; });
      const baseExport = `/zhiframe/api/projects/${encodeURIComponent(plan.project_id)}/mindmap/export?revision=${plan.revision}`;
      if ($('export-md')) $('export-md').href = baseExport + '&format=markdown';
      if ($('export-mmd')) $('export-mmd').href = baseExport + '&format=mermaid';
      $('seek').max=plan.duration;
      dialog.querySelector('#mindmap-heading').textContent=plan.title;
      $('status').textContent=`${plan.sections.length} 条确认重点，全文与依据均可查看。当前按原有顺序展开，未推断新的分组或因果关系。`;
      draw();seek(0);dialog.showModal();
      void output.open(plan);
      timer=setInterval(() => void verify(), 5000);
    },
  };
}

function createProjectVideoControls(dialog, request, pauseOutline) {
  const $=name=>dialog.querySelector(`[data-video="${name}"]`);
  if (!$('generate') || !request) return {open:async()=>{},stop:()=>{}};
  let plan,config,timer,token=0,busy=false;
  const path=()=>'/projects/'+encodeURIComponent(plan.project_id);
  function clearPlayer(){const player=$('player');player.pause();player.removeAttribute('src');player.load();$('result').hidden=true;$('download').removeAttribute('href');}
  function stop(message=''){token++;clearTimeout(timer);plan=null;config=null;busy=false;clearPlayer();$('generate').disabled=true;$('redo').disabled=true;$('redo').hidden=true;$('redo-help').hidden=true;$('progress').hidden=true;$('error').hidden=true;$('notice').textContent=message;}
  function show(job){
    if(job.project_id!==plan.project_id||job.revision!==plan.revision)throw new Error('制作版本与当前确认内容不一致，请重新打开。');
    busy=job.status==='queued'||job.status==='running';
    $('generate').disabled=busy||!config.ready;
    $('generate').textContent=busy?'正在制作…':job.status==='completed'?'查看已生成动画':'重试制作';
    $('redo').hidden=job.status!=='completed';$('redo').disabled=busy||!config.ready;
    $('redo-help').hidden=job.status!=='completed';
    if(busy){clearPlayer();$('notice').textContent='正在使用现有配音制作动画，不会重新请求语音服务。';}
    $('progress').hidden=false;
    const labels={queued:'等待制作',structure:'准备确认内容',voice:'准备讲解配音',rendering:'绘制思维导图',muxing:'合成配音与画面',validating:'检查成片',ready:'配音动画已完成',failed:'制作未完成',interrupted:'制作已中断'};
    $('phase').textContent=labels[job.phase]||'正在制作';
    $('frames').max=job.frames_total;$('frames').value=job.frames_done;
    $('frame-count').textContent=`${job.frames_done} / ${job.frames_total} 帧`;
    $('error').hidden=job.status!=='failed';$('error').textContent=job.error||'';
    if(job.status==='completed'){
      const url='/zhiframe/api'+path()+'/video-jobs/'+encodeURIComponent(job.id)+'/video';
      if($('player').getAttribute('src')!==url)$('player').src=url;
      $('download').href=url+'?download=true';$('result').hidden=false;
      $('notice').textContent='配音动画已完成，可以播放或下载。';
    }
  }
  async function poll(job,epoch){
    if(epoch!==token||!plan)return;
    try{
      const result=await request(path()+'/video-jobs/'+encodeURIComponent(job.id),{cache:'no-store'});
      if(epoch!==token)return;show(result.job);
      if(busy)timer=setTimeout(()=>void poll(result.job,epoch),800);
    }catch(error){if(epoch!==token)return;busy=false;$('generate').disabled=false;$('generate').textContent='重新检查制作状态';$('error').textContent=error.message;$('error').hidden=false;}
  }
  async function open(value){
    stop();plan=value;const epoch=token;
    $('notice').textContent='正在检查这份确认内容的配音…';$('generate').textContent='检查制作条件…';
    try{
      const result=await request(path()+'/video-config?revision='+plan.revision,{cache:'no-store'});
      if(epoch!==token)return;config=result;$('notice').textContent=config.notice;
      $('generate').disabled=!config.ready;$('generate').textContent=config.ready?'生成温润男声动画':'配音待准备';
      if(config.job){show(config.job);if(busy)void poll(config.job,epoch);}
    }catch(error){if(epoch===token){$('notice').textContent=error.message;$('generate').textContent='配音暂不可用';}}
  }
  async function submit(redo=false){
    if(!plan||!config?.ready||busy)return;
    pauseOutline();
    const epoch=token;$('generate').disabled=true;$('redo').disabled=true;$('error').hidden=true;
    try{
      const result=await request(path()+'/video-jobs',{method:'POST',body:JSON.stringify({revision:plan.revision,voice:'male',asset_digest:config.asset_digest,...(redo?{redo:true}:{})})});
      if(epoch!==token)return;show(result.job);if(busy)void poll(result.job,epoch);
    }catch(error){if(epoch===token){$('generate').disabled=false;$('redo').disabled=false;$('error').textContent=error.message;$('error').hidden=false;}}
  }
  $('generate').addEventListener('click',()=>void submit());
  $('redo').addEventListener('click',()=>void submit(true));
  $('player').addEventListener('play',pauseOutline);
  return {open,stop};
}
