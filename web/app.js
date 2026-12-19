import { createAnimationPreview } from './preview.js';
const mindmapModule = new URL('./mindmap-preview.js', import.meta.url);
mindmapModule.search = new URL(import.meta.url).search;
const { createMindmapPreview } = await import(mindmapModule.href);

(() => {
  'use strict';
  const API = '/zhiframe/api';
  const STORAGE_KEY = 'zhiframe.currentProjectId';
  const HISTORY_KEY = 'zhiframe.recentCollapsed';
  const $ = id => document.getElementById(id);
  const labels = { uploaded: '资料已读取', distilling: '提炼中', awaiting_review: '等待确认', confirmed: '已确认', failed: '提炼未完成' };
  const state = { config: null, project: null, projects: [], dirty: false, operation: null, selection: 0, polling: null, pollVersion: 0, configTimer: null, editor: 'overview' };
  const sourceElements = new Map();
  const directoryButtons = new Map();
  const citationEdits = new Map();
  let citationTarget = null;
  let citationRequest = 0;
  let sourceOrigin;
  const preview = createAnimationPreview($('animation-preview'));
  const mindmap = createMindmapPreview($('mindmap-preview'), api);
  let knowledgePreview;
  let creation;
  let demo;
  let pptResult = null;
  const presentationReviews = new Map();
  let activeReview = null;
  const layout = document.querySelector('.layout');
  const progress = document.querySelector('.progress');
  const recent = document.querySelector('.recent-card');
  const uploadHint = $('upload-prompt').textContent;
  let noticeTimer;
  let historyVersion = 0;
  let historyCollapsed = false;
  try { historyCollapsed = sessionStorage.getItem(HISTORY_KEY) === 'true'; } catch (_) {}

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

  async function api(path, options = {}, download = false) {
    const headers = { Accept: 'application/json', ...(options.headers || {}) };
    if (options.body && !(options.body instanceof FormData)) headers['Content-Type'] = 'application/json';
    let response;
    try { response = await fetch(API + path, { credentials: 'same-origin', ...options, headers }); }
    catch (_) { throw new Error('暂时无法连接知象，请检查本地服务是否仍在运行。'); }
    if (download && response.ok) return response;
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
  function missingEvidence() {
    return (state.project?.draft?.sections || []).filter(section =>
      !(citationEdits.get(section.id) || section.evidence).length);
  }
  function updateActions() {
    const p = state.project;
    const locked = isBusy();
    $('choose-file').disabled = Boolean(state.operation);
    $('new-project').disabled = Boolean(state.operation);
    $('library').disabled = Boolean(state.operation);
    $('try-demo').disabled = Boolean(state.operation);
    $('recent-select').disabled = Boolean(state.operation);
    $('delete-all-projects').disabled = Boolean(state.operation) || !state.projects.length;
    for (const button of document.querySelectorAll('.recent-delete')) {
      button.disabled = Boolean(state.operation) || button.dataset.running === 'true';
    }
    $('file-input').disabled = Boolean(state.operation);
    $('choose-file').querySelector('span').textContent = state.operation === 'upload' ? '正在读取…' : '上传我的资料';
    $('distill').disabled = locked || !p || !modelReady();
    $('distill').firstChild.textContent = p?.status === 'failed' ? '重新提炼 ' : '提炼重点 ';
    $('configure-model').hidden = modelReady();
    $('distill').hidden = !modelReady();
    $('model-setup').hidden = !state.config || modelReady();
    $('model-status').hidden = !state.project && Boolean(state.config);
    $('save-draft').disabled = locked || !p?.draft || !state.dirty;
    const missing = missingEvidence();
    $('confirm-draft').disabled = locked || !p?.draft || state.dirty || Boolean(missing.length) || p.status === 'confirmed';
    $('draft-evidence-notice').hidden = !missing.length;
    $('draft-evidence-status').textContent = missing.length
      ? '有 ' + missing.length + ' 条重点待核对。你可以先预览或下载 PPT 初稿，补齐原文依据后即可确认。' : '';
    const draftPptAvailable = p?.status === 'awaiting_review' && Boolean(p.draft);
    $('draft-ppt-tools').hidden = !draftPptAvailable;
    $('draft-ppt-template').disabled = locked;
    $('review-draft-pptx').disabled = locked || !draftPptAvailable || state.dirty;
    $('review-draft-pptx').textContent = state.operation === 'ppt-draft-preview' ? '正在准备预览…' : '预览 PPT 初稿';
    const missingIds = new Set(missing.map(section => section.id));
    for (const [key, button] of directoryButtons) {
      button.dataset.missingEvidence = String(missingIds.has(key));
    }
    document.querySelectorAll('.citation-add').forEach(button => { button.disabled = locked; });
    document.querySelectorAll('#draft-form input, #draft-form textarea').forEach(input => { input.disabled = locked; });
    $('save-state').textContent = state.dirty ? '有未保存的修改' : p?.draft ? '已保存' : '';
    $('save-state').className = 'save-state' + (state.dirty ? ' dirty' : '');
    if (state.operation === 'save') $('save-state').textContent = '正在保存…';
    if (state.operation === 'confirm') $('save-state').textContent = '正在确认…';
    const confirmed = p?.status === 'confirmed' && !state.dirty;
    $('back-results').hidden = !confirmed;
    $('back-results').disabled = locked;
    $('confirm-draft').hidden = confirmed;
    $('save-draft').hidden = confirmed;
    $('make-video').disabled = locked;
    $('export-pptx').disabled = locked || !confirmed;
    $('review-pptx').disabled = locked || !confirmed;
    $('ppt-templates').disabled = locked || !confirmed;
    $('ppt-mode').disabled = locked || !confirmed;
    const provider = state.config?.provider || '大模型';
    const isLocalModel = state.config?.provider_id === 'ollama';
    $('ppt-ai').disabled = !modelReady();
    $('ppt-ai').textContent = modelReady() ? (isLocalModel ? 'AI 辅助 · 本机模型' : 'AI 辅助 · 可能收费') : 'AI 辅助 · 需配置大模型';
    $('export-pptx').textContent = state.operation === 'pptx' ? '正在生成…' : '直接导出 PPTX';
    $('review-pptx').textContent = state.operation === 'ppt-preview' ? '正在准备预览…' : '预览并编辑';
    $('edit-content').disabled = locked;
    $('read-summary').disabled = locked;
    $('open-preview').disabled = locked;
    $('open-mindmap').disabled = locked;
    $('open-groups').disabled = locked;
    $('open-creation').disabled = locked;
    $('open-mindmap').textContent = state.operation === 'mindmap' ? '正在读取确认内容…' : '查看导图';
    $('open-preview').firstChild.textContent = state.operation === 'preview' ? '正在读取… ' : '知识卡片';
    $('confirm-draft').firstChild.textContent = state.operation === 'confirm' ? '正在确认… ' : '确认并查看成果 ';
    $('editor-help').textContent = state.dirty
      ? p?.status === 'confirmed' ? '保存修改后，需要重新确认这份内容。' : '请先保存修改，再预览 PPT 初稿或确认内容。'
      : p?.status === 'confirmed' ? '需要调整？直接编辑，保存后重新确认。' : '检查原文依据，确认你希望保留的内容。';
    if (p && p.status !== 'distilling') {
      $('distill-description').textContent = modelReady()
        ? (isLocalModel
          ? `点击后会调用本机 ${provider} 提炼重点，资料文本不会离开这台电脑。提炼后可逐条核对原文。`
          : `点击后会把提取出的资料文本发送给 ${provider}，费用由你的 API 账户承担。请勿上传保密或敏感资料（如需数据不出本机，可在「设置」改用本机 Ollama）。`)
        : `资料已保存在本机。配置 ${provider} 后，返回这里继续提炼。`;
    }
    renderReview();
  }

  function renderConfig() {
    const ready = modelReady();
    const provider = state.config?.provider || '大模型';
    $('model-status').className = 'model-status ' + (ready ? 'ready' : 'offline');
    $('model-status').lastElementChild.textContent = ready ? `${provider} 已配置 · 未联网验证` : `${provider} 待配置`;
    updateActions();
  }
  async function loadConfig() {
    try { state.config = await api('/config'); renderConfig(); }
    catch (_) { state.config = null; $('model-status').className = 'model-status offline'; $('model-status').lastElementChild.textContent = '服务暂时未连接'; updateActions(); }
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
    $('recent-count').textContent = state.projects.length ? String(state.projects.length) : '';
    $('delete-all-projects').disabled = Boolean(state.operation) || !state.projects.length;
    showRecentFold();
    if (!state.projects.length) { list.append(element('p', 'muted small', '还没有资料，上传后会保存在这里。')); return; }
    state.projects.forEach(project => {
      const name = project.title || project.filename;
      const row = element('div', 'recent-row');
      const button = element('button', 'recent-item' + (state.project?.id === project.id ? ' selected' : ''));
      button.type = 'button';
      button.setAttribute('aria-current', state.project?.id === project.id ? 'true' : 'false');
      button.append(element('span', 'recent-name', name));
      const meta = element('span', 'recent-meta');
      meta.append(element('span', '', labels[project.status] || project.status), element('time', '', relativeDate(project.updated_at)));
      button.append(meta);
      button.addEventListener('click', () => selectProject(project.id));
      const remove = element('button', 'recent-delete text-button', '删除');
      remove.type = 'button';
      remove.setAttribute('aria-label', '删除 ' + name);
      remove.dataset.running = String(project.status === 'distilling');
      remove.disabled = Boolean(state.operation) || project.status === 'distilling';
      if (project.status === 'distilling') remove.title = '提炼结束后可以删除';
      remove.addEventListener('click', () => deleteRecent(project));
      row.append(button, remove);
      list.append(row);
    });
  }

  function showRecentFold() {
    $('recent-projects').hidden = historyCollapsed;
    $('toggle-projects').textContent = historyCollapsed ? '展开' : '收起';
    $('toggle-projects').setAttribute('aria-expanded', String(!historyCollapsed));
  }

  function setRecentFold(collapsed) {
    historyCollapsed = collapsed;
    try { sessionStorage.setItem(HISTORY_KEY, String(collapsed)); } catch (_) {}
    showRecentFold();
  }

  async function deleteRecent(project) {
    if (state.operation || project.status === 'distilling') return;
    const name = project.title || project.filename;
    const deletingCurrent = state.project?.id === project.id;
    const unsaved = deletingCurrent && state.dirty ? '当前未保存的修改也会丢失。' : '';
    if (!window.confirm('删除「' + name + '」？该资料在知象里的原文、草稿和本机成果将永久删除。' +
        unsaved + '电脑上的原文件和已下载文件会保留。')) return;
    state.operation = 'delete';
    updateActions();
    try {
      try {
        await api('/projects/' + encodeURIComponent(project.id), {method: 'DELETE'});
      } catch (error) {
        if (error.status !== 404) throw error;
      }
      ++historyVersion;
      state.projects = state.projects.filter(item => item.id !== project.id);
      for (const [key, review] of presentationReviews) {
        if (review.projectId === project.id) presentationReviews.delete(key);
      }
      if (deletingCurrent) {
        ++state.selection;
        clearTimeout(state.polling);
        $('file-input').value = '';
        renderProject(null);
      } else {
        renderRecent();
      }
      await loadProjects(true);
      notice('已删除这份资料。', 'success', 5000);
      $('toggle-projects').focus({preventScroll: true});
    } catch (error) {
      notice(error.message);
    } finally {
      state.operation = null;
      updateActions();
      schedulePoll();
    }
  }

  async function deleteAllProjects() {
    if (state.operation || !state.projects.length) return;
    state.operation = 'delete-all';
    updateActions();
    try {
      const scope = await api('/projects/deletion-scope');
      if (!scope.count) {
        await loadProjects(true);
        return;
      }
      const unsaved = state.dirty ? '当前未保存的修改也会丢失。' : '';
      if (!window.confirm('永久删除知象里全部 ' + scope.count + ' 份资料？' +
          '资料原文、草稿、确认稿和本机生成的成果会被清除。' +
          unsaved + '电脑上的原文件和已经下载的文件会保留。')) return;
      const result = await api('/projects', {
        method: 'DELETE', body: JSON.stringify({fingerprint: scope.fingerprint}),
      });
      ++historyVersion;
      ++state.selection;
      clearTimeout(state.polling);
      presentationReviews.clear();
      state.projects = [];
      $('file-input').value = '';
      renderProject(null);
      await loadProjects(true);
      notice('已删除全部 ' + result.deleted + ' 份资料。', 'success', 5000);
      $('toggle-projects').focus({preventScroll: true});
    } catch (error) {
      if (error.code === 'deletion_scope_changed') await loadProjects(true);
      notice(error.message);
    } finally {
      state.operation = null;
      updateActions();
      schedulePoll();
    }
  }

  async function loadProjects(quiet = false) {
    const version = ++historyVersion;
    try {
      const result = await api('/projects');
      if (version !== historyVersion) return;
      state.projects = result.projects || [];
      renderRecent();
    } catch (error) { if (!quiet && version === historyVersion) notice(error.message); }
  }

  function renderProgress() {
    const p = state.project;
    const active = !p ? 0 : !p.draft || p.status === 'distilling' ? 1 : 2;
    setStep(active);
  }

  function setStep(active, sample = false) {
    progress.hidden = !sample && !state.project;
    $('progress-upload').lastChild.textContent = sample ? '示例原文' : '上传资料';
    ['upload', 'distill', 'confirm', 'map', 'export'].forEach((name, index) => {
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
    $('open-content-review').setAttribute('aria-expanded', String(state.editor === 'review'));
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
      if (state.editor === 'review' && target.disabled) $('content-review').focus({ preventScroll: true });
      else if (target && !target.disabled) target.focus({ preventScroll: true });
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
      const references = element('div', 'draft-references');
      renderDraftEvidence(project, section, references);
      article.append(references);
      container.append(article);
    });
    renderDirectory(project);
  }

  function renderDraftEvidence(project, section, container) {
    const evidence = citationEdits.get(section.id) || section.evidence;
    container.replaceChildren();
    if (!evidence.length || citationEdits.has(section.id)) {
      const add = element('button', 'button secondary citation-add', evidence.length ? '更换所选依据' : '从原文补充依据');
      add.type = 'button';
      add.addEventListener('click', () => openCitationPicker(project, section, container));
      container.append(add);
    }
    if (!evidence.length) return;
    const details = element('details', 'section-evidence');
    details.open = citationEdits.has(section.id);
    details.append(element('summary', '', '原文依据 · ' + evidence.length + ' 处'));
    for (const reference of evidence) {
      const unit = project.source?.units.find(item => item.id === reference.unit_id);
      const button = element('button', 'evidence-button');
      button.type = 'button';
      button.append(element('span', 'evidence-location', (unit?.location || '原文') + ' ↗'),
        element('span', '', '“' + reference.quote + '”'));
      button.addEventListener('click', () => goToSource(reference.unit_id));
      details.append(button);
    }
    container.append(details);
  }

  function openCitationPicker(project, section, container) {
    if (isBusy() || state.project !== project) return;
    const units = project.source.units;
    citationTarget = {project, section, container};
    const index = project.draft.sections.indexOf(section);
    $('citation-target').textContent = '为第 ' + (index + 1) + ' 条重点选择能支持观点的原文片段。';
    $('citation-source').replaceChildren(new Option('选择页码或段落', ''),
      ...units.map(unit => new Option(unit.location, unit.id)));
    $('citation-picker').showModal();
    loadCitationOptions();
  }

  async function loadCitationOptions() {
    const target = citationTarget;
    const request = ++citationRequest;
    const unitId = $('citation-source').value;
    const options = $('citation-options');
    const status = $('citation-status');
    options.replaceChildren();
    status.textContent = unitId ? '正在读取原文片段…' : '先选择原文位置，再点击想引用的片段。';
    if (!target || !unitId) return;
    const {project, section, container} = target;
    try {
      const params = new URLSearchParams({revision: project.revision, unit_id: unitId});
      const response = await api('/projects/' + encodeURIComponent(project.id) + '/citation-options?' + params);
      if (request !== citationRequest || !$('citation-picker').open || state.project !== project) return;
      status.textContent = response.options.length ? '点击合适的原文片段，将它加入这条重点。' : '这处没有可引用的完整片段，请选择另一处。';
      for (const reference of response.options) {
        const button = element('button', 'citation-option', reference.quote);
        button.type = 'button';
        button.addEventListener('click', () => {
          if (request !== citationRequest || state.project !== project) return;
          citationEdits.set(section.id, [reference]);
          state.dirty = true;
          renderDraftEvidence(project, section, container);
          updateActions();
          $('citation-picker').close();
          $('save-draft').focus({preventScroll: true});
          fitTextareas();
        });
        options.append(button);
      }
    } catch (error) {
      if (request === citationRequest) status.textContent = error.message;
    }
  }

  $('citation-source').addEventListener('change', loadCitationOptions);
  $('citation-picker').addEventListener('close', () => {
    citationTarget = null;
    ++citationRequest;
    $('citation-options').replaceChildren();
  });
  $('first-missing-evidence').addEventListener('click', () => {
    const first = missingEvidence()[0];
    if (first) {
      selectEditor(first.id, true);
      $('draft-sections').querySelector('.content-section:not([hidden]) .citation-add')?.focus();
    }
  });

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
    const retryable = report?.status === 'failed' || report?.status === 'partial';
    const missing = missingEvidence().length;
    button.disabled = isBusy() || !p?.draft || state.dirty || !modelReady() || running || completed || Boolean(missing);
    button.textContent = state.operation === 'review' ? '正在开始…' : running ? '核对中…' : completed && !state.dirty ? '当前版本已核对' : retryable ? '重试核对' : '核对内容';
    $('review-busy').hidden = !running;
    $('review-error').hidden = true;
    $('review-error').textContent = '';
    results.hidden = true;
    results.replaceChildren();
    summary.hidden = true;
    summary.textContent = '';
    if (!p?.draft) { help.textContent = ''; return; }
    if (missing) { help.textContent = '请先补齐并保存原文依据，再点击「核对内容」。'; return; }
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
    }
    if (!Array.isArray(report?.result?.items)) {
      if (report?.status !== 'failed') help.textContent = modelReady() ? '保存后可核对标题、概述和各条重点。每次核对会调用模型。' : '核对服务待配置。你仍可以查看原文、编辑并确认内容。';
      return;
    }
    const verdicts = {
      supported: '未发现明显问题', contradicted: '可能与原文矛盾',
      insufficient: '依据不足', uncertain: '需要人工判断', unchecked: '未能核对',
    };
    const items = report.result.items;
    const unchecked = items.filter(item => item.verdict === 'unchecked').length;
    const needsAttention = items.filter(item => item.verdict !== 'supported' && item.verdict !== 'unchecked').length;
    const prefix = report.status === 'failed' ? '上次结果 · ' : '';
    if (report.status !== 'failed') help.textContent = unchecked ? '已保留可用的核对结果。你可以对照原文，或点击「重试核对」。'
      : '核对对应当前已保存内容。编辑后需要保存并重新核对。';
    summary.textContent = prefix + '已核对 ' + (items.length - unchecked) + ' 项' + (needsAttention ? '，其中 ' + needsAttention + ' 项需要你查看' : '')
      + (unchecked ? '，另有 ' + unchecked + ' 项未能核对。' : needsAttention ? '。' : '，未发现明显问题。');
    summary.className = 'review-summary' + (needsAttention || unchecked ? ' attention' : '');
    summary.hidden = false;
    const orderedItems = items.filter(item => item.verdict !== 'supported')
      .concat(items.filter(item => item.verdict === 'supported'));
    orderedItems.forEach(item => {
      const verdict = Object.prototype.hasOwnProperty.call(verdicts, item.verdict) ? item.verdict : 'uncertain';
      const article = element('article', 'review-item ' + (verdict === 'unchecked' ? 'uncertain' : verdict));
      article.dataset.reviewVerdict = verdict;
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

  function focusTop(target) {
    window.scrollTo(0, 0);
    target.focus({ preventScroll: true });
  }

  function showResults() {
    const p = state.project;
    if (!p || p.status !== 'confirmed' || state.dirty) return;
    closeSource(false);
    layout.hidden = true;
    $('confirmed-note').hidden = false;
    $('result-title').textContent = p.draft.title;
    $('result-info').textContent = '✓ 内容已确认  ·  ' + p.draft.sections.length + ' 条重点';
    $('result-summary').textContent = p.draft.summary;
    setStep(3);
    focusTop($('confirmed-note'));
  }

  function editContent() {
    $('confirmed-note').hidden = true;
    layout.hidden = false;
    renderProgress();
    fitTextareas();
    focusTop($('workspace'));
  }

  function renderProject(project) {
    const sameProject = state.project?.id === project?.id;
    if (!sameProject || state.project?.revision !== project?.revision) {
      $('ppt-mode').value = 'smart';
      resetPresentation();
    }
    if (!sameProject) { state.editor = 'overview'; closeSource(false); }
    state.project = project;
    state.dirty = false;
    citationEdits.clear();
    $('preview-error').hidden = true;
    $('draft-ppt-error').hidden = true;
    remember(project?.id);
    demo?.stop();
    $('empty-state').hidden = Boolean(project);
    $('confirmed-note').hidden = true;
    layout.hidden = !project;
    (project ? document.querySelector('.sidebar') : $('home-library')).append(recent);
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
    const reusable = project.reusable_draft;
    $('reusable-draft').hidden = !reusable;
    $('reusable-draft-summary').textContent = reusable
      ? '同一文件已有「' + reusable.title + '」草稿，共 ' + reusable.count + ' 条重点。打开后可以继续核对，无需重新提炼。' : '';
    $('distill-panel').hidden = Boolean(draft) || project.status === 'distilling';
    $('busy-state').hidden = project.status !== 'distilling';
    $('draft-panel').hidden = !draft || project.status === 'distilling';
    renderSource(project);
    renderDraft(project);
    renderProgress(); renderRecent(); updateActions();
    fitTextareas();
    if (project.status === 'confirmed' && (!sameProject || state.operation === 'confirm' || state.operation === 'open')) showResults();
    if (project.status === 'confirmed' && !customTemplatesLoaded) {
      customTemplatesLoaded = true;
      void loadCustomTemplates();
    }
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
    return true;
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
      if (!initial && !layout.hidden) focusTop($('workspace'));
    } catch (error) {
      if (selection !== state.selection) return;
      if (initial && error.status === 404) remember(null);
      else notice(error.message);
      schedulePoll();
    } finally {
      if (selection === state.selection) { state.operation = null; updateActions(); schedulePoll(); }
    }
  }

  let pendingPdfFile = null;

  async function upload(file, pageRange = null) {
    if (!file || state.operation) return;
    if (!canLeave()) return;
    const extension = file.name.split('.').pop().toLowerCase();
    if (!['pdf', 'docx', 'txt', 'md', 'markdown'].includes(extension)) { notice(extension === 'doc' ? '暂不支持旧版 .doc，请在 Word 中另存为 .docx 后上传。' : '请选择 PDF、Word（.docx）、Markdown（.md）或 TXT 资料。'); return; }
    const maxBytes = state.config?.limits?.max_file_bytes || state.config?.limits?.max_bytes || 8 * 1024 * 1024;
    if (file.size > maxBytes) { notice('这份资料超过 8 MB，请精简后再上传。'); return; }
    if (!file.size) { notice('这份文件是空的，请选择有内容的资料。'); return; }
    state.operation = 'upload';
    setStep(0);
    progress.hidden = false;
    updateActions();
    $('upload-prompt').textContent = '正在读取 ' + file.name;
    const form = new FormData(); form.append('file', file);
    if (pageRange?.start) form.append('page_start', String(pageRange.start));
    if (pageRange?.end) form.append('page_end', String(pageRange.end));
    try {
      const project = await api('/projects', { method: 'POST', body: form });
      pendingPdfFile = null;
      if ($('pdf-range-dialog')?.open) $('pdf-range-dialog').close();
      ++state.selection;
      renderProject(project);
      await loadProjects(true);
      notice('');
      focusTop($('workspace'));
    } catch (error) {
      if (extension === 'pdf' && ['too_many_pdf_pages', 'text_too_long', 'invalid_page_range'].includes(error.code) && $('pdf-range-dialog')) {
        pendingPdfFile = file;
        $('pdf-range-desc').textContent = error.message;
        $('pdf-range-error').hidden = true;
        if (!$('pdf-range-dialog').open) $('pdf-range-dialog').showModal();
      } else {
        notice(error.message);
      }
    }
    finally { if (!state.project) progress.hidden = true; state.operation = null; $('file-input').value = ''; $('upload-prompt').textContent = uploadHint; updateActions(); schedulePoll(); }
  }

  async function submitPaste(event) {
    event.preventDefault();
    if (state.operation) return;
    const text = $('paste-body').value.trim();
    const title = $('paste-title').value.trim() || '粘贴资料';
    if (!text) { $('paste-error').textContent = '请先粘贴需要整理的正文内容。'; $('paste-error').hidden = false; return; }
    $('paste-error').hidden = true;
    state.operation = 'upload';
    updateActions();
    try {
      const project = await api('/projects/paste', { method: 'POST', body: JSON.stringify({ title, text }) });
      $('paste-dialog').close();
      $('paste-title').value = '';
      $('paste-body').value = '';
      ++state.selection;
      renderProject(project);
      await loadProjects(true);
      notice('');
      focusTop($('workspace'));
    } catch (error) {
      $('paste-error').textContent = error.message;
      $('paste-error').hidden = false;
    } finally {
      state.operation = null;
      updateActions();
      schedulePoll();
    }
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
        evidence: citationEdits.get(section.id) || section.evidence,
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
    if (isBusy() || !project?.draft || state.dirty || missingEvidence().length || project.status === 'confirmed') return;
    state.operation = 'confirm'; updateActions();
    try {
      const next = await api('/projects/' + encodeURIComponent(project.id) + '/confirm', { method: 'POST', body: JSON.stringify({ revision: project.revision }) });
      if (state.project?.id === project.id) renderProject(next);
      await loadProjects(true);
      notice('');
    } catch (error) { notice(error.message); }
    finally { state.operation = null; updateActions(); }
  }

  async function openConfirmedView(showSummary = false) {
    const project = state.project;
    if (isBusy() || project?.status !== 'confirmed' || state.dirty) return;
    const errorBox = $('preview-error');
    const path = '/projects/' + encodeURIComponent(project.id);
    errorBox.hidden = true;
    state.operation = showSummary ? 'summary' : 'preview';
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
    if (draft && showSummary) showSummaryDialog(draft);
    else if (draft) {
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

  async function openCreation(mode) {
    const project=state.project;
    if(isBusy()||project?.status!=='confirmed'||state.dirty)return;
    $('preview-error').hidden=true;state.operation='creation';updateActions();
    try{
      if(!creation){const module=new URL('./creation.js',import.meta.url);module.search=new URL(import.meta.url).search;creation=(await import(module.href)).createCreation($('creation-dialog'),api);}
      setStep(4);
      creation.open({project_id:project.id,revision:project.revision},async()=>{const p=await api('/projects/'+encodeURIComponent(project.id)+'/confirmed',{cache:'no-store'});return p.project_id===project.id&&p.revision===project.revision;}, mode);
    }catch(error){$('preview-error').textContent=error.message;$('preview-error').hidden=false;}
    finally{state.operation=null;updateActions();}
  }

  $('new-project').addEventListener('click', startNewProject);
  $('library').addEventListener('click', () => {
    if (state.operation) return;
    if ((state.project || !$('demo').hidden) && !startNewProject()) return;
    setRecentFold(false);
    $('refresh-projects').focus({preventScroll: true});
    recent.scrollIntoView({block:'start'});
  });
  $('try-demo').addEventListener('click', async () => {
    if (state.operation || state.project) return;
    state.operation = 'example';
    updateActions();
    try {
      if (!demo) {
        const url = new URL('./example.js', import.meta.url);
        url.search = new URL(import.meta.url).search;
        const { createExample } = await import(url.href);
        demo = createExample($('demo'), step => setStep(step, true), startNewProject, () => {
          startNewProject();
          $('file-input').click();
        });
      }
      notice('');
      $('empty-state').hidden = true;
      demo.start();
    } catch (_) { notice('示例暂时无法打开，请刷新后重试。'); }
    finally { state.operation = null; updateActions(); }
  });
  $('edit-content').addEventListener('click', editContent);
  $('back-results').addEventListener('click', showResults);
  function showSummaryDialog(draft) {
    const list = $('summary-content');
    list.replaceChildren(element('h2','',draft.title), element('p','',draft.summary));
    draft.sections.forEach((item, index) => {
      list.append(element('h3','', (index+1) + '. ' + item.title), element('p','', item.body));
      for (const entry of item.evidence || []) {
        const button = element('button', 'evidence-button', '“' + entry.quote + '”  ↗');
        button.type = 'button';
        button.addEventListener('click', () => {
          $('summary-dialog').close();
          editContent();
          selectEditor(item.id);
          goToSource(entry.unit_id);
        });
        list.append(button);
      }
    });
    $('summary-dialog').showModal();
    $('summary-dialog').scrollTop = 0;
  }
  $('read-summary').addEventListener('click', () => openConfirmedView(true));

  function resetPresentation() {
    pptResult = null;
    $('ppt-script').hidden = true;
    $('ppt-script').querySelector('details').open = false;
    $('ppt-pages').replaceChildren();
    $('ppt-help').textContent = {
      smart: '按内容匹配版式与插画，逐页口播初稿写入备注，也可下载 Word 和 TXT。全程在本机完成。',
      classic: '按固定顺序使用模板，备注保留确认正文及依据，不单独生成口播稿。全程在本机完成。',
      ai: `让 ${state.config?.provider || '大模型'} 建议版式、插画和重点页口播。可能产生模型费用，发送前会请你确认。`
    }[$('ppt-mode').value];
  }

  function downloadPresentationFile(file, name) {
    const link = document.createElement('a');
    link.download = name;
    link.href = URL.createObjectURL(file);
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 30000);
  }

  function downloadName(response, fallback) {
    const name = response.headers.get('Content-Disposition')?.match(/filename\*=UTF-8''([^;]+)/i);
    return name ? decodeURIComponent(name[1]) : fallback;
  }

  function acceptPresentationCharge(mode) {
    const provider = state.config?.provider || '当前大模型';
    return mode !== 'ai' || window.confirm(`若没有可复用的策划，将把已确认的标题、概述和重点正文发送给 ${provider} 一次，可能产生 API 费用。是否继续？`);
  }

  function presentationPath(project) {
    return '/projects/' + encodeURIComponent(project.id) + '/presentation';
  }

  function presentationError(error, isDraft = false) {
    return error.code === 'presentation_preview_expired' ? error.message
      : error.status === 409 || error.status === 404
        ? (isDraft ? '草稿已变化或资料已删除，请从「我的资料」重新打开。'
          : '确认内容已变化或资料已删除，请从「我的资料」重新打开。') : error.message;
  }

  function updatePptReviewEditor() {
    const page = activeReview.pages[activeReview.index];
    const modified = activeReview.scripts[activeReview.index] !== page.speech;
    $('ppt-review-saved').textContent = modified ? '本页已修改' : '';
    $('ppt-reset-page').disabled = !modified;
  }

  function showReviewSlide(index) {
    const review = activeReview;
    if (!review || index < 0 || index >= review.pages.length) return;
    review.index = index;
    const page = review.pages[index];
    // The server creates this SVG from known shapes and XML-escaped text.
    const svg = new DOMParser().parseFromString(page.svg, 'image/svg+xml').documentElement;
    $('ppt-slide').replaceChildren(document.importNode(svg, true));
    $('ppt-page-select').value = String(index);
    $('ppt-prev').disabled = index === 0;
    $('ppt-next').disabled = index === review.pages.length - 1;
    $('ppt-speech').value = review.scripts[index];
    $('ppt-speech-source').textContent = page.pending_evidence ? '待核对 · 本页暂缺原文依据'
      : page.ai ? 'AI 初稿 · 请对照幻灯片核对' : '可改写、增补过渡句，也可留空跳过本页。';
    const layoutSelect = $('ppt-page-layout');
    if (layoutSelect) {
      const canSwitch = Boolean(page.section_index) && review.mode !== 'classic';
      layoutSelect.disabled = !canSwitch;
      layoutSelect.value = canSwitch ? (review.layoutOverrides?.[String(page.section_index)] || page.layout_override || 'auto') : 'auto';
    }
    if ($('ppt-footer-input')) $('ppt-footer-input').value = review.footerText || '';
    updatePptReviewEditor();
  }

  function pptReviewTrigger(isDraft) {
    return $(isDraft ? 'review-draft-pptx' : 'review-pptx');
  }

  function pptDownloadLabel(isDraft) {
    return isDraft ? '下载 PPT 初稿 + Word' : '确认并下载 PPT + Word';
  }

  async function openPptReview(isDraft) {
    const project = state.project;
    if (isBusy() || project?.status !== (isDraft ? 'awaiting_review' : 'confirmed') || state.dirty) return;
    const mode = isDraft ? 'smart' : $('ppt-mode').value;
    const template = isDraft ? $('draft-ppt-template').value : $('ppt-templates').querySelector('input:checked').value;
    const customTemplateId = isDraft ? null : ($('custom-ppt-select')?.value || null);
    const source = isDraft ? 'draft' : 'confirmed';
    const key = [project.id, project.revision, source, template, customTemplateId || '', mode].join('/');
    const errorBox = $(isDraft ? 'draft-ppt-error' : 'preview-error');
    errorBox.hidden = true;
    let review = presentationReviews.get(key);
    if (!review || review.expired) {
      if (!acceptPresentationCharge(mode)) return;
      state.operation = isDraft ? 'ppt-draft-preview' : 'ppt-preview';
      updateActions();
      try {
        const result = await api(presentationPath(project) + '/preview', {
          method: 'POST',
          body: JSON.stringify({
            revision: project.revision, template, mode, source, allow_charge: mode === 'ai',
            ...(customTemplateId ? { custom_template_id: customTemplateId } : {}),
          })
        });
        if (state.project !== project || state.dirty) return;
        const sameSlides = review?.pages.length === result.pages.length &&
          result.pages.every((page, index) => page.svg === review.pages[index].svg);
        review = {...result, projectId: project.id, revision: project.revision,
          templateId: template, customTemplateId, mode, source, layoutOverrides: {}, footerText: '',
          index: sameSlides ? review.index : 0,
          scripts: sameSlides ? review.scripts : result.pages.map(page => page.speech)};
        presentationReviews.set(key, review);
      } catch (error) {
        errorBox.textContent = presentationError(error, isDraft);
        errorBox.hidden = false;
        return;
      } finally {
        state.operation = null;
        updateActions();
      }
    }
    activeReview = review;
    $('ppt-review-title').textContent = isDraft ? 'PPT 初稿预览' : '演示文稿预览';
    $('ppt-review-meta').textContent = review.template + ' · ' + review.pages.length + ' 页';
    $('ppt-review-warning').textContent = review.warning;
    $('ppt-review-warning').hidden = !review.warning;
    $('ppt-review-error').hidden = true;
    $('ppt-confirm-download').disabled = false;
    $('ppt-confirm-download').textContent = pptDownloadLabel(isDraft);
    const choices = review.pages.map((page, index) => new Option(pageHeading(page), String(index)));
    $('ppt-page-select').replaceChildren(...choices);
    showReviewSlide(review.index);
    $('ppt-review').showModal();
  }

  $('review-pptx').addEventListener('click', () => openPptReview(false));
  $('review-draft-pptx').addEventListener('click', () => openPptReview(true));

  $('ppt-review-close').addEventListener('click', () => $('ppt-review').close());
  $('ppt-review').addEventListener('cancel', event => {
    if (state.operation === 'ppt-bundle') event.preventDefault();
  });
  $('ppt-review').addEventListener('close', () => {
    const trigger = pptReviewTrigger(activeReview?.is_draft);
    activeReview = null;
    trigger.focus({preventScroll: true});
  });
  async function refreshReviewStyle(nextOverrides, nextFooter) {
    const review = activeReview;
    const project = state.project;
    if (!review || !project || state.operation) return;
    const keepIndex = review.index;
    const editedMap = new Map(review.pages.map((p, i) => [p.section_index ? `s:${p.section_index}:${i}` : `p:${i}`, {
      edited: review.scripts[i] !== p.speech, text: review.scripts[i]
    }]));
    state.operation = 'ppt-preview';
    $('ppt-review-error').hidden = true;
    if ($('ppt-page-layout')) $('ppt-page-layout').disabled = true;
    if ($('ppt-apply-style')) $('ppt-apply-style').disabled = true;
    try {
      const result = await api(presentationPath(project) + '/preview', {
        method: 'POST',
        body: JSON.stringify({
          revision: review.revision,
          template: review.templateId,
          mode: review.mode,
          source: review.source,
          allow_charge: review.mode === 'ai',
          footer_text: nextFooter,
          layout_overrides: nextOverrides,
          ...(review.customTemplateId ? { custom_template_id: review.customTemplateId } : {}),
        }),
      });
      const updated = {
        ...review,
        ...result,
        layoutOverrides: { ...nextOverrides },
        footerText: nextFooter,
        index: Math.min(keepIndex, result.pages.length - 1),
        scripts: result.pages.map((p, i) => {
          const prev = editedMap.get(p.section_index ? `s:${p.section_index}:${i}` : `p:${i}`);
          return prev?.edited ? prev.text : p.speech;
        }),
      };
      const key = [project.id, review.revision, review.source, review.templateId, review.mode].join('/');
      presentationReviews.set(key, updated);
      activeReview = updated;
      $('ppt-review-meta').textContent = updated.template + ' · ' + updated.pages.length + ' 页';
      const choices = updated.pages.map((page, index) => new Option(pageHeading(page), String(index)));
      $('ppt-page-select').replaceChildren(...choices);
      showReviewSlide(updated.index);
    } catch (error) {
      $('ppt-review-error').textContent = presentationError(error, review.is_draft);
      $('ppt-review-error').hidden = false;
    } finally {
      state.operation = null;
      if ($('ppt-apply-style')) $('ppt-apply-style').disabled = false;
      updateActions();
    }
  }

  $('ppt-page-layout')?.addEventListener('change', () => {
    const review = activeReview;
    const page = review?.pages?.[review.index];
    if (!page?.section_index) return;
    const next = { ...(review.layoutOverrides || {}), [String(page.section_index)]: $('ppt-page-layout').value };
    void refreshReviewStyle(next, review.footerText || '');
  });
  $('ppt-apply-style')?.addEventListener('click', () => {
    const review = activeReview;
    if (!review) return;
    void refreshReviewStyle(review.layoutOverrides || {}, ($('ppt-footer-input')?.value || '').trim());
  });
  $('ppt-prev').addEventListener('click', () => showReviewSlide(activeReview.index - 1));
  $('ppt-next').addEventListener('click', () => showReviewSlide(activeReview.index + 1));
  $('ppt-page-select').addEventListener('change', event => showReviewSlide(Number(event.target.value)));
  $('ppt-speech').addEventListener('input', event => {
    activeReview.scripts[activeReview.index] = event.target.value;
    updatePptReviewEditor();
  });
  $('ppt-reset-page').addEventListener('click', () => {
    const {index, pages, scripts} = activeReview;
    scripts[index] = pages[index].speech;
    showReviewSlide(index);
    $('ppt-speech').focus();
  });
  $('ppt-confirm-download').addEventListener('click', async () => {
    const review = activeReview;
    const project = state.project;
    if (!review || isBusy() || project?.id !== review.projectId || project.revision !== review.revision || state.dirty) return;
    state.operation = 'ppt-bundle';
    $('ppt-review-error').hidden = true;
    const button = $('ppt-confirm-download');
    button.textContent = '正在打包…';
    button.disabled = $('ppt-review-close').disabled = $('ppt-speech').readOnly = true;
    updateActions();
    try {
      const response = await api(presentationPath(project) + '/export', {
        method: 'POST', headers: {Accept: 'application/zip'},
        body: JSON.stringify({preview_id: review.preview_id, revision: review.revision, scripts: review.scripts})
      }, true);
      if (response.headers.get('Content-Type') !== 'application/zip') throw new Error('没有收到导出文件，请重试。');
      downloadPresentationFile(await response.blob(), downloadName(response, '知象-演示文稿与口播稿.zip'));
      if (!review.is_draft) setStep(4);
      $('ppt-review').close();
      notice(review.is_draft ? 'PPT 初稿和 Word 口播稿已打包下载。' : 'PPT 和 Word 已打包下载。', 'success', 6000);
    } catch (error) {
      if (error.code === 'presentation_preview_expired') review.expired = true;
      $('ppt-review-error').textContent = review.expired ? '预览已失效。返回后重新打开预览，再导出。'
        : presentationError(error, review.is_draft);
      $('ppt-review-error').hidden = false;
    } finally {
      state.operation = null;
      button.textContent = pptDownloadLabel(review.is_draft);
      button.disabled = Boolean(review.expired);
      $('ppt-review-close').disabled = $('ppt-speech').readOnly = false;
      updateActions();
      if (!$('ppt-review').open) pptReviewTrigger(review.is_draft).focus({preventScroll: true});
    }
  });

  function decodeFile(value, type) {
    return new Blob([Uint8Array.from(atob(value), char => char.charCodeAt(0))], {type});
  }

  function pageHeading(page) {
    return '第 ' + page.number + ' 页 · ' + page.title + (page.pending_evidence ? ' · 待核对' : page.ai ? ' · AI 初稿' : '');
  }

  function showScript(result) {
    const {name, pages, docx, warning, reused} = result;
    pptResult = {name, pages, docx};
    const assisted = pages.filter(page => page.ai).length;
    $('ppt-status').textContent = pages.length + ' 页口播初稿已写入备注' +
      (assisted ? ' · ' + assisted + ' 页由 AI 辅助' : ' · 本地整理');
    $('ppt-warning').textContent = warning || (assisted
      ? (reused ? '已复用上次策划，本次未调用模型。' : '') + '请核对 AI 口播与原文，其他页面由本地整理。' : '');
    $('ppt-warning').hidden = !$('ppt-warning').textContent;
    $('ppt-pages').replaceChildren();
    for (const page of pages) {
      $('ppt-pages').append(element('h3', '', pageHeading(page)),
        element('p', '', page.speech));
    }
    $('ppt-script').hidden = false;
    $('ppt-script').scrollIntoView({block: 'nearest'});
  }

  let customTemplatesLoaded = false;

  async function loadCustomTemplates(selectId = null) {
    const select = $('custom-ppt-select');
    if (!select) return;
    try {
      const data = await api('/presentation/templates', { cache: 'no-store' });
      const prev = selectId !== null ? selectId : select.value;
      const opts = [new Option('使用上方内置模板', '')];
      for (const item of data.templates || []) {
        opts.push(new Option(`自定义：${item.name}（${item.layout_count} 版式）`, item.id));
      }
      select.replaceChildren(...opts);
      select.value = opts.some(o => o.value === prev) ? prev : '';
      if ($('delete-custom-ppt')) $('delete-custom-ppt').hidden = !select.value;
    } catch (_) {}
  }

  $('upload-custom-ppt')?.addEventListener('click', () => $('custom-ppt-input')?.click());
  $('custom-ppt-input')?.addEventListener('change', async () => {
    const file = $('custom-ppt-input').files[0];
    $('custom-ppt-input').value = '';
    if (!file) return;
    const hint = $('custom-ppt-hint');
    if (hint) hint.textContent = '正在解析模板母版 ' + file.name + '…';
    const form = new FormData();
    form.append('file', file);
    try {
      const res = await api('/presentation/templates', { method: 'POST', body: form });
      await loadCustomTemplates(res.template.id);
      resetPresentation();
      if (hint) hint.textContent = `已导入「${res.template.name}」，点击「预览并编辑」或「直接导出」即可套用该真实母版！`;
    } catch (error) {
      if (hint) hint.textContent = error.message;
    }
  });
  $('custom-ppt-select')?.addEventListener('change', () => {
    if ($('delete-custom-ppt')) $('delete-custom-ppt').hidden = !$('custom-ppt-select').value;
    resetPresentation();
  });
  $('delete-custom-ppt')?.addEventListener('click', async () => {
    const id = $('custom-ppt-select')?.value;
    if (!id) return;
    try {
      await api('/presentation/templates/' + encodeURIComponent(id), { method: 'DELETE' });
      await loadCustomTemplates('');
      resetPresentation();
      if ($('custom-ppt-hint')) $('custom-ppt-hint').textContent = '已删除该自定义模板。';
    } catch (error) {
      if ($('custom-ppt-hint')) $('custom-ppt-hint').textContent = error.message;
    }
  });

  $('ppt-mode').addEventListener('change', resetPresentation);
  $('ppt-templates').addEventListener('change', () => {
    if ($('custom-ppt-select')) { $('custom-ppt-select').value = ''; if ($('delete-custom-ppt')) $('delete-custom-ppt').hidden = true; }
    resetPresentation();
  });
  $('ppt-word').addEventListener('click', () => {
    if (!pptResult) return;
    const type = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document';
    downloadPresentationFile(decodeFile(pptResult.docx, type), pptResult.name + '-逐页口播初稿.docx');
  });
  $('ppt-txt').addEventListener('click', () => {
    if (!pptResult) return;
    const text = pptResult.pages.map(page => pageHeading(page) + '\n' + page.speech).join('\n\n');
    downloadPresentationFile(new Blob(['\uFEFF', text], {type: 'text/plain;charset=utf-8'}),
      pptResult.name + '-逐页口播初稿.txt');
  });
  $('export-pptx').addEventListener('click', async () => {
    const project = state.project;
    if (isBusy() || project?.status !== 'confirmed' || state.dirty) return;
    const mode = $('ppt-mode').value;
    if (!acceptPresentationCharge(mode)) return;
    resetPresentation();
    state.operation = 'pptx';
    $('preview-error').hidden = true;
    setStep(4);
    updateActions();
    try {
      const type = 'application/vnd.openxmlformats-officedocument.presentationml.presentation';
      const template = $('ppt-templates').querySelector('input:checked').value;
      const customTemplateId = $('custom-ppt-select')?.value || null;
      const endpoint = presentationPath(project);
      if (mode !== 'classic' || customTemplateId) {
        const result = await api(endpoint, {method: 'POST', body: JSON.stringify({
          revision: project.revision, template, mode: mode === 'classic' ? 'smart' : mode, allow_charge: mode === 'ai',
          ...(customTemplateId ? { custom_template_id: customTemplateId } : {}),
        })});
        if (state.project !== project || state.dirty) return;
        downloadPresentationFile(decodeFile(result.pptx, type), result.name + '.pptx');
        showScript(result);
        return;
      }
      const params = new URLSearchParams({revision: project.revision, template});
      const path = endpoint + '.pptx?' + params;
      const response = await api(path, { cache: 'no-store', headers: { Accept: type } }, true);
      if (response.headers.get('Content-Type') !== type) throw new Error('没有收到演示文稿，请重新打开资料后重试。');
      const file = await response.blob();
      downloadPresentationFile(file, downloadName(response, '知象演示文稿.pptx'));
    } catch (error) {
      $('preview-error').textContent = error.status === 409 || error.status === 404
        ? '确认内容已变化或资料已删除，请从「我的资料」重新打开。' : error.message;
      $('preview-error').hidden = false;
      setStep(3);
    } finally {
      state.operation = null;
      updateActions();
    }
  });
  $('summary-dialog').addEventListener('close', () => $('summary-content').replaceChildren());
  $('choose-file').addEventListener('click', () => $('file-input').click());
  $('paste-text-open')?.addEventListener('click', () => {
    if (!canLeave()) return;
    $('paste-error').hidden = true;
    $('paste-dialog').showModal();
    $('paste-body').focus();
  });
  $('paste-close')?.addEventListener('click', () => $('paste-dialog').close());
  $('paste-cancel')?.addEventListener('click', () => $('paste-dialog').close());
  $('paste-form')?.addEventListener('submit', submitPaste);
  $('pdf-range-close')?.addEventListener('click', () => { pendingPdfFile = null; $('pdf-range-dialog').close(); });
  $('pdf-range-cancel')?.addEventListener('click', () => { pendingPdfFile = null; $('pdf-range-dialog').close(); });
  $('pdf-range-form')?.addEventListener('submit', async event => {
    event.preventDefault();
    if (!pendingPdfFile) { $('pdf-range-dialog').close(); return; }
    const start = Number($('pdf-page-start').value);
    const end = Number($('pdf-page-end').value);
    if (!Number.isInteger(start) || !Number.isInteger(end) || start < 1 || end < start) {
      $('pdf-range-error').textContent = '请填写有效的起止页码（起始页须大于 0 且不大于结束页）。';
      $('pdf-range-error').hidden = false;
      return;
    }
    $('pdf-range-error').hidden = true;
    await upload(pendingPdfFile, { start, end });
  });
  $('file-input').addEventListener('change', () => upload($('file-input').files[0]));
  ['dragenter', 'dragover'].forEach(name => $('drop-zone').addEventListener(name, event => { event.preventDefault(); if (!state.operation) $('drop-zone').classList.add('dragover'); }));
  ['dragleave', 'drop'].forEach(name => $('drop-zone').addEventListener(name, event => { event.preventDefault(); $('drop-zone').classList.remove('dragover'); }));
  $('drop-zone').addEventListener('drop', event => { if (event.dataTransfer.files.length > 1) notice('当前每次处理一份资料，请只选择一个文件。'); else upload(event.dataTransfer.files[0]); });
  $('refresh-projects').addEventListener('click', () => loadProjects());
  $('delete-all-projects').addEventListener('click', deleteAllProjects);
  $('open-reusable-draft').addEventListener('click', () => {
    const id = state.project?.reusable_draft?.id;
    if (id) selectProject(id);
  });
  $('toggle-projects').addEventListener('click', () => setRecentFold(!historyCollapsed));
  $('recent-select').addEventListener('change', async event => { const id = event.target.value; if (id) await selectProject(id); $('recent-select').value = state.project?.id || ''; });
  $('distill').addEventListener('click', distill);
  $('draft-form').addEventListener('submit', saveDraft);
  $('confirm-draft').addEventListener('click', confirmDraft);
  $('open-preview').addEventListener('click', () => openConfirmedView());
  $('open-mindmap').addEventListener('click', openMindmap);
  $('open-groups').addEventListener('click', openGroups);
  $('open-creation').addEventListener('click', () => openCreation('self'));
  $('make-video').addEventListener('click', () => openCreation('silent'));
  $('creation-dialog').addEventListener('close', () => { if (!$('confirmed-note').hidden) setStep(3); });
  $('knowledge-map').addEventListener('close', () => $('open-groups').focus({preventScroll:true}));
  $('mindmap-preview').addEventListener('close', () => $('open-mindmap').focus({ preventScroll: true }));
  $('review-draft').addEventListener('click', reviewDraft);
  $('open-content-review').addEventListener('click', () => selectEditor(state.editor === 'review' ? 'overview' : 'review', true));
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
      citationEdits.size > 0 ||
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
    $('home-library').append(recent);
    if (fresh) {
      // Consume the fresh-start link once; later refreshes must restore the uploaded project.
      url.searchParams.delete('new');
      window.history.replaceState(null, '', url.pathname + url.search + url.hash);
      remember(null);
      renderProject(null);
    }
    await Promise.all([loadConfig(), loadProjects()]);
    const id = fresh || state.project || state.operation || !$('demo').hidden ? null : remembered();
    if (id) await selectProject(id, true);
    updateActions();
  }
  start();
})();
