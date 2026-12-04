const $ = id => document.getElementById(id);
const frame = $('mindmap-frame');
let ready = false, playing = false, time = 0, startedAt = 0, raf, duration = 0;
function clock(t) { const seconds = Math.floor(t); return String(Math.floor(seconds / 60)).padStart(2, '0') + ':' + String(seconds % 60).padStart(2, '0'); }
function seek(t) {
  time = Math.max(0, Math.min(duration, t));
  frame.contentWindow.postMessage({ type: 'mindmap-seek', time }, location.origin);
  $('sample-seek').value = time;
  $('sample-clock').textContent = clock(time) + ' / ' + clock(duration);
}
function pause() {
  playing = false; cancelAnimationFrame(raf);
  $('toggle-sample').textContent = time >= duration ? '重播' : '播放';
  $('screen-play').hidden = time > 0 && time < duration;
  $('play-sample').textContent = time >= duration ? '再看一次完整预览 ↻' : '播放完整预览 →';
}
function tick(now) {
  if (!playing) return;
  seek((now - startedAt) / 1000);
  if (time >= duration) { pause(); $('sample-message').textContent = '画面样片播放完毕。可以拖动进度，检查分支怎样展开。'; return; }
  raf = requestAnimationFrame(tick);
}
function play({ restart = false } = {}) {
  if (!ready) return;
  if (restart || time >= duration) seek(0);
  playing = true; startedAt = performance.now() - time * 1000;
  $('toggle-sample').textContent = '暂停'; $('screen-play').hidden = true;
  $('play-sample').textContent = '从头播放完整预览 ↻';
  $('sample-message').textContent = '正在播放画面样片 · 无配音。';
  cancelAnimationFrame(raf); raf = requestAnimationFrame(tick);
}
window.addEventListener('message', event => {
  if (event.origin !== location.origin || event.source !== frame.contentWindow) return;
  if (event.data?.type === 'mindmap-ready') {
    if (typeof event.data.duration !== 'number' || !Number.isFinite(event.data.duration) || event.data.duration <= 0 || event.data.duration > 612) return;
    duration = event.data.duration; $('sample-seek').max = duration;
    $('sample-clock').textContent = clock(0) + ' / ' + clock(duration);
    ready = true;
    for (const id of ['play-sample', 'screen-play', 'toggle-sample', 'sample-seek']) $(id).disabled = false;
    $('play-sample').textContent = '播放完整预览 →';
    $('sample-message').textContent = '画面样片已准备好，可以播放。';
  }
  if (event.data?.type === 'mindmap-error') $('sample-message').textContent = '样片未能加载，请刷新重试。';
});
$('play-sample').addEventListener('click', () => { play({ restart: true }); frame.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'center' }); });
$('screen-play').addEventListener('click', () => play());
$('toggle-sample').addEventListener('click', () => playing ? pause() : play());
$('sample-seek').addEventListener('input', () => { pause(); seek(Number($('sample-seek').value)); });
$('sample-fullscreen').addEventListener('click', async () => {
  try { if (!playing) play(); await frame.parentElement.requestFullscreen(); }
  catch (_) { $('sample-message').textContent = '当前浏览器未能放大，仍可在页面内播放样片。'; }
});
document.addEventListener('visibilitychange', () => { if (document.hidden) pause(); });
window.addEventListener('pagehide', pause);
const studioModule = new URL('./studio-jobs.js', import.meta.url);
studioModule.search = new URL(import.meta.url).search;
const { createStudioProduction } = await import(studioModule.href);
createStudioProduction({ pausePreview: pause }).init();
