// A confirmed six-point outline, with the full narration driving a deterministic SVG timeline.
// Plan/audio/timestamps stay local. This renderer does not call a model or a speech service.
export function mountCompleteMindmap(root, plan) {
  if (plan.sections.length !== 6 || !(plan.duration > 0)) throw new Error('需要六条完整内容及实际时长');
  const ns = 'http://www.w3.org/2000/svg';
  const node = (tag, attrs = {}, text) => {
    const n = document.createElementNS(ns, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
    if (text !== undefined) n.textContent = text;
    return n;
  };
  const div = (cls, text) => { const n = document.createElement('div'); n.className = cls; if (text) n.textContent = text; return n; };
  const film = div('complete-film');
  const brand = div('complete-brand', '知象');
  const title = div('complete-title', plan.title);
  const scope = div('complete-scope', '教程第 3–5 节 · 已确认的 6 条重点');
  const svg = node('svg', {viewBox:'0 0 1280 720', class:'complete-stage', role:'img', 'aria-label':plan.title+'完整六条重点的思维导图'});
  const tree = node('g'); svg.append(tree);
  const lines = [], labels = [], scenes = [];
  const path = (g, d, color, start, width=2.4) => {
    const p = node('path',{d,fill:'none',stroke:color,'stroke-width':width,'stroke-linecap':'round','stroke-linejoin':'round',pathLength:1,'stroke-dasharray':1});
    g.append(p); lines.push({p,start}); return p;
  };
  const reveal = (n, start) => {labels.push({n,start}); return n;};
  const text = (g,x,y,value,size=20,color='#eaf1e3',weight=500) => {const t=node('text',{x,y,fill:color,'font-size':size,'font-weight':weight},value);g.append(t);return t;};
  const rootNode=node('g');tree.append(rootNode);
  rootNode.append(node('circle',{cx:112,cy:342,r:64,fill:'#244b36',stroke:'#739b6f','stroke-width':1.4}));
  path(rootNode,'M94 310h27l12 12v43H94ZM121 310v12h12M103 334h21m-21 10h21m-21 10h14','#c8e5ad',.2,2.5);
  text(rootNode,112,396,'资料主题',20,'#d9e8cc',600).setAttribute('text-anchor','middle');
  const colors=['#c2e4a6','#9bd9cf','#efcf91'];
  const ys=[160,342,524], leafYs=[130,215,294,379,458,543];
  const groups=[];
  for(let i=0;i<3;i++){
    const s=plan.sections[i*2], y=ys[i], group=node('g'); tree.append(group);
    path(group,`M177 342C220 342 222 ${y} 277 ${y}H450`,colors[i],s.start-.6,3);
    group.append(reveal(text(group,285,y-15,s.group,25,colors[i],650),s.start-.1));
    groups.push(group);
  }
  plan.sections.forEach((s,i)=>{
    const color=colors[Math.floor(i/2)],y=leafYs[i],py=ys[Math.floor(i/2)];
    const g=node('g',{'data-section-id':s.id});tree.append(g);
    path(g,`M450 ${py}C476 ${py} 475 ${y} 500 ${y}H800`,color,s.start-.4,1.8);
    const label=node('g');g.append(reveal(label,s.start));
    label.append(node('circle',{cx:501,cy:y,r:3.8,fill:color}));
    text(label,516,y-12,`${i+1}  ${s.title}`,20,'#ecf1e7',600);
    text(label,516,y+23,s.label,17,color);
    const active=node('path',{d:`M509 ${y+33}H811`,stroke:color,'stroke-width':2,opacity:0});label.append(active);
    const scene=node('g',{'data-visual':s.visual});svg.append(scene);scenes.push({scene,s,i,label,active});
    text(scene,907,174,'跟着重点，看清细节',16,'#aac3ae');
    text(scene,907,207,s.note,17,color,600);
    // The same application object changes state as the tutorial moves from request to refinement.
    const app=node('g',{transform:'translate(910 239)'});scene.append(app);
    const shell=(target,stroke='#86b69b')=>{
      target.append(node('rect',{x:0,y:0,width:260,height:196,rx:12,fill:'#143528',stroke,'stroke-width':1.5}),node('path',{d:'M0 27h260',stroke,opacity:.5}));
      [12,23,34].forEach(x=>target.append(node('circle',{cx:x,cy:13,r:2,fill:stroke,opacity:.6})));
    };
    const game=(target)=>{
      shell(target);
      target.append(node('rect',{x:15,y:43,width:155,height:126,rx:4,fill:'#0d241c',stroke:'#436f53'}));
      for(let x=25;x<170;x+=20)target.append(node('path',{d:`M${x} 47v118`,stroke:'#436f53',opacity:.15}));
      for(let y=54;y<166;y+=20)target.append(node('path',{d:`M19 ${y}h147`,stroke:'#436f53',opacity:.15}));
      text(target,185,64,'SCORE',12,'#a2c19d');
      const score=text(target,184,96,'08',28,color,650);
      target.append(node('path',{d:'M187 130l12 8-12 8Z',fill:color}),node('path',{d:'M213 131v15m6-15v15m12-15 10 7-10 7Z',stroke:color,fill:'none','stroke-width':2}));
      return score;
    };
    if(s.visual==='build'||s.visual==='preview'||s.visual==='annotate'||s.visual==='voice'){
      const score=game(app);
      path(app,'M31 139h38v-30h38V78h33',color,s.start+1,5);
      app.append(node('circle',{cx:143,cy:78,r:4,fill:'#e5c17b'}));
      if(s.visual==='build'){
        text(app,8,229,'3 首演示曲目：需求中的占位项',16,'#e4cf9d');
        text(app,8,255,'尚不代表成品音乐已经生成',16,'#d3e2cd');
      }
      if(s.visual==='preview'){
        const check=node('g');app.append(check);
        path(check,'m194 173 9 9 21-24',color,s.start+Math.min(6,(s.end-s.start)*.3),3);
        text(app,8,229,'代码 + 实时预览 → 检查首版',16,'#d3e2cd');
        text(app,8,255,'来源示例 ≠ 今日最新模型',16,'#e4cf9d');
      }
      if(s.visual==='annotate'){
        path(app,'M177 70h69v37h-69Z','#efcf91',s.actions?.box ?? s.start+5,2.6);
        path(app,'M230 218v-41l-9 11m9-11 9 11','#efcf91',s.actions?.arrow ?? s.start+11,2.5);
        const cursor=node('path',{d:'m239 102 16 11-8 2-3 8Z',fill:'#efcf91'});app.append(reveal(cursor,s.actions?.box ?? s.start+5));
        score.setAttribute('data-score','annotation');
        text(app,8,254,'框 / 箭头定位，评论说明改动',16,'#d3e2cd');
      }
      if(s.visual==='voice'){
        const waves=node('g',{transform:'translate(8 224)'});app.append(waves);
        [10,24,38,52,66].forEach((x,j)=>waves.append(node('path',{d:`M${x} ${-5-j%3*4}v${10+j%3*8}`,stroke:color,'stroke-width':3,'stroke-linecap':'round'})));
        text(app,91,229,'语音 → 文字 → 编辑',15,color);
        text(app,8,258,'更快动画 + 尾部发光拖尾',16,'#d3e2cd');
        text(app,8,285,'这不是配乐或旁白',16,'#efcf91');
      }
    } else if(s.visual==='rules'){
      app.append(node('path',{d:'M17 1h190l29 29v157H17ZM207 1v29h29',fill:'#173d2f',stroke:color,'stroke-width':1.5}));
      text(app,38,46,'当前会话',22,color,650);
      const terms=['编码约定 · 命名','复古未来主义','像素字体 · 青 / 品红','屏幕撕裂 · 噪点'];
      terms.forEach((t,j)=>{path(app,`m35 ${68+j*26} 4 4 7-9`,color,s.start+2+j*1.4,2);text(app,58,73+j*26,t,16,'#d7e8d0');});
      text(app,8,231,'持续沿用',18,color);
      path(app,'M108 225h110',color,s.actions?.session ?? s.start+9,1.6);
      text(app,126,222,'≠',32,'#efcf91',650);
      text(app,8,263,'不自动延续到另一个会话',16,'#efcf91');
    } else if(s.visual==='rebuild'){
      const before=node('g'),after=node('g');app.append(before,after);shell(before);shell(after,'#bd8bb9');
      text(before,18,66,'已有界面',22,'#bdcdb7');
      before.append(node('rect',{x:18,y:84,width:94,height:81,rx:4,fill:'none',stroke:'#739879'}));
      text(before,132,107,'规则已更新',15,color);text(before,132,136,'代码未重写',15,'#efcf91');
      text(after,18,66,'按新规则重建',22,'#d8b6d4',650);
      after.append(node('rect',{x:18,y:85,width:224,height:28,fill:'#65c5c0',opacity:.7}),node('path',{d:'M18 127h224m-224 15h151m-151 15h196',stroke:'#cc8ab8','stroke-width':4}));
      s._before=before;s._after=after;
      path(app,'M70 229h132m-11-8 11 8-11 8',color,s.actions?.request ?? s.start+6,2.8);
      text(app,8,265,'明确请求重建 → 实际修改',16,'#d3e2cd');
    }
  });
  const intro=node('g');svg.append(intro);
  text(intro,908,259,'构建首版',24,colors[0],650);
  path(intro,'M923 282v43m-6-8 6 8 6-8',colors[0],2,2);
  text(intro,908,364,'定点调整',24,colors[1],650);
  path(intro,'M923 387v43m-6-8 6 8 6-8',colors[1],5,2);
  text(intro,908,469,'按规则重建',24,colors[2],650);
  const credits=node('g');svg.append(credits);
  ['资料来源','Google Codelabs','Vibe Code with Gemini','in Google AI Studio','教程第 3–5 节 · CC BY 4.0','经整理、提炼与中文改编','完整出处与改动说明见随附文件'].forEach((v,i)=>text(credits,900,220+i*34,v,i===0?23:16,i===0?'#d0e5ba':'#abc6ae',i===0?650:500));
  const caption=div('complete-caption');const captionText=div('complete-caption-text');caption.append(captionText);
  const footer=div('complete-footer');footer.append(div('','bluej 制作'));const phase=div('');footer.append(phase);
  film.append(brand,title,scope,svg,caption,footer);root.replaceChildren(film);
  const clamp=v=>Math.max(0,Math.min(1,v)),ease=v=>1-(1-clamp(v))**3;
  function seek(seconds){
    const t=Math.max(0,Math.min(seconds,plan.duration));
    let animating=false;
    lines.forEach(({p,start})=>{const q=clamp((t-start)/.85);p.setAttribute('stroke-dashoffset',1-ease(q));if(q>0&&q<1)animating=true;});
    labels.forEach(({n,start})=>{const q=clamp((t-start)/.6);n.setAttribute('opacity',ease(q));n.setAttribute('transform',`translate(${(1-ease(q))*-8} 0)`);if(q>0&&q<1)animating=true;});
    let current=-1;
    scenes.forEach(({scene,s,i,label,active})=>{
      const isActive=t>=s.start&&t<s.end; if(isActive)current=i;
      scene.setAttribute('opacity',isActive?1:0);active.setAttribute('opacity',isActive?.75:0);
      label.setAttribute('opacity',t<s.start?0:isActive?1:.7);
      if(s._before){const p=ease((t-(s.actions?.request ?? s.start+6))/.9);s._before.setAttribute('opacity',1-p);s._after.setAttribute('opacity',p);if(p>0&&p<1)animating=true;}
    });
    const cap=plan.captions?.find(c=>t>=c.start&&t<c.end);
    captionText.textContent=cap?.text||'';
    const ending=t>=plan.sections.at(-1).end;
    intro.setAttribute('opacity',t<plan.sections[0].start?1:0);
    credits.setAttribute('opacity',ending?1:0);
    phase.textContent=current>=0?`${current+1} / 6 · ${plan.sections[current].group}`:ending?'6 / 6 · 已确认内容，完整展开':'从游戏构思，走向可迭代原型';
    const done=ending||t>plan.sections.at(-1).start;
    if(ending){
      // Keep the six branches, including their important qualifiers, visible in the closing overview.
      scenes.forEach(({label})=>label.setAttribute('opacity',1));
    }
    root.dataset.time=t.toFixed(3);root.dataset.section=String(current);root.dataset.complete=String(done);
    // Hold static frames between real reveals/caption changes; no time-based random motion.
    return animating ? `motion:${Math.floor(t*30)}` : `hold:${current}:${cap?.start??'-'}:${ending}`;
  }
  seek(0);return {seek};
}
