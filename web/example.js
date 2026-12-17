// A self-contained walkthrough. Only fixed excerpts from examples/stage-1/chat-to-agent.txt.
// Never submit the example or use a real project's storage, API, or model settings.
const points = [
  {
    title: '工具执行',
    body: '模型提出请求，工具读取获准访问的文章。',
    source: '例如，周报助手可以请求一个读取文件的工具，并传入允许访问的文件标识。真正读取文件的是运行工具的程序，而不是那段描述读取动作的文字。',
  },
  {
    title: '结果反馈',
    body: '遇到打不开的文件，助手应说明情况，请用户补充。',
    source: '下一步可以是向用户说明缺少哪份资料，请用户补充，或者在用户同意后只处理已经取得的文章。它不应该把缺失文件当成已经读过，也不该凭空写出那篇文章的观点。',
  },
  {
    title: '任务记录',
    body: '记下已读文章和待核对内容，方便中断后继续。',
    source: '为了把较长任务接起来，设计者还可以保存当前进度：哪些文章已读取，哪些内容尚待核对，草稿是否经过修改。这样的任务记录有助于刷新页面或中断后继续处理。',
  },
  {
    title: '人工确认',
    body: '周报生成后，要等用户核对并批准才能发送。',
    source: '系统先提供可编辑草稿，再由用户核对并明确批准发送，是一种设计选择。这样，模型可以承担资料处理，而用户仍能决定哪些内容对外表达。',
  },
];
const title = '从聊天到执行任务，Agent 究竟多了什么？';
const lead = '当你请AI“把这周收集的三篇文章整理成一份周报”，可能得到两种不同的结果：一种是如何整理周报的建议，另一种是系统实际读取指定文章、归纳内容，最后在指定位置生成一份草稿。';
const summary = '以周报助手为例，看看 Agent 怎样把一个请求变成可以核对的工作。';
const script = [title, summary, ...points.map(p => p.body)].join('\n\n');
const slides = ['查看提炼结果', '试试原文核对', '确认并预览导图', '查看全部成果'];
const icon = name => '<svg class="ico" aria-hidden="true"><use href="#i-' + name + '"/></svg>';

