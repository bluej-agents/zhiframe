export function createAnimationPreview(dialog) {
  const byId = id => dialog.querySelector('#preview-' + id);
  const scene = byId('scene');
  const picker = byId('picker');
  const play = byId('play');
  const previous = byId('previous');
  const next = byId('next');
  const progress = byId('progress');
  let scenes = [];
  let index = 0;
  let timer;
  let deadline;
  let remaining;
  let ended;

  function pause() {
    if (timer !== undefined) {
      clearTimeout(timer);
      timer = undefined;
      remaining = Math.max(0, deadline - performance.now());
    }
    play.textContent = '播放';
  }

  function show(indexToShow) {
    index = indexToShow;
    ended = false;
    const { label, title, body, topics } = scenes[index];
    const card = document.createElement('div');
    card.className = 'preview-scene-card';
    const marker = document.createElement('p');
    marker.className = 'preview-scene-label';
    marker.textContent = label;
    const heading = document.createElement('h3');
    heading.textContent = title;
    card.append(marker, heading);
    if (topics) {
      const recap = document.createElement('ul');
      for (const topic of topics) {
        const item = document.createElement('li');
        item.textContent = topic;
        recap.append(item);
      }
      card.append(recap);
    } else {
      const copy = document.createElement('p');
      copy.className = 'preview-scene-copy';
      copy.textContent = body;
      card.append(copy);
    }
    scene.replaceChildren(card);
    scene.scrollTop = 0;
    scene.dataset.scene = String(index);
    picker.value = String(index);
    progress.value = index + 1;
    previous.disabled = index === 0;
    next.disabled = index === scenes.length - 1;
    const characters = (body ?? topics.join('')).length;
    remaining = Math.min(18000, Math.max(5000, characters * 220));
  }

  function startPlayback() {
    play.textContent = '暂停';
    deadline = performance.now() + remaining;
    timer = setTimeout(() => {
      timer = undefined;
      if (index < scenes.length - 1) {
        show(index + 1);
        startPlayback();
      } else {
        ended = true;
        play.textContent = '重播';
      }
    }, remaining);
  }

  function seek(indexToShow) {
    pause();
    show(indexToShow);
  }

  play.addEventListener('click', () => {
    if (timer !== undefined) { pause(); return; }
    if (ended) show(0);
    startPlayback();
  });
  previous.addEventListener('click', () => seek(index - 1));
  next.addEventListener('click', () => seek(index + 1));
  picker.addEventListener('change', () => seek(Number(picker.value)));
  scene.addEventListener('focus', () => { if (timer !== undefined) pause(); });
  dialog.querySelector('#close-preview').addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => {
    pause();
    scenes = [];
    scene.replaceChildren();
    picker.replaceChildren();
  });

  return {
    open(draft) {
      scenes = [
        { label: '开场', title: draft.title, body: draft.summary },
        ...draft.sections.map(({ title, body }, i) => ({ label: '重点 ' + (i + 1), title, body })),
        { label: '回顾', title: '记住这些重点', topics: draft.sections.map(section => section.title) },
      ];
      picker.replaceChildren(...scenes.map(({ label }, i) => new Option(label, i)));
      progress.max = scenes.length;
      show(0);
      dialog.showModal();
    },
  };
}
