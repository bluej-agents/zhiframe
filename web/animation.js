export function createFlowGeneration(panel, api) {
  const $ = id => panel.querySelector('#' + id);
  let project, config, dirty = false, locked = false, timer, version = 0, job = null, sending = false;
  let loadedJob = null;
  function eligible() { return project?.status === 'confirmed' && !dirty; }
  function checkedJob(value, id, revision) {
    if (value && (value.project_id !== id || value.revision !== revision)) {
      throw new Error('确认版本已变化，请从最近资料重新打开项目。');
    }
    return value;
  }
  function render() {
    panel.hidden = !project?.draft;
    $('flow-generate').disabled = !eligible() || locked || sending || job?.status === 'running';
    $('flow-generate').textContent = sending ? '正在开始…' : job?.status === 'failed' ? '重试生成' : job?.status === 'completed' ? '生成／复用所选版本' : '生成动画';
    $('flow-voice').disabled = locked || sending || job?.status === 'running';
    $('flow-voiced-option').disabled = !config?.animation?.speech_ready;
    $('flow-voice-note').textContent = config?.animation?.speech_ready
      ? '温润男声已配置。选择配音后会将确认内容发送至 MiniMax，API 调用可能产生费用。'
      : '温润男声待配置 · 当前生成无声动画，不调用配音服务。';
    if (!config?.animation?.speech_ready) $('flow-voice').value = 'silent';
    let message = !eligible() ? '先保存修改并确认内容，再生成当前版本的动画。' : '内容已确认。新版制作页可查看模板与男女配音选择；下方保留早期全图生成试验。';
    if (eligible() && job?.status === 'running') {
      message = job.phase.startsWith('speech:') ? '正在生成温润男声配音 · ' + job.phase.slice(7)
        : job.phase === 'rendering' ? '正在制作全图动画，可以离开页面，稍后回来查看。' : '已加入制作队列…';
    }
    if (eligible() && job?.status === 'failed') message = job.error;
    if (eligible() && job?.status === 'completed') message = job.voiced ? '动画已完成 · 温润男声。字幕按段内字数分配，时点仍需试听核对。' : '无声动画已完成 · 可预览和下载，配音待配置。';
    $('flow-status').textContent = message;
    $('flow-status').className = job?.status === 'failed' ? 'inline-error' : 'muted';
    $('flow-spinner').hidden = !eligible() || job?.status !== 'running';
    const showVideo = eligible() && job?.status === 'completed';
    $('flow-result').hidden = !showVideo;
    const video = $('flow-video');
    if (showVideo && loadedJob !== job.id) {
      const url = `/zhiframe/api/projects/${encodeURIComponent(project.id)}/animation/${encodeURIComponent(job.id)}/video`;
      video.src = url;
      $('flow-download').href = url + '?download=true';
      loadedJob = job.id;
    } else if (!showVideo && loadedJob) {
      video.pause(); video.removeAttribute('src'); video.load(); loadedJob = null;
    }
  }
  async function poll() {
    clearTimeout(timer);
    if (!eligible()) return;
    const id = project.id, revision = project.revision, current = ++version;
    try {
      const result = await api(`/projects/${encodeURIComponent(id)}/animation`);
      if (current !== version || id !== project?.id || revision !== project.revision || !eligible()) return;
      job = checkedJob(result.animation, id, revision);
      render();
      if (job?.status === 'running') timer = setTimeout(poll, 1500);
    } catch (error) {
      if (current !== version || id !== project?.id) return;
      const retry = job?.status === 'running';
      job = { status: 'failed', error: error.message }; render();
      if (retry) timer = setTimeout(poll, 3500);
    }
  }
  async function generate({ automatic = false } = {}) {
    if (!eligible() || sending || locked || job?.status === 'running') return;
    const id = project.id, revision = project.revision;
    const current = ++version;
    clearTimeout(timer);
    sending = true; render();
    try {
      const result = await api(`/projects/${encodeURIComponent(id)}/animation`, {
        method: 'POST', body: JSON.stringify({ revision, voiced: !automatic && $('flow-voice').value === 'voiced' }),
      });
      if (current !== version || id !== project?.id || revision !== project.revision) return;
      job = checkedJob(result.animation, id, revision);
    } catch (error) {
      if (current !== version || id !== project?.id) return;
      job = { status: 'failed', error: error.message };
    } finally {
      sending = false;
      render();
      if (current === version && job?.status === 'running') timer = setTimeout(poll, 1200);
    }
  }
  $('flow-generate').addEventListener('click', () => generate());
  $('flow-voice').addEventListener('change', render);
  window.addEventListener('focus', poll);
  return {
    update(nextProject, nextConfig, isDirty, isLocked) {
      const changed = project?.id !== nextProject?.id || project?.revision !== nextProject?.revision;
      const wasDirty = dirty;
      project = nextProject; config = nextConfig; dirty = isDirty; locked = isLocked;
      if (changed) { ++version; clearTimeout(timer); job = null; }
      if (dirty) { ++version; clearTimeout(timer); }
      render();
      if (eligible() && (changed || wasDirty)) poll();
    },
  };
}
