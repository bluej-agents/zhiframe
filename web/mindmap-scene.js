const sceneModule = new URL('./mindmap-complete.js', import.meta.url);
sceneModule.search = new URL(import.meta.url).search;
const { mountCompleteMindmap } = await import(sceneModule.href);
const root = document.getElementById('mindmap-root-container');
root.style.transformOrigin = 'top left';
function resize() {
  const scale = Math.min(innerWidth / 1280, innerHeight / 720);
  root.style.position = 'absolute';
  root.style.left = `${(innerWidth - 1280 * scale) / 2}px`;
  root.style.top = `${(innerHeight - 720 * scale) / 2}px`;
  root.style.transform = `scale(${scale})`;
}
try {
  const response = await fetch('/zhiframe/api/mindmap-demo', { cache: 'no-store' });
  if (!response.ok) throw new Error('load_failed');
  const plan = await response.json();
  const map = mountCompleteMindmap(root, plan);
  // Use the complete outline as the poster; playback explicitly restarts at zero.
  map.seek(plan.duration); resize(); window.addEventListener('resize', resize);
  window.addEventListener('message', event => {
    if (event.origin !== location.origin || event.source !== parent || event.data?.type !== 'mindmap-seek') return;
    const time = event.data.time;
    if (typeof time === 'number' && Number.isFinite(time)) map.seek(time);
  });
  parent.postMessage({ type: 'mindmap-ready', duration: plan.duration }, location.origin);
} catch (_) {
  root.textContent = '样片暂时未能加载，请刷新后重试。';
  parent.postMessage({ type: 'mindmap-error' }, location.origin);
}