function download(text, name) {
  const url = URL.createObjectURL(new Blob([text], {type:'text/plain;charset=utf-8'}));
  const link = document.createElement('a');
  link.href = url;
  link.download = '知象示例-' + name + '.txt';
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function createExample(root, showStep, leave, upload) {
  let step, checked, fixed, timer, current, fromOutputs;
  const get = selector => root.querySelector(selector);
  const button = (action, label, style='secondary') =>
    '<button type="button" class="button ' + style + '" data-action="' + action + '">' + label + '</button>';

  function pause() {
    clearInterval(timer);
    timer = null;
    if (get('[data-action=play]')) get('[data-action=play]').textContent = current === points.length - 1 ? '重播' : '播放';
  }

  function select(index) {
    current = index;
    root.querySelectorAll('.branch').forEach((node, i) => {
      node.classList.toggle('revealed', i <= index);
      node.setAttribute('aria-pressed', String(i === index));
    });
    get('.caption').textContent = points[index].body;
    get('[data-action=overview]').hidden = index === points.length - 1;
    get('.demo-counter').textContent = '0' + (index+1) + ' / 04';
    if (index === points.length - 1) pause();
  }

  function play() {
    if (timer) { pause(); return; }
    if (current === points.length - 1) select(0);
    get('[data-action=play]').textContent = '暂停';
    timer = setInterval(() => select(current + 1), 4200);
  }

  function content() {
    if (step === 0) return `
      <section class="walk-card">
        <p class="eyebrow">示例资料 · 中文 TXT 节选</p>
        <h2>${title}</h2>
        <p>${lead}</p>
        <details><summary>展开另外四段原文</summary>
          ${points.map((p,i) => '<p>' + (i+1) + '. ' + p.source + '</p>').join('')}
        </details>
      </section>`;
    if (step === 1) return `
      <section class="walk-card">
        <h2>周报助手的 4 条重点</h2>
        <p>点开任意一条，看看它来自哪段原文。</p>
        ${points.map((p,i) => `<details class="example-point">
          <summary><b>0${i+1}　${p.title}</b><span>${p.body}</span><em>原文依据</em></summary>
          <blockquote>${p.source}</blockquote>
        </details>`).join('')}
      </section>`;
    if (step === 2) return `
      <section class="walk-card">
        <h2>周报写完，就能直接发出去吗？</h2>
        <p>这里特意改动了第 4 条重点。试试用原文检查这句话。</p>
        <div class="comparison">
          <div><h3>待核对的重点</h3><p>${fixed ? points[3].body : '周报生成后，无需用户批准就能直接发送。'}</p></div>
          <div><h3>原文依据</h3><p>${points[3].source}</p></div>
        </div>
        <div role="status" class="check-feedback">
          ${!checked ? button('check','核对内容','primary') : fixed ? '✓ 已修正，保留了原文中的批准条件。' :
            '<b>与原文不符</b>　这句话省略了用户批准这一步。' + button('fix','改为原文的意思','primary')}
        </div>
      </section>`;
    if (step === 3) return `
      <div class="walk-canvas">
        <div class="demo-top"><span>周报助手 · 无声动画预览</span><span class="demo-counter"></span></div>
        <div class="example-map">
          <strong>执行任务</strong>
          ${points.map((p,i) => `<button type="button" data-branch="${i}" class="branch">
            <svg viewBox="0 0 120 64" aria-hidden="true" preserveAspectRatio="none"><path pathLength="1" d="M120 63 C55 63 64 2 0 2"/></svg>
            ${p.title}
          </button>`).join('')}
        </div>
        <p class="caption"></p>
        <div class="demo-transport">${button('play','播放')}${button('overview','查看全图')}<span>点击分支看重点</span></div>
      </div>`;
    return `
      <div class="outputs">
        <article>${icon('file')}<h2>知识摘要</h2><p>回看四条重点与对应原文。</p><div>${button('points','查看内容')}</div></article>
        <article>${icon('map')}<h2>思维导图</h2><p>查看四个分支，点击切换重点。</p><div>${button('overview','查看全图')}</div></article>
        <article>${icon('script')}<h2>讲解文案</h2><p>下载这份示例的讲解文案。</p><div>${button('text','下载文案 TXT')}</div></article>
        <article>${icon('film')}<h2>讲解动画</h2><p>示例可在浏览器播放。使用自己的资料可导出无声 MP4。</p><div>${button('replay','重播动画')}</div></article>
      </div>`;
  }

  function show(next, overview=false) {
    pause();
    fromOutputs = step === 4 && next === 1;
    step = next;
    showStep(step);
    // Markup here only interpolates fixed, bundled example strings.
    root.innerHTML = `
      <header class="demo-header">
        <div><p class="eyebrow">预制示例 · 不调用模型 · 不保存到我的资料</p>
          <h1 tabindex="-1">${['先读一份资料','看看知象整理了什么','对照原文，确认内容','看重点如何连成一张图','这份资料能做成什么？'][step]}</h1>
        </div>
        <button type="button" class="text-button" data-action="exit">退出示例 ×</button>
      </header>
      ${content()}
      <div class="demo-foot">
        ${step ? button('back','← 上一步') : '<span>示例 1 / 5</span>'}
        ${fromOutputs ? button('next','返回成果 →','primary') : step === 4 ? button('upload','上传我的资料','primary') : button('next',slides[step] + ' →','primary')}
      </div>`;
    if (step === 2) get('[data-action=next]').disabled = !fixed;
    if (step === 3) {
      // Let the first branch draw out from the center, including on replay.
      get('.example-map').getBoundingClientRect();
      select(overview ? points.length - 1 : 0);
      if (!overview && !matchMedia('(prefers-reduced-motion: reduce)').matches) play();
    }
    get('h1').focus({preventScroll:true});
    window.scrollTo(0,0);
  }

  root.addEventListener('click', event => {
    const target = event.target.closest('button');
    if (!target) return;
    if (target.dataset.branch !== undefined) {
      select(Number(target.dataset.branch));
      pause();
      return;
    }
    switch (target.dataset.action) {
      case 'exit': leave(); break;
      case 'back': show(step-1); break;
      case 'next': if (step !== 2 || fixed) show(fromOutputs ? 4 : step+1); break;
      case 'check': checked = true; show(2); get('[data-action=fix]').focus(); break;
      case 'fix': fixed = true; show(2); get('[data-action=next]').focus(); break;
      case 'play': play(); break;
      case 'points': show(1); break;
      case 'overview':
        if (step === 3) select(points.length - 1);
        else show(3,true);
        break;
      case 'replay': show(3); break;
      case 'text': download(script,'讲解文案'); break;
      case 'upload': upload(); break;
    }
  });
  document.addEventListener('visibilitychange', () => { if (document.hidden) pause(); });
  return {
    start() { checked = fixed = false; root.hidden = false; show(0); },
    stop() { pause(); root.hidden = true; root.replaceChildren(); },
  };
}
