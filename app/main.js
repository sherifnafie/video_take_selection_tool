'use strict';
/* Start, tabs, buttons, keys, dragging, and looking for changes on the server every few seconds. */

/* ---------- views and messages ---------- */

function show(name) {
  if (name === view) return draw();
  view = name;
  for (const id of ['judge', 'record', 'raw']) $('#' + id).hidden = id !== name;
  if (name === 'judge') {
    if (currentTake) pickTake(currentTake, false);
    else openSection(currentSection);
    return;
  }
  player.pause();
  player.take = null;
  if (recordings.noPeaks) {
    recordings.noPeaks = false;
    $('#raw').dataset.ready = '';
  }
  draw();
}

let toastTimer;

function toast(text) {
  $('#toast').textContent = text;
  $('#toast').classList.add('on');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $('#toast').classList.remove('on'), 2600);
}

const KEYS = [
  ['Space', 'play or pause'],
  ['0', 'from the start of the take'],
  ['↑ ↓', 'take above, take below'],
  ['Tab ⇧Tab', 'next section, section before (Enter works too)'],
  ['N', 'next section with new takes'],
  ['⇧↑ ⇧↓', 'rank higher, lower'],
  ['1 to 9', 'put on this place'],
  ['X', 'trash, or out of the trash'],
  ['C', 'compare with the take it competes with'],
  ['V', 'voice only: use the sound without the picture'],
  ['M', 'move to another section'],
  ['← →', 'one second back, forward'],
  ['I O', 'start or end the take at the white line'],
  ['S', 'split at the white line'],
  ['K', 'false start is a real take after all'],
  ['T', 'note on this take'],
  ['R', 'retake this section'],
  ['Z', 'undo'],
];

function showHelp() {
  const row = ([keys, text]) =>
    `<div>${keys.split(' ').map(k => (k === 'to' ? k : `<kbd>${k}</kbd>`)).join(' ')}</div><div>${text}</div>`;
  openDialog(`<h2>Keys</h2>
    <div class="keys">${KEYS.map(row).join('')}</div>
    <div class="foot">
      <label><input type="checkbox" id="autoplay" ${autoplay ? 'checked' : ''}> play a take as soon as I pick it</label>
      <button data-close autofocus>Close</button>
    </div>`);
  $('#autoplay').onchange = e => {
    autoplay = e.target.checked;
    store.set('autoplay', autoplay ? '' : 'off');
  };
}

/* ---------- mouse ---------- */

addEventListener('pointerdown', () => { mouseDown = true; }, true);
for (const type of ['click', 'keydown', 'dragstart', 'blur']) {
  addEventListener(type, e => {
    if (type !== 'blur' || e.target === window) mouseDown = false;
  }, true);
}
for (const type of ['pointerup', 'pointercancel']) {
  addEventListener(type, () => setTimeout(() => {
    mouseDown = false;
    if (drawLater) draw();
  }), true);
}

// who starts to write a note wants the film to stop
document.addEventListener('focusin', e => {
  if (film && ['note', 'snote'].includes(e.target.id)) toggleFilm();
});

// the buttons under the player, by their data-a
const BAR_ACTIONS = {
  up: () => moveRank(-1),
  down: () => moveRank(1),
  trash: toggleTrash,
  compare: compareTakes,
  voice: toggleVoiceOnly,
  move: moveTake,
  split: splitTake,
  join: joinNext,
  keep: falseStartIsTake,
  reset: originalCut,
};

// what a click does: [where, what]. The first one that fits counts
const CLICKS = [
  ['#tabs button', el => {
    if (film) toggleFilm();
    show(el.dataset.v);
  }],
  ['.sec', el => {
    if (film) toggleFilm();
    openSection(el.dataset.s, autoplay);
  }],
  ['[data-fold]', el => {
    unfolded[el.dataset.fold] = !unfolded[el.dataset.fold];
    drawList();
  }],
  ['#list .take', el => {
    if (film) toggleFilm();
    if (el.dataset.t === currentTake) player.toggle();
    else pickTake(el.dataset.t);
  }],
  ['#bar [data-a]', el => BAR_ACTIONS[el.dataset.a]()],
  ['#play', () => player.toggle()],
  ['#film', toggleFilm],
  ['#newgo', nextNew],
  ['#retake', toggleRetake],
  ['[data-old]', trashOlder],
  ['#keys', showHelp],
  ['[data-go]', el => {
    show('judge');
    openSection(el.dataset.go);
  }],
  ['#words [data-from]', el => {
    player.stopAt = player.take.end;
    player.play(Math.max(player.take.start, +el.dataset.from - .05));
  }],
];

