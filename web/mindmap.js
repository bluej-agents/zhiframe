// Deterministic, data-driven SVG growth. Used by the review page and local MP4 worker.
export function mountMindmap(root, plan) {
  const NS = 'http://www.w3.org/2000/svg';
  const svg = (tag, attrs = {}, text) => {
    const node = document.createElementNS(NS, tag);
    Object.entries(attrs).forEach(([name, value]) => node.setAttribute(name, value));
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const el = (tag, cls, text) => { const n = document.createElement(tag); n.className = cls; if (text !== undefined) n.textContent = text; return n; };
  const film = el('main', 'mindmap-film');
  const top = el('header', 'mindmap-top');
  top.append(el('span', 'mindmap-brand', '知象'), el('span', '', '一份资料 · 逐步看清轮廓'));
  const stage = svg('svg', { viewBox: '0 0 1280 720', class: 'mindmap-stage', role: 'img', 'aria-label': plan.title + '的思维导图' });
  const defs = svg('defs');
  const gradient = svg('radialGradient', { id: 'root-halo' });
  gradient.append(svg('stop', { offset: 0, 'stop-color': '#bde3a4', 'stop-opacity': .12 }), svg('stop', { offset: 1, 'stop-color': '#bde3a4', 'stop-opacity': 0 }));
  defs.append(gradient); stage.append(defs);
  const tree = svg('g', { id: 'mindmap-tree' }); stage.append(tree);
  const rootGroup = svg('g', { id: 'mindmap-root' });
  rootGroup.append(svg('circle', { cx: 203, cy: 355, r: 130, fill: 'url(#root-halo)' }));
  rootGroup.append(svg('circle', { cx: 203, cy: 355, r: 81, fill: 'none', stroke: '#72996c', 'stroke-width': 1, opacity: .35 }));
  const emblem = svg('g', { transform: 'translate(173 302)', stroke: '#c2e4aa', 'stroke-width': 3, fill: 'none', 'stroke-linecap': 'round', 'stroke-linejoin': 'round' });
  emblem.append(svg('path', { d: 'M8 0h31l13 13v38H8Z' }), svg('path', { d: 'M39 0v13h13M18 24h23M18 34h23M18 44h14' }));
  rootGroup.append(emblem);
  const rootTitle = svg('text', { x: 203, y: 393, 'text-anchor': 'middle', class: 'mindmap-root-title' });
  const chars = Array.from(plan.title);
  rootTitle.append(svg('tspan', { x: 203, dy: 0 }, chars.slice(0, 3).join('')), svg('tspan', { x: 203, dy: 40 }, chars.slice(3).join('')));
  // The outline is never a row of cards; labels sit directly on growing branches.
  rootGroup.append(rootTitle, svg('text', { x: 203, y: 474, 'text-anchor': 'middle', class: 'mindmap-root-note' }, '教程第 3–5 节'));
  tree.append(rootGroup);
  const paths = [], reveals = [], motions = [];
  const addPath = (parent, d, color, width, start, duration, opacity = 1) => {
    const p = svg('path', { d, stroke: color, 'stroke-width': width, class: 'mindmap-edge', opacity, pathLength: 1, 'stroke-dasharray': 1 });
    parent.append(p); paths.push({ node: p, start, duration }); return p;
  };
  const reveal = (node, start, duration = .6) => { reveals.push({ node, start, duration }); return node; };
  const positions = [177, 361, 545];
  plan.branches.slice(0, 3).forEach((branch, index) => {
    const y = positions[index], color = branch.color;
    const group = svg('g', { id: 'branch-' + branch.id, 'data-branch': branch.id });
    tree.append(group);
    addPath(group, `M290 355C360 355 350 ${y} 434 ${y}H610`, color, 3, branch.start, 1.1, .85);
    const label = svg('text', { x: 448, y: y - 20, fill: color, class: 'mindmap-branch-label' }, branch.label);
    group.append(reveal(label, branch.start + .65));
    group.append(reveal(svg('circle', { cx: 434, cy: y, r: 4, fill: color }), branch.start + .52));
    const leafYs = [y - 40, y + 50];
    branch.leaves.slice(0, 2).forEach((leaf, leafIndex) => {
      const ly = leafYs[leafIndex];
      const leafGroup = svg('g', { id: 'leaf-' + leaf.id, 'data-leaf': leaf.id }); group.append(leafGroup);
      addPath(leafGroup, `M610 ${y}C662 ${y} 665 ${ly} 722 ${ly}H776`, color, 1.7, leaf.start, .78, .65);
      const content = svg('g'); leafGroup.append(reveal(content, leaf.start + .35, .6));
      content.append(svg('circle', { cx: 779, cy: ly, r: 3, fill: color }));
      content.append(svg('text', { x: 798, y: ly - 10, class: 'mindmap-leaf-label' }, leaf.label));
      content.append(svg('text', { x: 798, y: ly + 18, class: 'mindmap-detail' }, leaf.detail));
      const icon = svg('g', { transform: `translate(1104 ${ly - 34})`, stroke: color, 'stroke-width': 1.8, fill: 'none', 'stroke-linecap': 'round', 'stroke-linejoin': 'round' });
      content.append(icon);
      if (leaf.icon === 'game') {
        icon.append(svg('rect', { x: 0, y: 0, width: 62, height: 48, rx: 7, stroke: '#54775e' }));
        icon.append(svg('path', { d: 'M12 7v34m12-34v34m12-34v34m12-34v34M7 15h48M7 27h48M7 39h48', opacity: .18 }));
        addPath(icon, 'M12 34h18V22h15V11', color, 5, leaf.start + .6, .9);
        icon.append(svg('circle', { cx: 52, cy: 11, r: 2.5, fill: color, stroke: 'none' }));
      } else if (leaf.icon === 'annotate') {
        icon.append(svg('rect', { x: 0, y: 0, width: 62, height: 48, rx: 6, stroke: '#517b75' }), svg('path', { d: 'M0 11h62M8 5h1m4 0h1M8 23h19m-19 9h13', opacity: .45 }));
        const box = svg('rect', { x: 31, y: 18, width: 23, height: 21, rx: 3, pathLength: 1, 'stroke-dasharray': 1 });
        icon.append(box); paths.push({ node: box, start: leaf.start + .7, duration: .9 });
        const cursor = svg('path', { d: 'm49 35 12 9-6 1-2 6Z', fill: color, stroke: 'none' });
        icon.append(cursor); motions.push({ node: cursor, start: leaf.start + .5, kind: 'cursor' });
      } else if (leaf.icon === 'voice') {
        [10, 22, 35, 48, 59].forEach((x, j) => {
          const h = [8, 22, 36, 22, 12][j];
          const line = svg('path', { d: `M${x} 25v${h / 2}m0 ${-h / 2}v${-h / 2}` }); icon.append(line);
          motions.push({ node: line, start: leaf.start + .5, kind: 'wave', index: j });
        });
      } else if (leaf.icon === 'rules') {
        icon.append(svg('path', { d: 'M8 1h43v49H8Z', opacity: .45 }));
        addPath(icon, 'm16 13 3 3 6-7m7 4h12m-28 13 3 3 6-7m7 4h12m-28 13 3 3 6-7m7 4h12', color, 1.8, leaf.start + .55, .9);
      } else if (leaf.icon === 'rebuild') {
        icon.append(svg('rect', { x: 0, y: 0, width: 62, height: 48, rx: 6, stroke: '#947e54' }));
        const before = svg('g'); before.append(svg('path', { d: 'M8 12h18v27H8ZM33 12h20m-20 9h14m-14 9h20', opacity: .5 })); icon.append(before);
        const after = svg('g'); after.append(svg('rect', { x: 8, y: 8, width: 46, height: 10, rx: 2, fill: color, opacity: .8, stroke: 'none' }), svg('path', { d: 'M8 24h46M8 32h30M8 40h39' })); icon.append(after);
        motions.push({ node: after, other: before, start: leaf.start + .6, kind: 'rebuild' });
      } else {
        icon.append(svg('rect', { x: 0, y: 0, width: 62, height: 48, rx: 6, opacity: .5 }), svg('path', { d: 'M0 11h62M20 23l15 8-15 8Z' }));
        const check = svg('path', { d: 'm43 39 5 5 10-13', pathLength: 1, 'stroke-dasharray': 1 }); icon.append(check); paths.push({ node: check, start: leaf.start + .6, duration: .6 });
      }
    });
  });
  const bottom = el('div', 'mindmap-bottom', 'bluej 制作');
  const stageLabel = el('span', '', '从一个主题开始'); bottom.append(stageLabel);
  const time = el('div', 'mindmap-time', '15 秒 · 画面样片');
  film.append(top, stage, bottom, time); root.replaceChildren(film);
  const progress = (t, start, duration) => Math.max(0, Math.min(1, (t - start) / duration));
  const ease = p => 1 - (1 - p) ** 3;
  function seek(seconds) {
    const t = Math.max(0, Math.min(seconds, plan.duration));
    rootGroup.setAttribute('opacity', progress(t, .1, .65));
    paths.forEach(({ node, start, duration }) => node.setAttribute('stroke-dashoffset', 1 - ease(progress(t, start, duration))));
    reveals.forEach(({ node, start, duration }) => {
      const p = ease(progress(t, start, duration));
      node.setAttribute('opacity', p); node.setAttribute('transform', `translate(${(1 - p) * -9} 0)`);
    });
    motions.forEach(({ node, other, start, kind, index = 0 }) => {
      const p = progress(t, start, 1.1);
      if (kind === 'cursor') node.setAttribute('transform', `translate(${(1 - ease(p)) * 19} ${(1 - ease(p)) * 12})`);
      if (kind === 'wave') {
        const scale = p > 0 && p < 1 ? .5 + .5 * Math.sin(p * Math.PI * 3 + index * .8) ** 2 : 1;
        node.setAttribute('transform', `translate(0 25) scale(1 ${scale}) translate(0 -25)`);
      }
      if (kind === 'rebuild') { node.setAttribute('opacity', p); other.setAttribute('opacity', 1 - p); node.setAttribute('transform', `translate(0 ${(1 - ease(p)) * 9})`); }
    });
    const overview = ease(progress(t, 12.8, 1.0));
    const scale = 1.015 - overview * .015;
    tree.setAttribute('transform', `translate(${640 * (1 - scale)} ${360 * (1 - scale)}) scale(${scale})`);
    stageLabel.textContent = t < 1.4 ? '从一个主题开始' : t < 5.1 ? '主线一 · 构建首版' : t < 9 ? '主线二 · 定点调整' : t < 12.8 ? '主线三 · 按规则重建' : '整份教程的轮廓，逐步清晰';
    root.dataset.time = t.toFixed(3);
    return Math.min(13.8, Math.round(t * 30) / 30).toFixed(3);
  }
  seek(0);
  return { seek };
}
