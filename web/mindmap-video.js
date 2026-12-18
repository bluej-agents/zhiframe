// Deterministic voiced version of the current-confirmation outline. No fixed tutorial content.
export function mountCompleteMindmap(root, plan) {
  if (!Array.isArray(plan.sections) || plan.sections.length < 1 || !(plan.duration > 0)) throw new Error('Invalid confirmed outline');
  const ns='http://www.w3.org/2000/svg';
  const node=(tag,attrs={},text)=>{const n=document.createElementNS(ns,tag);for(const [k,v]of Object.entries(attrs))n.setAttribute(k,v);if(text!==undefined)n.textContent=text;return n;};
  const div=(cls,text)=>{const n=document.createElement('div');n.className=cls;if(text!==undefined)n.textContent=text;return n;};
  const film=div('voiced-map'),heading=div('voiced-map-title',plan.title);
  film.append(div('voiced-map-brand','知象'),heading,div('voiced-map-scope',`已确认内容 · ${plan.sections.length} 条重点`));
  const svg=node('svg',{viewBox:'0 0 1280 720',role:'img','aria-label':plan.title+'思维导图'});
  const colors=['#c8e6ac','#9edcd0','#eed29a'];
  const label=(group,value,x,y,anchor='start',size=22,max=17,lines=2)=>{
    const text=node('text',{x,y,fill:'currentColor','font-size':size,'font-weight':600,'text-anchor':anchor});
    const chars=Array.from(value);
    for(let r=0;r<lines&&chars.length;r++){const line=chars.splice(0,max).join('');text.append(node('tspan',{x,dy:r?'1.35em':0},line+(r===lines-1&&chars.length?'…':'')));}
    group.append(text);
  };
  const branches=[];
  const center=340;
  const pointsPerPage=2*6;
  const panels=Array.from({length:Math.ceil(plan.sections.length/pointsPerPage)},()=>node('g'));
  const completion=panels.length>1?'展示完成':'完整展开';
  svg.append(...panels);
  plan.sections.forEach((s,i)=>{
    const panel=Math.floor(i/pointsPerPage), index=i%pointsPerPage;
    const points=Math.min(pointsPerPage,plan.sections.length-panel*pointsPerPage);
    const rows=Math.ceil(points/2);
    const right=index%2===0,row=Math.floor(index/2),count=right?rows:Math.floor(points/2);
    const gap=points>8?73:Math.min(120,360/Math.max(1,rows-1));
    const y=center+(row-(count-1)/2)*gap,color=colors[i%3];
    const x=right?850:58,end=right?825:453;
    const group=node('g',{'data-section-id':s.id,color});
    const path=node('path',{d:`M${640+(right?62:-62)} ${center}C${right?755:525} ${center} ${right?770:510} ${y} ${end} ${y}`,fill:'none',stroke:color,'stroke-width':3,pathLength:1,'stroke-dasharray':1,'stroke-dashoffset':1});
    const words=node('g');
    words.append(node('circle',{cx:end,cy:y,r:4.5,fill:color}));
    label(words,`${String(i+1).padStart(2,'0')}  ${s.title}`,right?x:428,y-8,right?'start':'end',points>8?19:22,18,2);
    const underline=node('path',{d:`M${x} ${y+48}h${right?337:363}`,stroke:color,'stroke-width':2,opacity:0});
    words.append(underline); group.append(path,words);panels[panel].append(group);branches.push({group,path,words,underline,s});
  });
  const centerNode=node('g');
  centerNode.append(node('circle',{cx:640,cy:center,r:62,fill:'#264e3a',stroke:'#8eb082','stroke-width':1.6}),
    node('path',{d:'M625 311h22l11 11v37h-33ZM647 311v12h11M633 335h17m-17 9h17m-17 9h12',stroke:'#d8ebc5',fill:'none','stroke-width':2.2}));
  label(centerNode,'资料主题',640,386,'middle',17,8,1);svg.append(centerNode);
  const caption=div('voiced-map-caption'),captionText=div('voiced-map-caption-text');caption.append(captionText);
  const footer=div('voiced-map-footer'),phase=div('');footer.append(div('','bluej 制作'),phase,div('','AI 配音'));
  film.append(svg,caption,footer);root.replaceChildren(film);
  const clamp=v=>Math.max(0,Math.min(1,v));
  function seek(value){
    const t=Math.max(0,Math.min(plan.duration,value));let moving=false,current=-1;
    const lastStarted=plan.sections.findLastIndex(section=>t>=section.start);
    const page=Math.floor(Math.max(0,lastStarted)/pointsPerPage);
    panels.forEach((panel,i)=>panel.setAttribute('display',i===page?'inline':'none'));
    branches.forEach(({group,path,words,underline,s},i)=>{
      const q=clamp((t-s.start)/.9),visible=t>=s.start;
      path.setAttribute('stroke-dashoffset',(1-q)**3);
      words.setAttribute('opacity',visible?1:0);
      words.setAttribute('transform',`translate(${(1-q)*(i%2?8:-8)} 0)`);
      const active=t>=s.start&&t<s.end;
      group.setAttribute('data-active',String(active));
      underline.setAttribute('opacity',active?.6:0);
      if(active)current=i;if(q>0&&q<1)moving=true;
    });
    const c=plan.captions.find(c=>t>=c.start&&t<c.end);
    captionText.textContent=c?.text||'';caption.hidden=!c;
    const done=t>=plan.sections.at(-1).end;
    phase.textContent=current>=0?`重点 ${current+1} / ${plan.sections.length}`:done?`${plan.sections.length} 条重点 · ${completion}`:'从资料主题开始';
    if(panels.length>1)phase.textContent+=` · 第 ${page+1} / ${panels.length} 页`;
    root.dataset.section=String(current);root.dataset.complete=String(done);
    return moving?`motion:${Math.floor(t*30)}`:`hold:${page}:${current}:${c?.start??'-'}:${done}`;
  }
  seek(0);return{seek};
}
