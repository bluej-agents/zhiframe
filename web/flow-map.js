// One deterministic scene implementation for browser preview and offline rendering.
// User content is always assigned with textContent; it is never HTML or executable SVG.
export function mountFlowMap(root, plan) {
  const NS = 'http://www.w3.org/2000/svg';
  const tag = (name, attrs = {}, text) => {
    const n = document.createElementNS(NS, name);
    for (const [key, value] of Object.entries(attrs)) n.setAttribute(key, value);
    if (text !== undefined) n.textContent = text;
    return n;
  };
  const html = (name, cls, text) => {
    const n = document.createElement(name); n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  };
  const film = html('main', 'flow-film');
  const top = html('header', 'flow-top');
  top.append(html('span', 'flow-brand', '知象'), html('span', '', plan.voiced ? '流程全图 · 温润男声' : '流程全图 · 无配音预览'));
  const heading = html('h1', 'flow-heading', plan.title);
  heading.title = plan.title;
  const subtitle = html('p', 'flow-subtitle', '确认内容的讲解顺序 · 全图始终可见');
  const map = tag('svg', { viewBox: '0 0 1168 363', class: 'flow-map', role: 'img', 'aria-label': '整份资料的内容结构' });
  const scenes = plan.scenes.slice(1);
  const columns = scenes.length <= 3 ? scenes.length : scenes.length <= 8 ? Math.ceil(scenes.length / 2) : 4;
  const rows = Math.ceil(scenes.length / columns);
  const width = 1168 / columns;
  const height = 350 / rows;
  const positions = scenes.map((_, i) => {
    const row = Math.floor(i / columns), col = i % columns;
    return { x: (row % 2 ? columns - col - 1 : col) * width + width / 2, y: row * height + height / 2 };
  });
  const routes = positions.slice(1).map((p, i) => {
    const prev = positions[i];
    const d = p.y === prev.y ? `M${prev.x} ${prev.y}H${p.x}` : `M${prev.x} ${prev.y}V${p.y}`;
    map.append(tag('path', { d, class: 'flow-route' }));
    const done = tag('path', { d, class: 'flow-route-done', pathLength: 1, 'stroke-dasharray': 1, 'stroke-dashoffset': 1 });
    map.append(done); return done;
  });
  const nodes = scenes.map((scene, i) => {
    const { x, y } = positions[i];
    const node = tag('g', { class: 'flow-node', transform: `translate(${x} ${y})` });
    const boxWidth = Math.min(width - 22, 318);
    const boxHeight = height - 15;
    node.append(tag('rect', { x: -boxWidth / 2, y: -boxHeight / 2, width: boxWidth, height: boxHeight, rx: 19, class: 'outline' }));
    node.append(tag('text', { x: -boxWidth / 2 + 16, y: -boxHeight / 2 + 28, class: 'flow-node-number' }, String(i + 1).padStart(2, '0')));
    const icon = tag('g', { class: 'flow-illustration', transform: `translate(-45 ${-boxHeight / 2 + 11}) scale(${rows === 3 ? .6 : .8})` });
    const kind = /标注|圈|调整/.test(scene.title) ? 'annotate' : /重建|重写|迭代/.test(scene.title) ? 'rebuild' : /规则|指令|约束/.test(scene.title) ? 'rules' : 'build';
    icon.append(tag('rect', { x: 9, y: 8, width: 98, height: 57, rx: 7 }));
    icon.append(tag('path', { d: 'M9 21H107M19 15h1m7 0h1m7 0h1', opacity: .5 }));
    let action;
    if (kind === 'annotate') {
      icon.append(tag('path', { d: 'M20 31h25m-25 10h17m-17 10h25', opacity: .4 }));
      action = tag('rect', { x: 54, y: 29, width: 39, height: 24, rx: 3, pathLength: 1 });
      icon.append(action, tag('path', { d: 'm85 47 14 10-7 1-2 7Z', class: 'fill' }));
    } else if (kind === 'rebuild') {
      icon.append(tag('path', { d: 'M20 31h30m-30 10h20m-20 10h30', opacity: .3 }));
      action = tag('path', { d: 'M62 32h33m-33 9h33m-33 9h33M57 28v28', pathLength: 1 });
      icon.append(action, tag('path', { d: 'M40 74h39m-6-6 6 6-6 6' }));
    } else if (kind === 'rules') {
      action = tag('path', { d: 'm20 33 4 4 7-9m9 6h50m-70 14 4 4 7-9m9 6h50', pathLength: 1 });
      icon.append(action);
    } else {
      icon.append(tag('path', { d: 'M23 25v32m16-32v32m16-32v32m16-32v32m16-32v32M15 37h84m-84 15h84', opacity: .18 }));
      action = tag('path', { d: 'M24 51h25V36h26V28', pathLength: 1, 'stroke-width': 5 });
      icon.append(action, tag('circle', { cx: 87, cy: 29, r: 3, class: 'fill' }));
    }
    const label = tag('text', { class: 'flow-node-title', 'text-anchor': 'middle', y: boxHeight / 2 - 33 });
    node.append(tag('title', {}, scene.title));
    const allChars = Array.from(scene.title);
    const perLine = Math.max(7, Math.floor(boxWidth / 24));
    const chars = allChars.length > perLine * 2 ? [...allChars.slice(0, perLine * 2 - 1), '…'] : allChars;
    const lines = [];
    for (let at = 0; at < chars.length; at += perLine) lines.push(chars.slice(at, at + perLine).join(''));
    const fontSize = Math.min(23, (boxHeight * .42) / Math.max(1, lines.length));
    label.setAttribute('font-size', fontSize);
    label.style.fontSize = fontSize + 'px';
    lines.forEach((line, j) => label.append(tag('tspan', { x: 0, dy: j ? fontSize + 3 : -((lines.length - 1) * (fontSize + 3) / 2) }, line)));
    node.append(icon, label); map.append(node);
    return { node, action };
  });
  const caption = html('div', 'flow-caption');
  const progress = html('div', 'flow-progress');
  const indexLabel = html('div', 'flow-index');
  film.append(top, heading, subtitle, map, caption, html('div', 'flow-credit', 'bluej 制作'), indexLabel, progress);
  root.replaceChildren(film);
  function seek(seconds) {
    const t = Math.max(0, Math.min(seconds, plan.duration));
    let sceneIndex = plan.scenes.findIndex(s => t < s.start + s.duration);
    if (sceneIndex < 0) sceneIndex = plan.scenes.length - 1;
    const scene = plan.scenes[sceneIndex];
    const local = Math.min(1, Math.max(0, (t - scene.start) / 1.2));
    // Animated strokes settle after 1.2s. Renderer can reuse identical later frames.
    const tick = Math.round(local * 15) / 15;
    nodes.forEach(({ node, action }, i) => {
      const active = i === sceneIndex - 1;
      node.classList.toggle('is-active', active);
      action.setAttribute('stroke-dasharray', '1');
      action.setAttribute('stroke-dashoffset', active ? 1 - tick : sceneIndex === 0 || i < sceneIndex - 1 ? 0 : 1);
    });
    routes.forEach((r, i) => r.setAttribute('stroke-dashoffset', sceneIndex > i + 2 ? 0 : sceneIndex === i + 2 ? 1 - tick : 1));
    const cue = scene.captions.find(c => t < c.end) || scene.captions.at(-1);
    const chars = Array.from(cue.text);
    caption.textContent = chars.length > 22 ? chars.slice(0, 22).join('') + '\n' + chars.slice(22).join('') : cue.text;
    // Coarse progress avoids unnecessary frame captures during static narration.
    const fraction = Math.floor(t / plan.duration * 100);
    progress.style.width = fraction + '%';
    indexLabel.textContent = sceneIndex === 0 ? '全图概览' : `${sceneIndex} / ${scenes.length} · ${scene.title}`;
    root.dataset.scene = String(sceneIndex);
    return `${sceneIndex}:${tick}:${cue.start}:${fraction}`;
  }
  seek(0);
  return { seek };
}
