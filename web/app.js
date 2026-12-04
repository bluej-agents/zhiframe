import { createAnimationPreview } from './preview.js';
const mindmapModule = new URL('./mindmap-preview.js', import.meta.url);
mindmapModule.search = new URL(import.meta.url).search;
const { createMindmapPreview } = await import(mindmapModule.href);

(() => {
  'use strict';
  const API = '/zhiframe/api';
  const STORAGE_KEY = 'zhiframe.currentProjectId';
  const $ = id => document.getElementById(id);
  const labels = { uploaded: '资料已读取', distilling: '提炼中', awaiting_review: '等待确认', confirmed: '已确认', failed: '提炼未完成' };
  const state = { config: null, project: null, projects: [], dirty: false, operation: null, selection: 0, polling: null, pollVersion: 0, configTimer: null, editor: 'overview' };
  const sourceElements = new Map();
  const directoryButtons = new Map();
  let sourceOrigin;
  const preview = createAnimationPreview($('animation-preview'));
  const mindmap = createMindmapPreview($('mindmap-preview'), api);
  let knowledgePreview;
  let creation;
  let noticeTimer;

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function remember(id) { try { if (id) localStorage.setItem(STORAGE_KEY, id); else localStorage.removeItem(STORAGE_KEY); } catch (_) {} }
  function remembered() { try { return localStorage.getItem(STORAGE_KEY); } catch (_) { return null; } }
  function notice(message, kind = 'error', clearAfter = 0) {
    clearTimeout(noticeTimer);
    $('notice').textContent = message;
    $('notice').className = 'notice ' + kind;
    $('notice').hidden = !message;
    if (clearAfter) noticeTimer = setTimeout(() => { $('notice').hidden = true; }, clearAfter);
  }

  async function api(path, options = {}) {
    const headers = { Accept: 'application/json', ...(options.headers || {}) };
    if (options.body && !(options.body instanceof FormData)) headers['Content-Type'] = 'application/json';
    let response;
    try { response = await fetch(API + path, { credentials: 'same-origin', ...options, headers }); }
    catch (_) { throw new Error('暂时无法连接知象，请检查本地服务是否仍在运行。'); }
    let payload;
    try { payload = await response.json(); } catch (_) { payload = null; }
    if (!response.ok) {
      const message = payload?.error?.message || (typeof payload?.detail === 'string' ? payload.detail : '这次操作没有完成，请稍后重试。');
      const error = new Error(message);
      error.status = response.status;
      error.code = payload?.error?.code;
      throw error;
    }
    return payload;
  }

  function modelReady() { return Boolean(state.config?.model_ready); }
  function isBusy() { return Boolean(state.operation) || state.project?.status === 'distilling'; }
  function updateActions() {
    const p = state.project;
    const locked = isBusy();
    $('choose-file').disabled = Boolean(state.operation);
    $('new-project').disabled = Boolean(state.operation) || !p;
    $('recent-select').disabled = Boolean(state.operation);
    $('file-input').disabled = Boolean(state.operation);
    $('choose-file').firstChild.textContent = state.operation === 'upload' ? '正在读取… ' : '选择资料 ';
    $('distill').disabled = locked || !p || !modelReady();
    $('configure-model').hidden = modelReady();
    $('model-setup').hidden = !state.config || modelReady();
    $('save-draft').disabled = locked || !p?.draft || !state.dirty;
    $('confirm-draft').disabled = locked || !p?.draft || state.dirty || p.status === 'confirmed';
    document.querySelectorAll('#draft-form input, #draft-form textarea').forEach(input => { input.disabled = locked; });
    $('save-state').textContent = state.dirty ? '有未保存的修改' : p?.draft ? '已保存' : '';
    $('save-state').className = 'save-state' + (state.dirty ? ' dirty' : '');
    if (state.operation === 'save') $('save-state').textContent = '正在保存…';
    if (state.operation === 'confirm') $('save-state').textContent = '正在确认…';
    $('confirmed-note').hidden = p?.status !== 'confirmed' || state.dirty;
    $('open-preview').disabled = locked;
    $('open-mindmap').disabled = locked;
    $('open-groups').disabled = locked;
    $('open-creation').disabled = locked;
    $('open-mindmap').textContent = state.operation === 'mindmap' ? '正在读取确认内容…' : '预览这份资料的思维导图 →';
    $('open-preview').firstChild.textContent = state.operation === 'preview' ? '正在读取… ' : '预览知识卡片 ';
    $('confirm-draft').firstChild.textContent = state.operation === 'confirm' ? '正在确认… ' : p?.status === 'confirmed' && !state.dirty ? '已确认 ' : '确认内容 ';
    $('editor-help').textContent = state.dirty
      ? p?.status === 'confirmed' ? '保存修改后，需要重新确认这份内容。' : '有修改尚未保存，请先保存再确认。'
      : p?.status === 'confirmed' ? '需要调整？直接编辑，保存后重新确认。' : '检查原文依据，确认你希望保留的内容。';
    if (p && p.status !== 'distilling') {
      $('distill-description').textContent = modelReady()
        ? '提炼后，你可以检查每条内容的原文依据，再进行编辑。'
        : '资料已读取。请先配置你自己的 DeepSeek API Key，再开始提炼；资料会保留在本机。';
    }
    renderReview();
  }

  function renderConfig() {
    const ready = modelReady();
    $('model-status').className = 'model-status ' + (ready ? 'ready' : 'offline');
    $('model-status').lastElementChild.textContent = ready ? 'DeepSeek 已配置 · 未联网验证' : 'DeepSeek 待配置';
    updateActions();
  }
  async function loadConfig() {
    try { state.config = await api('/config'); renderConfig(); }
    catch (_) { $('model-status').className = 'model-status offline'; $('model-status').lastElementChild.textContent = '服务暂时未连接'; updateActions(); }
    clearTimeout(state.configTimer);
    if (!modelReady()) state.configTimer = setTimeout(loadConfig, 10000);
  }

  function relativeDate(value) {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return '';
    const diff = Math.max(0, Date.now() - date.getTime());
    if (diff < 60000) return '刚刚';
    if (diff < 3600000) return Math.floor(diff / 60000) + ' 分钟前';
    if (diff < 86400000) return Math.floor(diff / 3600000) + ' 小时前';
    return date.toLocaleDateString('zh-CN', { month: 'numeric', day: 'numeric' });
  }
  function renderRecent() {
    const list = $('recent-projects');
    const picker = $('recent-select');
    $('project-switcher').hidden = !state.projects.length;
    picker.replaceChildren(new Option('选择一份资料', ''));
    state.projects.forEach(project => picker.append(new Option((project.title || project.filename) + ' · ' + (labels[project.status] || project.status), project.id)));
    picker.value = state.project?.id || '';
    list.replaceChildren();
    if (!state.projects.length) { list.append(element('p', 'muted small', '还没有资料，上传后会保存在这里。')); return; }
    state.projects.forEach(project => {
      const button = element('button', 'recent-item' + (state.project?.id === project.id ? ' selected' : ''));
      button.type = 'button';
      button.setAttribute('aria-current', state.project?.id === project.id ? 'true' : 'false');
      button.append(element('span', 'recent-name', project.title || project.filename));
      const meta = element('span', 'recent-meta');
      meta.append(element('span', '', labels[project.status] || project.status), element('time', '', relativeDate(project.updated_at)));
      button.append(meta);
      button.addEventListener('click', () => selectProject(project.id));
      list.append(button);
    });
  }
  async function loadProjects(quiet = false) {
    try { const result = await api('/projects'); state.projects = result.projects || []; renderRecent(); }
    catch (error) { if (!quiet) notice(error.message); }
  }

  function renderProgress() {
    const p = state.project;
    let active = !p ? 0 : p.status === 'uploaded' || p.status === 'failed' && !p.draft || p.status === 'distilling' ? 1 : 2;
    ['upload', 'distill', 'confirm'].forEach((name, index) => {
      const node = $('progress-' + name);
      node.className = index === active ? 'active' : index < active ? 'done' : '';
      if (index === active) node.setAttribute('aria-current', 'step'); else node.removeAttribute('aria-current');
    });
  }

  function renderSource(project) {
    const units = project.source?.units || [];
    sourceElements.clear();
    const container = $('source-units');
    container.replaceChildren();
    units.forEach(unit => {
      const article = element('article', 'source-unit');
      article.tabIndex = -1;
      article.append(element('h4', '', unit.location), element('p', '', unit.text));
      sourceElements.set(unit.id, article);
      container.append(article);
    });
    $('source-count').textContent = units.length + ' 处原文';
  }
  function openSource(origin = document.activeElement) {
    sourceOrigin = origin;
    $('source-panel').hidden = false;
    $('source-panel').closest('.layout').classList.add('source-open');
    $('open-source').setAttribute('aria-expanded', 'true');
    $('source-details').open = true;
  }
  function closeSource(restoreFocus = true) {
    $('source-panel').hidden = true;
    $('source-panel').closest('.layout').classList.remove('source-open');
    $('open-source').setAttribute('aria-expanded', 'false');
    if (restoreFocus) {
      const target = sourceOrigin?.isConnected && sourceOrigin.getClientRects().length ? sourceOrigin : $('open-source');
      target.focus({ preventScroll: true });
      target.scrollIntoView({ block: 'nearest' });
    }
    sourceOrigin = null;
    fitTextareas();
  }
  function goToSource(id) {
    const target = sourceElements.get(id);
    if (!target) { notice('这条原文位置暂时无法找到，请展开资料核对。'); return; }
    openSource();
    sourceElements.forEach(node => node.classList.toggle('is-cited', node === target));
    target.focus({ preventScroll: true });
    const container = $('source-units');
    container.scrollTo({ top: container.scrollTop + target.getBoundingClientRect().top - container.getBoundingClientRect().top - 8, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
    if (matchMedia('(max-width: 1199px)').matches) $('source-panel').scrollIntoView({ block: 'start' });
  }
  function createField(labelText, id, value, options = {}) {
    const wrapper = element('div', 'field');
    const label = element('label', '', labelText);
    label.htmlFor = id;
    const input = element(options.textarea ? 'textarea' : 'input');
    input.id = id;
    input.value = value;
    input.required = true;
    input.maxLength = options.maxLength;
    if (options.textarea) input.rows = 4; else input.type = 'text';
    wrapper.append(label, input);
    return wrapper;
  }
  function fitTextareas() {
    if ($('draft-panel').hidden) return;
    document.querySelectorAll('#draft-form textarea').forEach(input => {
      if (!input.getClientRects().length) return;
      input.style.height = 'auto';
      input.style.height = Math.min(560, input.scrollHeight + 2) + 'px';
    });
  }
  function editorKeys() { return ['overview', ...(state.project?.draft?.sections || []).map(section => section.id), 'review']; }
  function selectEditor(key, focus = false) {
    const keys = editorKeys();
    state.editor = keys.includes(key) ? key : 'overview';
    const index = keys.indexOf(state.editor);
    $('draft-overview').hidden = state.editor !== 'overview';
    $('content-review').hidden = state.editor !== 'review';
    const sections = Array.from($('draft-sections').children);
    sections.forEach(article => { article.hidden = article.dataset.sectionId !== state.editor; });
    $('draft-sections').hidden = !sections.some(article => !article.hidden);
    directoryButtons.forEach((button, id) => {
      if (id === state.editor) button.setAttribute('aria-current', 'true'); else button.removeAttribute('aria-current');
    });
    $('draft-heading').textContent = directoryButtons.get(state.editor)?.textContent || '标题与概述';
    $('editor-position').textContent = (index + 1) + ' / ' + keys.length;
    $('editor-previous').disabled = index <= 0;
    $('editor-next').disabled = index >= keys.length - 1;
    fitTextareas();
    if (focus) {
      const target = state.editor === 'review' ? $('review-draft') : state.editor === 'overview' ? $('draft-title') : sections.find(article => !article.hidden)?.querySelector('input');
      if (target && !target.disabled) target.focus({ preventScroll: true });
      $('draft-heading').scrollIntoView({ block: 'nearest' });
    }
  }
  function renderDirectory(project) {
    const nav = $('draft-navigation');
    nav.replaceChildren(); directoryButtons.clear();
    const entries = [['overview', '标题与概述'], ...project.draft.sections.map((section, index) => [section.id, String(index + 1).padStart(2, '0') + ' ' + section.title]), ['review', '内容核对']];
    entries.forEach(([key, title]) => {
      const button = element('button', 'directory-item', title);
      button.type = 'button'; button.dataset.editorKey = key;
      button.addEventListener('click', () => selectEditor(key, true));
      directoryButtons.set(key, button); nav.append(button);
    });
    $('directory-count').textContent = project.draft.sections.length + ' 条重点';
    selectEditor(state.editor);
  }
  function renderDraft(project) {
    const draft = project.draft;
    if (!draft) return;
    $('draft-title').value = draft.title;
    $('draft-summary').value = draft.summary;
    const container = $('draft-sections');
    container.replaceChildren();
    draft.sections.forEach((section, index) => {
      const article = element('article', 'content-section');
      article.dataset.sectionId = section.id;
      article.append(element('span', 'section-number', '重点 ' + String(index + 1).padStart(2, '0')));
      article.append(createField('小标题', 'section-title-' + index, section.title, { maxLength: 120 }));
      article.append(createField('内容说明', 'section-body-' + index, section.body, { textarea: true, maxLength: 1800 }));
      article.setAttribute('aria-label', '重点 ' + (index + 1));
      const references = element('details', 'section-evidence');
      references.append(element('summary', '', '原文依据 · ' + section.evidence.length + ' 处'));
      section.evidence.forEach(reference => {
        const unit = project.source?.units.find(item => item.id === reference.unit_id);
        const button = element('button', 'evidence-button');
        button.type = 'button';
        button.append(element('span', 'evidence-location', (unit?.location || '原文') + ' ↗'), element('span', '', '“' + reference.quote + '”'));
        button.addEventListener('click', () => goToSource(reference.unit_id));
        references.append(button);
      });
      article.append(references);
      container.append(article);
    });
    renderDirectory(project);
  }

  function reviewFieldLabel(item, project) {
    if (item.field === 'title') return '内容标题';
    if (item.field === 'summary') return '整体概述';
    const index = project.draft.sections.findIndex(section => section.id === item.section_id);
    return index < 0 ? '内容重点' : '重点 ' + String(index + 1).padStart(2, '0') + ' · ' + project.draft.sections[index].title;
  }
  function goToReviewField(item) {
    const project = state.project;
    const index = project?.draft?.sections.findIndex(section => section.id === item.section_id);
    const id = item.field === 'title' ? 'draft-title' : item.field === 'summary' ? 'draft-summary' : index >= 0 ? 'section-body-' + index : null;
    const target = id && $(id);
    if (!target) return;
    selectEditor(item.field === 'title' || item.field === 'summary' ? 'overview' : item.section_id);
    target.focus({ preventScroll: true });
    target.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'center' });
  }
  function renderReview() {
    const p = state.project;
    const report = p?.review;
    const button = $('review-draft');
    const help = $('review-help');
    const results = $('review-results');
    const summary = $('review-summary');
    const running = report?.status === 'running';
    const completed = report?.status === 'completed';
    button.disabled = isBusy() || !p?.draft || state.dirty || !modelReady() || running || completed;
    button.textContent = state.operation === 'review' ? '正在开始…' : running ? '核对中…' : completed && !state.dirty ? '当前版本已核对' : report?.status === 'failed' ? '重试核对' : '核对内容';
    $('review-busy').hidden = !running;
    $('review-error').hidden = true;
    $('review-error').textContent = '';
    results.hidden = true;
    results.replaceChildren();
    summary.hidden = true;
    summary.textContent = '';
    if (!p?.draft) { help.textContent = ''; return; }
    if (state.dirty) {
      help.textContent = running ? '你已修改内容。后台核对对应修改前的版本；请先保存，再核对新内容。' : '当前内容有未保存的修改，请先保存，再核对。';
      return;
    }
    if (running) { help.textContent = '正在核对已保存的内容，结果不会替你修改或确认草稿。'; return; }
    if (report?.status === 'stale') { help.textContent = '内容已变更，之前的核对结果已失效。请核对当前版本。'; return; }
    if (report?.status === 'failed') {
      help.textContent = '这次核对没有完成，已保存的内容仍然保留。';
      $('review-error').textContent = typeof report.error === 'string' ? report.error : '暂时无法完成核对，请稍后重试。';
      $('review-error').hidden = false;
      return;
    }
    if (!completed || !Array.isArray(report.result?.items)) {
      help.textContent = modelReady() ? '保存后可核对标题、概述和各条重点。每次核对会调用模型。' : '核对服务待配置。你仍可以查看原文、编辑并确认内容。';
      return;
    }
    const verdicts = {
      supported: '未发现明显问题', contradicted: '可能与原文矛盾',
      insufficient: '依据不足', uncertain: '需要人工判断',
    };
    const items = report.result.items;
    const needsAttention = items.filter(item => item.verdict !== 'supported').length;
    help.textContent = '核对对应当前已保存内容。编辑后需要保存并重新核对。';
    summary.textContent = '已核对 ' + items.length + ' 项' + (needsAttention ? '，其中 ' + needsAttention + ' 项需要你查看。' : '，未发现明显问题。');
    summary.className = 'review-summary' + (needsAttention ? ' attention' : '');
    summary.hidden = false;
    const orderedItems = items.filter(item => item.verdict !== 'supported')
      .concat(items.filter(item => item.verdict === 'supported'));
    orderedItems.forEach(item => {
      const verdict = Object.prototype.hasOwnProperty.call(verdicts, item.verdict) ? item.verdict : 'uncertain';
      const article = element('article', 'review-item ' + verdict);
      article.dataset.reviewField = item.field;
      if (item.section_id) article.dataset.sectionId = item.section_id;
      const heading = element('div', 'review-item-heading');
      const location = element('button', 'review-field-link', reviewFieldLabel(item, p) + ' ↗');
      location.type = 'button';
      location.addEventListener('click', () => goToReviewField(item));
      heading.append(location, element('span', 'review-verdict', verdicts[verdict]));
      article.append(heading, element('p', 'review-explanation', item.explanation || '请结合原文人工判断。'));
      (Array.isArray(item.evidence) ? item.evidence : []).forEach(reference => {
        const unit = p.source?.units.find(source => source.id === reference.unit_id);
        const evidence = element('button', 'evidence-button review-evidence');
        evidence.type = 'button';
        evidence.append(element('span', 'evidence-location', (unit?.location || '原文') + ' ↗'), element('span', '', '“' + reference.quote + '”'));
        evidence.addEventListener('click', () => goToSource(reference.unit_id));
        article.append(evidence);
      });
      results.append(article);
    });
    results.hidden = false;
  }

  function renderProject(project) {
    const sameProject = state.project?.id === project?.id;
    if (!sameProject) { state.editor = 'overview'; closeSource(false); }
    state.project = project;
    state.dirty = false;
    $('preview-error').hidden = true;
    remember(project?.id);
    $('empty-state').hidden = Boolean(project);
    $('project-view').hidden = !project;
    document.body.classList.toggle('has-project', Boolean(project));
    document.body.classList.toggle('has-draft', Boolean(project?.draft) && project.status !== 'distilling');
    $('draft-directory').hidden = !project?.draft || project.status === 'distilling';
    if (!project) { renderProgress(); renderRecent(); updateActions(); return; }
    const draft = project.draft;
    $('project-filename').textContent = project.filename;
    $('project-title').textContent = draft?.title || '资料已准备好';
    const count = project.character_count ?? (project.source?.units || []).reduce((n, unit) => n + unit.text.length, 0);
    $('project-meta').textContent = new Intl.NumberFormat('zh-CN').format(count) + ' 字 · ' + (project.source?.units.length || 0) + ' 处原文';
    $('project-status').textContent = labels[project.status] || project.status;
    $('project-status').className = 'status-tag ' + project.status;
    const warningBox = $('project-warnings');
    warningBox.replaceChildren();
    (project.source?.warnings || []).forEach(message => warningBox.append(element('p', '', message)));
    warningBox.hidden = !warningBox.childElementCount;
    $('project-error').textContent = project.error || '';
    $('project-error').hidden = !project.error;
    $('distill-panel').hidden = Boolean(draft) || project.status === 'distilling';
    $('busy-state').hidden = project.status !== 'distilling';
    $('draft-panel').hidden = !draft || project.status === 'distilling';
    renderSource(project);
    renderDraft(project);
    renderProgress(); renderRecent(); updateActions();
    fitTextareas();
    schedulePoll();
  }

  function schedulePoll() {
    clearTimeout(state.polling);
    const pollVersion = ++state.pollVersion;
    if (state.project?.status !== 'distilling' && state.project?.review?.status !== 'running') return;
    const id = state.project.id;
    const selection = state.selection;
    state.polling = setTimeout(async () => {
      try {
        const project = await api('/projects/' + encodeURIComponent(id));
        if (selection !== state.selection || state.project?.id !== id || pollVersion !== state.pollVersion) return;
        if (state.operation || project.revision < state.project.revision) { schedulePoll(); return; }
        const wasDistilling = state.project.status === 'distilling';
        const wasReviewing = state.project.review?.status === 'running';
        if (state.dirty) {
          // Background checks never replace unsaved text or its saved revision baseline.
          const report = project.review;
          state.project.review = project.revision === state.project.revision ? report : report ? { ...report, status: 'stale' } : null;
          updateActions();
          schedulePoll();
        } else if (!wasDistilling && project.revision === state.project.revision) {
          // A report-only refresh preserves focus and editor selection.
          state.project.review = project.review;
          updateActions();
          schedulePoll();
        } else renderProject(project);
        if (wasDistilling && project.status !== 'distilling') {
          await loadProjects(true);
          if (project.draft && project.status === 'awaiting_review') notice('重点已整理好。请核对原文，并按需要修改。', 'success', 7000);
        }
        if (wasReviewing && project.review?.status === 'completed' && !state.dirty) notice('核对完成，请查看与原文的一致性说明。', 'success', 6000);
      } catch (error) {
        if (selection !== state.selection || state.project?.id !== id || pollVersion !== state.pollVersion) return;
        notice(error.message + ' 资料状态会继续保留。');
        schedulePoll();
      }
    }, 1200);
  }

  function canLeave() {
    return !state.dirty || window.confirm('当前修改还没有保存。确定放弃这些修改并离开吗？');
  }
  function startNewProject() {
    if (state.operation || !canLeave()) return;
    // Forget only the current selection. Existing documents and background work remain intact.
    ++state.selection;
    clearTimeout(state.polling);
    $('file-input').value = '';
    $('source-details').open = false;
    renderProject(null);
    notice('');
    $('choose-file').focus({ preventScroll: true });
    window.scrollTo({ top: 0, behavior: 'auto' });
  }

  async function selectProject(id, initial = false) {
    if (state.operation) return;
    if (!initial && !canLeave()) return;
    const selection = ++state.selection;
    clearTimeout(state.polling);
    state.operation = 'open';
    updateActions();
    try {
      const project = await api('/projects/' + encodeURIComponent(id));
      if (selection !== state.selection) return;
      renderProject(project);
      if (!initial) $('workspace').focus({ preventScroll: true });
    } catch (error) {
      if (selection !== state.selection) return;
      if (initial && error.status === 404) remember(null);
      else notice(error.message);
      schedulePoll();
    } finally {
      if (selection === state.selection) { state.operation = null; updateActions(); schedulePoll(); }
    }
  }

  async function upload(file) {
    if (!file || state.operation) return;
    if (!canLeave()) return;
    const extension = file.name.split('.').pop().toLowerCase();
    if (!['pdf', 'docx', 'txt'].includes(extension)) { notice(extension === 'doc' ? '暂不支持旧版 .doc，请在 Word 中另存为 .docx 后上传。' : '请选择 PDF、Word（.docx）或 TXT 资料。'); return; }
    const maxBytes = state.config?.limits?.max_file_bytes || state.config?.limits?.max_bytes || 8 * 1024 * 1024;
    if (file.size > maxBytes) { notice('这份资料超过 8 MB，请精简后再上传。'); return; }
    if (!file.size) { notice('这份文件是空的，请选择有内容的资料。'); return; }
    state.operation = 'upload';
    updateActions();
    $('upload-prompt').textContent = '正在读取 ' + file.name;
    const form = new FormData(); form.append('file', file);
    try {
      const project = await api('/projects', { method: 'POST', body: form });
      ++state.selection;
      renderProject(project);
      await loadProjects(true);
      notice('资料已读取。接下来可以让知象提炼重点。', 'success', 6000);
      $('workspace').focus({ preventScroll: true });
    } catch (error) { notice(error.message); }
    finally { state.operation = null; $('file-input').value = ''; $('upload-prompt').textContent = '拖入资料，或选择文件'; updateActions(); schedulePoll(); }
  }

  async function distill() {
    const project = state.project;
    if (!project || isBusy()) return;
    if (!modelReady()) { notice('提炼服务尚未连接，连接后即可继续。'); return; }
    state.operation = 'distill'; updateActions();
    try {
      const next = await api('/projects/' + encodeURIComponent(project.id) + '/distill', { method: 'POST', body: JSON.stringify({ revision: project.revision }) });
      if (state.project?.id === project.id) renderProject(next);
      await loadProjects(true);
    } catch (error) { notice(error.message); if (error.code === 'model_not_configured' || error.status === 503) await loadConfig(); }
    finally { state.operation = null; updateActions(); schedulePoll(); }
  }

  function collectDraft() {
    const original = state.project.draft;
    return {
      title: $('draft-title').value.trim(),
      summary: $('draft-summary').value.trim(),
      sections: original.sections.map((section, index) => ({
        ...section,
        title: $('section-title-' + index).value.trim(),
        body: $('section-body-' + index).value.trim(),
      })),
    };
  }
  function validDraft() {
    document.querySelectorAll('#draft-form input, #draft-form textarea').forEach(input => { input.setCustomValidity(input.value.trim() ? '' : '请填写这部分内容。'); });
    const invalid = Array.from(document.querySelectorAll('#draft-form input, #draft-form textarea')).find(input => !input.validity.valid);
    if (invalid) selectEditor(invalid.closest('.content-section')?.dataset.sectionId || 'overview');
    return $('draft-form').reportValidity();
  }
  async function saveDraft(event) {
    event.preventDefault();
    if (isBusy() || !state.project?.draft || !state.dirty || !validDraft()) return;
    const project = state.project;
    const draft = collectDraft();
    state.operation = 'save'; updateActions();
    try {
      const next = await api('/projects/' + encodeURIComponent(project.id) + '/draft', { method: 'PUT', body: JSON.stringify({ revision: project.revision, draft }) });
      if (state.project?.id === project.id) renderProject(next);
      await loadProjects(true);
      notice('修改已保存，请确认你希望保留的内容。', 'success', 5000);
    } catch (error) { notice(error.message); }
    finally { state.operation = null; updateActions(); }
  }
  async function confirmDraft() {
    const project = state.project;
    if (isBusy() || !project?.draft || state.dirty || project.status === 'confirmed') return;
    state.operation = 'confirm'; updateActions();
    try {
      const next = await api('/projects/' + encodeURIComponent(project.id) + '/confirm', { method: 'POST', body: JSON.stringify({ revision: project.revision }) });
      if (state.project?.id === project.id) renderProject(next);
      await loadProjects(true);
      notice('内容已确认，当前版本已保存。', 'success', 6000);
    } catch (error) { notice(error.message); }
    finally { state.operation = null; updateActions(); }
    // Confirmation saves the content. Template and voice selection come before production.
  }

  async function openPreview() {
    const project = state.project;
    if (isBusy() || project?.status !== 'confirmed' || state.dirty) return;
    const errorBox = $('preview-error');
    const path = '/projects/' + encodeURIComponent(project.id);
    errorBox.hidden = true;
    state.operation = 'preview';
    updateActions();
    let draft;
    try {
      const snapshot = await api(path + '/confirmed', { cache: 'no-store' });
      if (snapshot.project_id !== project.id || snapshot.revision !== project.revision) {
        throw new Error('确认版本已变化。请从最近的资料重新打开这份项目。');
      }
      draft = snapshot.draft;
    } catch (error) {
      errorBox.textContent = error.code === 'not_confirmed' || error.status === 404
        ? '这份资料的确认状态已变化。请从最近的资料重新打开项目。' : error.message;
      errorBox.hidden = false;
    } finally {
      state.operation = null;
      updateActions();
    }
    if (draft) {
      $('open-preview').focus({ preventScroll: true });
      preview.open(draft);
    }
  }

  async function openMindmap() {
    const project = state.project;
    if (isBusy() || project?.status !== 'confirmed' || state.dirty) return;
    const errorBox = $('preview-error');
    errorBox.hidden = true;
    state.operation = 'mindmap'; updateActions();
    try {
      const path = '/projects/' + encodeURIComponent(project.id);
      const plan = await api(path + '/mindmap-plan?revision=' + project.revision, { cache: 'no-store' });
      if (plan.project_id !== project.id || plan.revision !== project.revision) throw new Error('确认版本已变化，请重新打开资料。');
      if (state.project?.id !== project.id || state.project.revision !== project.revision || state.dirty) return;
      mindmap.open(plan, async () => {
        const current = await api(path + '/confirmed', { cache: 'no-store' });
        return current.revision === plan.revision && current.project_id === plan.project_id;
      });
    } catch (error) {
      errorBox.textContent = error.message;
      errorBox.hidden = false;
    } finally { state.operation = null; updateActions(); }
  }

  async function reviewDraft() {
    const project = state.project;
    if (isBusy() || !project?.draft || state.dirty || !modelReady() || ['running', 'completed'].includes(project.review?.status)) return;
    const selection = state.selection;
    state.operation = 'review'; updateActions();
    try {
      const next = await api('/projects/' + encodeURIComponent(project.id) + '/review', { method: 'POST', body: JSON.stringify({ revision: project.revision }) });
      if (selection === state.selection && state.project?.id === project.id) renderProject(next);
    } catch (error) {
      notice(error.message);
      if (error.code === 'model_not_configured') await loadConfig();
    } finally {
      if (selection === state.selection) { state.operation = null; updateActions(); schedulePoll(); }
    }
  }

  async function openGroups() {
    const project = state.project;
    if (isBusy() || project?.status !== 'confirmed' || state.dirty) return;
    $('preview-error').hidden = true;
    state.operation = 'groups'; updateActions();
    try {
      const path = '/projects/' + encodeURIComponent(project.id);
      const snapshot = await api(path+'/confirmed', {cache:'no-store'});
      if (snapshot.project_id !== project.id || snapshot.revision !== project.revision) throw new Error('确认版本已变化，请重新打开资料。');
      if (!knowledgePreview) {
        const module = new URL('./knowledge-map.js', import.meta.url);
        module.search = new URL(import.meta.url).search;
        knowledgePreview = (await import(module.href)).createKnowledgeMap($('knowledge-map'), api);
      }
      knowledgePreview.open(snapshot, async () => {
        const current = await api(path+'/confirmed', {cache:'no-store'});
        return current.project_id === project.id && current.revision === project.revision;
      });
    } catch (error) { $('preview-error').textContent = error.message; $('preview-error').hidden = false; }
    finally { state.operation = null; updateActions(); }
  }

  async function openCreation() {
    const project=state.project;
    if(isBusy()||project?.status!=='confirmed'||state.dirty)return;
    $('preview-error').hidden=true;state.operation='creation';updateActions();
    try{
      if(!creation){const module=new URL('./creation.js',import.meta.url);module.search=new URL(import.meta.url).search;creation=(await import(module.href)).createCreation($('creation-dialog'),api);}
      creation.open({project_id:project.id,revision:project.revision},async()=>{const p=await api('/projects/'+encodeURIComponent(project.id)+'/confirmed',{cache:'no-store'});return p.project_id===project.id&&p.revision===project.revision;});
    }catch(error){$('preview-error').textContent=error.message;$('preview-error').hidden=false;}
    finally{state.operation=null;updateActions();}
  }

  $('new-project').addEventListener('click', startNewProject);
  $('choose-file').addEventListener('click', () => $('file-input').click());
  $('file-input').addEventListener('change', () => upload($('file-input').files[0]));
  ['dragenter', 'dragover'].forEach(name => $('drop-zone').addEventListener(name, event => { event.preventDefault(); if (!state.operation) $('drop-zone').classList.add('dragover'); }));
  ['dragleave', 'drop'].forEach(name => $('drop-zone').addEventListener(name, event => { event.preventDefault(); $('drop-zone').classList.remove('dragover'); }));
  $('drop-zone').addEventListener('drop', event => { if (event.dataTransfer.files.length > 1) notice('当前每次处理一份资料，请只选择一个文件。'); else upload(event.dataTransfer.files[0]); });
  $('refresh-projects').addEventListener('click', () => loadProjects());
  $('recent-select').addEventListener('change', async event => { const id = event.target.value; if (id) await selectProject(id); $('recent-select').value = state.project?.id || ''; });
  $('distill').addEventListener('click', distill);
  $('draft-form').addEventListener('submit', saveDraft);
  $('confirm-draft').addEventListener('click', confirmDraft);
  $('open-preview').addEventListener('click', openPreview);
  $('open-mindmap').addEventListener('click', openMindmap);
  $('open-groups').addEventListener('click', openGroups);
  $('open-creation').addEventListener('click',openCreation);
  $('creation-dialog').addEventListener('close',()=>$('open-creation').focus({preventScroll:true}));
  $('knowledge-map').addEventListener('close', () => $('open-groups').focus({preventScroll:true}));
  $('mindmap-preview').addEventListener('close', () => $('open-mindmap').focus({ preventScroll: true }));
  $('review-draft').addEventListener('click', reviewDraft);
  $('open-source').addEventListener('click', () => { openSource($('open-source')); $('source-units').focus(); $('source-panel').scrollIntoView({ block: 'nearest' }); });
  $('close-source').addEventListener('click', () => closeSource());
  $('editor-previous').addEventListener('click', () => { const keys = editorKeys(); selectEditor(keys[keys.indexOf(state.editor) - 1], true); });
  $('editor-next').addEventListener('click', () => { const keys = editorKeys(); selectEditor(keys[keys.indexOf(state.editor) + 1], true); });
  document.addEventListener('keydown', event => { if (event.key === 'Escape' && !$('source-panel').hidden && !document.querySelector('dialog[open]')) { event.preventDefault(); closeSource(); } });
  $('draft-form').addEventListener('input', event => {
    if (!event.target.matches('input, textarea')) return;
    event.target.setCustomValidity('');
    if (event.target.matches('textarea')) fitTextareas();
    const draft = state.project?.draft;
    if (draft && event.target.id.startsWith('section-title-')) {
      const index = Number(event.target.id.slice('section-title-'.length));
      const button = directoryButtons.get(draft.sections[index]?.id);
      if (button) button.textContent = String(index + 1).padStart(2, '0') + ' ' + event.target.value;
    }
    state.dirty = Boolean(draft) && (
      $('draft-title').value.trim() !== draft.title ||
      $('draft-summary').value.trim() !== draft.summary ||
      draft.sections.some((section, index) => $('section-title-' + index).value.trim() !== section.title || $('section-body-' + index).value.trim() !== section.body)
    );
    updateActions();
  });
  window.addEventListener('resize', fitTextareas);
  window.addEventListener('beforeunload', event => { if (state.dirty) { event.preventDefault(); event.returnValue = ''; } });
  window.addEventListener('focus', () => { loadConfig(); loadProjects(true); });

  async function start() {
    const url = new URL(window.location.href);
    const fresh = url.searchParams.get('new') === '1';
    if (fresh) {
      // Consume the fresh-start link once; later refreshes must restore the uploaded project.
      url.searchParams.delete('new');
      window.history.replaceState(null, '', url.pathname + url.search + url.hash);
      remember(null);
      renderProject(null);
    }
    await Promise.all([loadConfig(), loadProjects()]);
    const id = fresh ? null : remembered();
    if (id) await selectProject(id, true);
    updateActions();
  }
  start();
})();
