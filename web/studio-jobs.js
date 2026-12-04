const API = '/zhiframe/api/studio';
const phases = ['structure', 'voice', 'rendering', 'muxing', 'validating'];
const phaseNames = { queued: '已进入制作队列', structure: '正在准备教程结构', voice: '正在准备讲解配音', rendering: '思维导图正在生长', muxing: '正在合成配音与画面', validating: '正在检查视频', ready: '你的动画，做好了。' };
const names = { male: '温润男声', female: '温柔女教师' };

export function createStudioProduction({ pausePreview }) {
  const $ = id => document.getElementById(id);
  let config, job, sending = false, timer, sequence = 0, videoId, previewingVoice;
  const audio = $('studio-voice-audio');
  const selected = () => document.querySelector('input[name="voice"]:checked').value;
  function stored(id) { try { if (id) localStorage.setItem('zhiframe.studioJob', id); else return localStorage.getItem('zhiframe.studioJob'); } catch (_) {} }
  async function api(path, options = {}) {
    let response;
    try { response = await fetch(API + path, { cache: 'no-store', credentials: 'same-origin', ...options, headers: { 'Content-Type': 'application/json', ...options.headers } }); }
    catch (_) { throw new Error('暂时无法连接知象。制作不会因关掉页面而取消，连接恢复后可继续查看。'); }
    let data;
    try { data = await response.json(); } catch (_) { data = null; }
    if (!response.ok) { const e = new Error(data?.error?.message || '这次操作没有完成，请稍后重试。'); e.status = response.status; throw e; }
    return data;
  }
  function stopAudition() {
    audio.pause(); previewingVoice = undefined;
    document.querySelectorAll('[data-audition]').forEach(n => { n.textContent = n.dataset.audition === 'male' ? '试听男声 ▷' : '试听女声 ▷'; });
  }
  function settings() {
    const voice = config?.voices.find(v => v.id === selected());
    $('selected-voice').textContent = names[selected()];
    $('studio-generate').disabled = sending || !voice?.ready;
    $('studio-generate').textContent = sending ? '正在开始…' : '开始生成动画 →';
    $('studio-config-note').textContent = voice?.ready ? config.notice : '这条完整配音尚未准备好，请选择可用声音。';
    document.querySelectorAll('[data-audition]').forEach(n => { n.disabled = !config?.voices.find(v => v.id === n.dataset.audition)?.ready; });
    document.querySelectorAll('input[name="voice"]').forEach(n => { n.disabled = sending || !config?.voices.find(v => v.id === n.value)?.ready; n.closest('label').querySelector('em').textContent = (n.value === 'male' ? '男声' : '女声') + (n.disabled && !sending ? ' · 待准备' : ''); });
    $('studio-last-job').hidden = !stored();
  }
  async function loadConfig() {
    try { config = await api('/config'); settings(); }
    catch (e) { $('studio-config-note').textContent = e.message; $('studio-generate').disabled = true; }
  }
  function urlJob(id, push = true) {
    const url = new URL(location.href);
    if (id) url.searchParams.set('job', id); else url.searchParams.delete('job');
    history[push ? 'pushState' : 'replaceState']({}, '', url);
  }
  function clearVideo() {
    const video = $('studio-result-video');
    video.pause(); video.removeAttribute('src'); video.load();
    $('studio-download').removeAttribute('href'); videoId = undefined;
  }
  function showSettings({ history = true } = {}) {
    ++sequence; clearTimeout(timer); stopAudition(); clearVideo();
    $('studio-settings-view').hidden = false; $('studio-job-view').hidden = true;
    if (history) urlJob(null);
    loadConfig(); $('studio-generate').focus({ preventScroll: true });
  }
  function showJobView() {
    pausePreview(); stopAudition(); $('studio-start-error').hidden = true;
    $('studio-settings-view').hidden = true; $('studio-job-view').hidden = false;
  }
  function render() {
    $('studio-retry').hidden = false;
    if (config?.pipeline && job.pipeline !== config.pipeline) {
      $('studio-job-view').classList.remove('is-completed');
      clearVideo(); $('studio-output').hidden = true; $('studio-job-orbit').hidden = true;
      $('studio-job-title').textContent = '这是一条旧版制作记录';
      $('studio-job-eyebrow').textContent = '制作流程已更新';
      $('studio-job-status').textContent = '请返回制作设置，生成六条完整内容。';
      $('studio-job-error').hidden = true; $('studio-frame-progress').hidden = true;
      return;
    }
    const failed = job.status === 'failed', complete = job.status === 'completed';
    $('studio-job-view').classList.toggle('is-completed', complete);
    $('studio-job-eyebrow').textContent = complete ? '完整动画 · 制作完成' : failed ? '动画制作 · 未完成' : '知象正在制作';
    const index = complete ? phases.length : phases.indexOf(job.phase);
    $('studio-job-title').textContent = failed ? '这次制作没有完成' : phaseNames[job.phase] || '正在制作完整动画';
    $('studio-job-subtitle').textContent = `${job.voice_label} · 思维导图 · 贪吃蛇教程`;
    $('studio-job-voice').textContent = job.voice_label;
    $('studio-job-status').textContent = failed ? '可以返回设置或重试制作。' : complete ? '完整配音与画面已合成，视频检查通过。' : job.phase === 'rendering' ? `正在绘制第 ${job.frames_done} / ${job.frames_total} 帧。` : phaseNames[job.phase];
    $('studio-job-orbit').hidden = complete || failed;
    document.querySelectorAll('#studio-job-stages li').forEach((node, i) => {
      const done = complete || i < index, current = !failed && i === index;
      node.className = done ? 'done' : failed && i === index ? 'failed' : current ? 'current' : '';
      node.querySelector('.stage-symbol').textContent = done ? '✓' : String(i + 1);
      node.querySelector('em').textContent = done ? '已完成' : failed && i === index ? '未完成' : current ? '进行中' : '等待中';
      if (current) node.setAttribute('aria-current', 'step'); else node.removeAttribute('aria-current');
    });
    $('studio-frame-progress').hidden = job.frames_done === 0 && job.phase !== 'rendering';
    $('studio-render-progress').max = job.frames_total;
    $('studio-render-progress').value = job.frames_done;
    $('studio-frame-count').textContent = `${job.frames_done} / ${job.frames_total} 帧`;
    $('studio-job-error').hidden = !failed;
    $('studio-job-error-copy').textContent = job.error || '';
    $('studio-output').hidden = !complete;
    if (complete && videoId !== job.id) {
      const url = `${API}/jobs/${encodeURIComponent(job.id)}/video`;
      $('studio-result-video').src = url;
      $('studio-download').href = url + '?download=true';
      $('studio-download').download = `zhiframe-complete-${job.voice}.mp4`;
      videoId = job.id;
    } else if (!complete && videoId) clearVideo();
  }
  async function poll(id, current) {
    if (current !== sequence) return;
    try {
      const result = await api('/jobs/' + encodeURIComponent(id));
      if (current !== sequence) return;
      if (result.job.id !== id) throw new Error('制作结果编号不一致，请重新打开。');
      job = result.job; render();
      if (['queued', 'running'].includes(job.status)) timer = setTimeout(() => poll(id, current), 700);
    } catch (e) {
      if (current !== sequence) return;
      $('studio-job-status').textContent = e.message;
      if (e.status === 404 || e.status === 422) {
        clearVideo(); $('studio-output').hidden = true; $('studio-job-orbit').hidden = true;
        $('studio-job-title').textContent = '没有找到这次制作';
      } else timer = setTimeout(() => poll(id, current), 1800);
    }
  }
  async function open(id, { push = true } = {}) {
    if (!/^[a-f0-9-]{36}$/.test(id)) { showSettings({ history: false }); return; }
    const current = ++sequence; clearTimeout(timer); showJobView(); clearVideo();
    $('studio-output').hidden = true; $('studio-job-error').hidden = true;
    $('studio-job-title').textContent = '正在读取制作状态';
    if (push) urlJob(id);
    stored(id); await poll(id, current);
  }
  async function start({ redo = false, voice = selected() } = {}) {
    if (sending || !config?.voices.find(v => v.id === voice)?.ready) return;
    sending = true; settings(); stopAudition(); $('studio-start-error').hidden = true;
    const current = ++sequence; clearTimeout(timer);
    try {
      const result = await api('/jobs', { method: 'POST', body: JSON.stringify({ template: 'mindmap', voice, sample_digest: config.sample_digest, redo }) });
      if (current !== sequence) return;
      job = result.job; stored(job.id); urlJob(job.id); showJobView(); render();
      $('studio-job-view').focus({ preventScroll: true }); window.scrollTo({ top: 0 });
      if (['queued', 'running'].includes(job.status)) timer = setTimeout(() => poll(job.id, current), 350);
    } catch (e) {
      if (current !== sequence) return;
      if (!$('studio-job-view').hidden) {
        $('studio-job-status').textContent = e.message;
      } else { $('studio-start-error').textContent = e.message; $('studio-start-error').hidden = false; }
    } finally { sending = false; settings(); }
  }
  document.querySelectorAll('input[name="voice"]').forEach(n => n.addEventListener('change', () => { stopAudition(); settings(); }));
  document.querySelectorAll('[data-audition]').forEach(button => button.addEventListener('click', async () => {
    const voice = button.dataset.audition;
    if (previewingVoice === voice && !audio.paused) { stopAudition(); return; }
    pausePreview(); stopAudition(); previewingVoice = voice;
    audio.src = `${API}/voices/${voice}/audio`;
    try { await audio.play(); if (previewingVoice === voice) button.textContent = '暂停试听 Ⅱ'; }
    catch (_) { stopAudition(); $('studio-config-note').textContent = '试听未能播放，请检查本机音轨或重试。'; }
  }));
  audio.addEventListener('ended', stopAudition);
  $('studio-result-video').addEventListener('error', () => {
    if (job?.status !== 'completed' || !videoId) return;
    $('studio-job-error-copy').textContent = '视频未能加载。请检查本机文件或点击重试制作。';
    $('studio-job-error').hidden = false;
  });
  $('studio-generate').addEventListener('click', () => start({ redo: true }));
  $('studio-back').addEventListener('click', () => showSettings());
  $('studio-change-voice').addEventListener('click', () => showSettings());
  $('studio-redo').addEventListener('click', () => start({ redo: true, voice: job.voice }));
  $('studio-retry').addEventListener('click', () => start({ redo: true, voice: job.voice }));
  $('studio-last-job').addEventListener('click', () => { if (stored()) open(stored()); });
  window.addEventListener('popstate', () => { const id = new URL(location.href).searchParams.get('job'); id ? open(id, { push: false }) : showSettings({ history: false }); });
  window.addEventListener('pagehide', () => { clearTimeout(timer); stopAudition(); });
  return { async init() {
    await loadConfig();
    const id = new URL(location.href).searchParams.get('job');
    if (id) await open(id, { push: false });
  } };
}