document.addEventListener('click', e => {
  if (!data) return;
  const hit = selector => e.target.closest(selector);
  if (e.detail) hit('button')?.blur();  // or Space would press it again
  for (const [selector, action] of CLICKS) {
    const el = hit(selector);
    if (el) return action(el);
  }
});

/* ---------- dragging takes ---------- */

let draggedId = null;

function endDrag() {
  draggedId = null;
  for (const el of $$('.drop')) el.classList.remove('drop');
}

document.addEventListener('dragstart', e => {
  const el = e.target.closest?.('.take');
  if (!el) return;
  draggedId = el.dataset.t;
  e.dataTransfer.effectAllowed = 'move';
  e.dataTransfer.setData('text/plain', draggedId);
});

document.addEventListener('dragover', e => {
  const onTake = e.target.closest?.('#list .take');
  const onSection = e.target.closest?.('.sec');
  if (!draggedId || !(onTake || onSection)) return;
  e.preventDefault();
  for (const el of $$('.drop')) el.classList.remove('drop');
  onTake?.classList.add('drop');
});

document.addEventListener('drop', e => {
  const target = e.target.closest?.('#list .take')?.dataset.t;
  const targetSection = e.target.closest?.('.sec')?.dataset.s;
  const id = draggedId;
  endDrag();
  if (!id) return;
  e.preventDefault();
  if (targetSection) return sendTo(id, targetSection);
  if (!target || target === id || section(currentSection).free) return;

  const ids = groups(currentSection).ranked.map(t => t.id).filter(x => x !== id);
  const onNew = isNew(take(target));  // the new takes stand above the ranking: dropped there means first place
  if (onNew && ids.length && isNew(take(id))) return;
  const i = ids.indexOf(target);
  placeAt(id, onNew ? 0 : i < 0 ? ids.length : i);
});

document.addEventListener('dragend', endDrag);

/* ---------- keys ---------- */

const jump = by => {
  const t = player.take;
  if (!t) return;
  player.time = by < 0 ? Math.max(t.start, player.time + by) : Math.min(t.end - .02, player.time + by);
  drawPlayhead();
};

const JUDGE_KEYS = {
  ArrowDown: e => (e.shiftKey ? moveRank(1) : stepTake(1)),
  ArrowUp: e => (e.shiftKey ? moveRank(-1) : stepTake(-1)),
  ArrowLeft: () => jump(-1),
  ArrowRight: () => jump(1),
  Enter: e => stepSection(e.shiftKey ? -1 : 1),
  Tab: e => stepSection(e.shiftKey ? -1 : 1),
  Delete: toggleTrash,
  x: toggleTrash,
  c: compareTakes,
  v: toggleVoiceOnly,
  m: moveTake,
  s: splitTake,
  k: falseStartIsTake,
  r: toggleRetake,
  t: () => $('#note')?.focus(),
  0: () => player.take && player.play(player.take.start),
  i: () => {
    const t = player.take;
    if (t && player.time < t.end - .2) setCut(player.time, t.end, 'in');
  },
  o: () => {
    const t = player.take;
    if (t && player.time > t.start + .2) setCut(t.start, player.time, 'out');
  },
};

// in a text field only these keys mean something else
function keyInField(e) {
  if (e.key === 'Tab' && view === 'judge' && !dialog.open) {
    e.preventDefault();
    e.target.blur();
    stepSection(e.shiftKey ? -1 : 1);
  } else if (e.key === 'Escape' || (e.key === 'Enter' && !e.shiftKey && e.target.type !== 'search')) {
    e.target.blur();
    e.preventDefault();
  }
}

function keyInDuel(e) {
  const action = {
    ArrowLeft: () => duel.win(0),
    ArrowRight: () => duel.win(1),
    ' ': () => duel.again(),
    1: () => duel.one(0),
    2: () => duel.one(1),
  }[e.key];
  if (!action) return;
  e.preventDefault();
  action();
}

document.addEventListener('keydown', e => {
  if (!data) return;
  const key = e.key;
  if (key === 'Escape' && dialog.open) {
    e.preventDefault();
    dialog.close();
    return;
  }
  if (/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return keyInField(e);
  if (e.ctrlKey || e.metaKey || e.altKey) {
    if ((e.ctrlKey || e.metaKey) && key === 'z') {
      e.preventDefault();
      undo();
    }
    return;
  }
  if (e.repeat && !key.startsWith('Arrow')) {
    e.preventDefault();
    return;
  }
  if (dialog.open) {
    if (duel) keyInDuel(e);
    return;
  }

  const letter = key.length === 1 ? key.toLowerCase() : key;
  if (key === '?') return showHelp();
  const everywhere = { ' ': () => player.toggle(), z: undo, n: nextNew }[letter];
  if (everywhere) {
    e.preventDefault();
    return everywhere();
  }
  if (view !== 'judge') return;

  if (JUDGE_KEYS[letter]) {
    e.preventDefault();
    if (film && key !== 'r' && key !== 'x') toggleFilm();  // retake and trash don't stop the film
    JUDGE_KEYS[letter](e);
  } else if (/^[1-9]$/.test(key) && currentTake) {
    e.preventDefault();
    if (section(currentSection).free) moveRank(-1);
    else placeAt(currentTake, +key - 1);
  }
});

/* ---------- start and staying up to date ---------- */

addEventListener('resize', () => {
  if (!data) return;
  drawPlayhead();
  $('#raw').dataset.ready = '';
  if (view === 'raw') drawRecordings();
});

// #b1 at the end of the address opens this section
addEventListener('hashchange', () => {
  const id = location.hash.slice(1);
  if (!data || id === currentSection || !section(id)) return;
  if (view !== 'judge') show('judge');
  openSection(id);
});

function drawEmpty(problem) {
  $('#empty').hidden = false;
  $('#empty').innerHTML = `
    <h2>No takes yet</h2>
    <p>This is where you will listen to all takes of your film and pick the best ones.</p>
    <p>Your agent has to do its part first: copy the recordings, write down what is said and sort it by the sections of your script.
      Ask it to read <b>AGENTS.md</b> and go on from there.</p>
    <p>You can leave this page open. The takes show up here by themselves.</p>
    ${problem ? `<p class="problem">${esc(problem)}</p>` : ''}
    ${project ? `<p class="small">Project folder: ${esc(project.project)}</p>` : ''}`;
}

function drawTitle() {
  if (!project) return;
  document.title = `Takes · ${project.title}`;
  $('#title').textContent = project.title;
  $('#title').title = project.project;
}

async function start() {
  autoplay = store.get('autoplay') !== 'off';
  for (;;) {
    let problem = '';
    try {
      if (await load()) break;
    } catch (e) {
      problem = e instanceof TypeError ? 'The server does not answer.' : e.message;
    }
    drawTitle();
    drawEmpty(problem);
    await sleep(3000);
  }
  drawTitle();
  document.body.classList.remove('waiting');
  $('#empty').hidden = true;
  $('#judge').hidden = false;

  const wanted = [location.hash.slice(1), store.get('section:' + project.id)].find(id => id && section(id));
  openSection(wanted || sections[0].id, false);
  setInterval(look, 5000);
}

// new takes, changes from another window, a recording that could not be played before
async function look() {
  const status = $('#saved');
  let now;
  try {
    const reply = await fetch('/api/stamp');
    if (!reply.ok) throw new Error();
    now = await reply.json();
    if (serverDown) {
      serverDown = false;
      missing.clear();
    }
  } catch {
    serverDown = true;
    if (player.take && player.el.error) drawStage(player.take);
    if (!saving) {
      status.className = 'err';
      status.textContent = 'The server does not answer';
    }
    return;
  }
  if (now.project !== project.id) {  // another project runs on this port now
    if (!saving) location.reload();
    return;
  }
  if (!saving && status.className) {
    status.className = '';
    status.textContent = '';
  }

  const newTakes = now.stamp && now.stamp !== data.stamp;
  if ((newTakes || now.rev !== decisions.rev) && !saving && !waveView.drag && !mouseDown) {
    try {
      if (!await load()) return;
    } catch {
      return;
    }
    if (newTakes) $('#raw').dataset.ready = '';
    if (!section(currentSection)) currentSection = sections[0].id;
    drawTitle();
    follow();
    if (newTakes) toast('New takes have come in');
  }
  if (!player.on) tryAgain();
  duel?.refresh();
}

start();
