'use strict';
/* The main view: sections on the left, the current take in the middle, all takes of the section on the right.
   Everything is drawn again after every change, so nothing here has to be kept up to date by hand. */

let mouseDown = false;  // nothing is redrawn while the button is down, or the click would be lost
let drawLater = false;

function draw() {
  if (mouseDown) {
    drawLater = true;
    return;
  }
  drawLater = false;
  if (view === 'judge') {
    drawSections();
    drawHead();
    drawList();
    drawBar();
    drawWords();
    drawDetails();
    drawPlayhead();
  } else if (view === 'record') {
    drawRecord();
  } else {
    drawRecordings();
  }
  drawTop();
}

function drawTop() {
  const states = data.sections.map(stateOf);
  const count = state => states.filter(s => s === state).length;
  $('#sum').textContent = `${count('done')} of ${states.length} sections ranked, ${count('todo')} to judge, `
    + `${count('none')} without a take, ${count('retake')} to retake`;
  $('#sum').title = $('#sum').textContent;

  const fresh = sectionsWithNew().length;
  $('#newgo').hidden = !fresh;
  $('#newgo').innerHTML = `${fresh} ${fresh === 1 ? 'section' : 'sections'} with new takes<kbd>N</kbd>`;
  for (const tab of $$('#tabs button')) tab.classList.toggle('on', tab.dataset.v === view);
}

/* ---------- left: sections ---------- */

const STATE_TEXT = { done: 'ranked', todo: 'not ranked yet', none: 'no take', retake: 'retake', free: '' };

function drawSections() {
  const box = $('#secs');
  const scroll = box.scrollTop;
  let scene = null;
  box.innerHTML = sections.map(s => {
    const g = groups(s.id);
    const state = stateOf(s);
    const count = g.ranked.length + g.open.length || (s.free ? '0' : 'none');
    const fresh = g.fresh.length;
    const states = [STATE_TEXT[state], fresh && `${fresh} new`].filter(Boolean).join(', ');
    const tip = esc(planOf(s) + (states ? ` (${states})` : ''));
    const heading = s.scene === scene ? '' : `<h3>${esc(s.scene)}</h3>`;
    scene = s.scene;
    return `${heading}
      <button class="sec ${s.id === currentSection ? 'on' : ''}" data-s="${esc(s.id)}" title="${tip}" aria-label="${tip}">
        <i class="dot ${state}"></i>
        <span class="tx">${esc(planOf(s))}</span>
        <span class="n">${fresh ? `<b class="nw">${fresh} new</b>` : ''}<span>${count}${s.cam ? ' ▣' : ''}</span></span>
      </button>`;
  }).join('');
  box.scrollTop = scroll;
}

/* ---------- middle: script, player, take ---------- */

function drawHead() {
  const focused = document.activeElement;
  if (focused?.id === 'snote') {
    if (focused.dataset.s === currentSection) return;  // somebody is typing there
    focused.blur();
  }
  const s = section(currentSection);
  const choice = sectionChoice(currentSection);
  const directions = directionsOf(s);
  const older = s.lines.filter(l => l.old);
  const fresh = groups(currentSection).fresh.length;
  const camera = s.cam === 'both' ? 'part to camera, part voice only' : s.cam ? '▣ to camera' : 'voice only';

  let html = `
    <div class="row">
      <b>${esc(s.id)}</b>
      ${s.free ? '' : chip(camera)}
      <span>${esc(s.scene)}</span>
      <span class="sp"></span>
      ${s.free ? '' : `<button id="retake" class="${choice.retake ? 'on-w' : ''}" aria-pressed="${!!choice.retake}">
        ${choice.retake ? 'Marked for retake' : 'Retake'}<kbd>R</kbd></button>`}
    </div>
    <p class="plan">${esc(planOf(s))}</p>`;
  if (directions) html += `<p class="dir">${esc(directions)}</p>`;
  if (older.length) {
    const wording = older.map(l => esc(l.old)).join(' ');
    html += `<details ${store.get('old') ? 'open' : ''}><summary>Earlier wording</summary>${wording}</details>`;
  }
  if (choice.retake || choice.note) {
    html += `<input id="snote" data-s="${esc(s.id)}" placeholder="What should be different in the retake?" value="${esc(choice.note)}">`;
  }
  if (choice.retake && fresh) {
    html += `<p class="dir new">Marked for retake, ${fresh === 1 ? '1 new take is' : fresh + ' new takes are'} in</p>`;
  }
  $('#head').innerHTML = html;

  const details = $('#head details');
  if (details) details.ontoggle = () => store.set('old', details.open ? '1' : '');
  const note = $('#snote');
  if (note) note.onchange = () => saveSectionChoice(note.dataset.s, { note: note.value.trim() });
}

function drawPlayButton() {
  const button = $('#play');
  if (button) button.innerHTML = (player.on ? 'Pause' : 'Play') + '<kbd>Space</kbd>';
}

function drawBar() {
  const t = currentTake && take(currentTake);
  if (!t) {
    $('#bar').innerHTML = '';
    return;
  }
  const button = (action, text, key, more = '') =>
    `<button data-a="${action}" ${more}>${text}${key ? `<kbd>${key}</kbd>` : ''}</button>`;
  const following = followingTake(t);
  const buttons = ['<button id="play" class="main"></button>'];

  if (t.status === 'trash') {
    buttons.push(button('trash', 'Take out of trash', 'X', 'class="act"'));
  } else if (t.kind === 'falsestart') {
    buttons.push(button('keep', 'This is a real take', 'K', 'class="act"'));
  } else {
    buttons.push(
      button('up', 'Rank higher', '⇧↑'),
      button('down', 'Lower', '⇧↓', t.rank ? '' : 'disabled'),
      button('trash', 'Trash', 'X'),
      button('compare', 'Compare', 'C'),
    );
  }
  if (t.src.kind !== 'sound') {
    buttons.push(button('voice', 'Voice only', 'V', `class="${t.voiceOnly ? 'act' : ''}" aria-pressed="${t.voiceOnly}"`));
  }
  buttons.push(
    button('move', 'Move to…', 'M'),
    button('split', 'Split here', 'S', 'title="Cuts this take in two at the white line"'),
    button('join', 'Join next', '', following
      ? `title="Adds ${esc(following.id)}, which follows in the same recording"`
      : 'disabled title="No take follows in this recording"'),
  );
  if (t.adjusted) buttons.push(button('reset', 'Original cut'));
  $('#bar').innerHTML = buttons.join('') + '<span class="time"></span>';
  drawPlayButton();
}

function drawWords() {
  const t = currentTake && take(currentTake);
  $('#words').innerHTML = !t ? '' : compareWithScript(t, section(currentSection)).map(w => (w.start == null
    ? `<span class="mis" title="in the script, not said">${esc(w.word)}</span>`
    : `<span class="${w.mark}" data-from="${w.start}" data-to="${w.end}">${esc(w.word)}</span>`)).join(' ');
  wordSpans = $$('#words [data-from]').map(el =>
    ({ el, start: +el.dataset.from - .02, end: +el.dataset.to + .02, spoken: false }));
}

function drawDetails() {
  const box = $('#more');
  const t = currentTake && take(currentTake);
  if (!t) {
    box.innerHTML = `<p>${section(currentSection).free ? 'Pick something on the right.' : 'Nothing to play here yet.'}</p>`;
    return;
  }
  if ($('#note') && document.activeElement === $('#note')) return;  // somebody is typing there
  const sync = t.src.kind !== 'sound' && syncOf(t);
  const mic = micOf(t);
  const heard = sync ? ` Sound: ${esc(fileName(mic.file))}, match ${esc(sync.confidence)}.` : '';
  box.innerHTML = `
    <div>${chipsOf(t)} ${esc(t.remark)}</div>
    <textarea id="note" rows="1" placeholder="Your note on this take (T)">${esc(t.note)}</textarea>
    <div class="src">
      ${esc(fileName(t.src.file))}, ${minutes(t.start)} to ${minutes(t.end)}.${heard}
      ${mic?.mic ? chip(mic.mic) : ''}
      <button class="quiet" id="inraw">Show in the recording</button>
    </div>`;
  $('#note').onchange = e => save({ takes: { [t.id]: takeEntry(t.id, { note: e.target.value.trim() }) } });
  $('#inraw').onclick = () => {
    show('raw');
    $(`.rec[data-r="${t.source}"]`)?.scrollIntoView({ block: 'center' });
  };
}

/* ---------- right: takes ---------- */

const unfolded = { trash: false, falseStarts: false, older: false };  // which groups are open
let olderFor = null;     // the older take for which the group was opened, see drawList()
let lastInView = '';

function card(t, s, place) {
  const draggable = t.status === 'open' && t.kind !== 'falsestart';
  const number = t.status === 'trash' ? '×' : t.rank ? place + 1 : '–';
  const chips = chipsOf(t);
  const speaker = otherSpeaker(t);
  return `
    <div class="take ${t.id === currentTake ? 'on' : ''} ${t.status === 'trash' ? 'trash' : ''}" data-t="${esc(t.id)}"
      role="button" tabindex="-1" ${draggable ? 'draggable="true"' : ''}>
      <div class="rk ${t.rank ? (place === 0 ? 'r1' : '') : 'no'}">${number}</div>
      <div>
        <div class="top">
          <b>${esc(t.id)}</b>
          <span>${(t.end - t.start).toFixed(1)} s</span>
          <span>${kindOf(t)}</span>
          ${speaker ? chip(speaker) : ''}
          ${t.shot ? `<span>${esc(t.shot)}</span>` : ''}
        </div>
        <div class="say">${t.title ? esc(t.title) + ' ' : ''}${textOf(t, s) || (t.title ? '' : '<span class="low">no speech</span>')}</div>
        ${chips ? `<div class="fl">${chips}</div>` : ''}
        ${t.remark ? `<div class="nt">${esc(t.remark)}</div>` : ''}
        ${t.note ? `<div class="nt">“${esc(t.note)}”</div>` : ''}
      </div>
    </div>`;
}

// this section was said in one go with another one
function elsewhereText(s, hasNew) {
  const others = takesElsewhere(s);
  if (!others.length) return '';
  const best = coveredBy(s);
  const where = (best || others[0]).section;
  const text = best
    ? `${best.id}, your best take of ${best.section}, already has this line.${hasNew ? '' : ' Nothing to pick here.'}`
    : `${others.length} ${others.length > 1 ? 'takes' : 'take'} in ${where} ${others.length > 1 ? 'have' : 'has'} this line too.`;
  return `<div class="empty">${esc(text)} <button class="quiet" data-go="${esc(where)}">Open ${esc(where)}</button></div>`;
}

function drawList() {
  const s = section(currentSection);
  const g = groups(currentSection);
  const box = $('#list');
  const scroll = box.scrollTop;
  const cards = list => list.map(t => card(t, s)).join('');
  const foldButton = (name, text) => `<button class="quiet" data-fold="${name}">${unfolded[name] ? 'Hide' : 'Show'}${text}</button>`;
  const folded = (name, title) => (g[name].length
    ? `<h3>${title} ${foldButton(name, ` ${g[name].length}`)}</h3>${unfolded[name] ? cards(g[name]) : ''}` : '');

  // the current take is never hidden
  const isOlder = g.older.some(t => t.id === currentTake);
  if (isOlder && olderFor !== currentTake) unfolded.older = true;
  olderFor = isOlder ? currentTake : null;

  let html = elsewhereText(s, g.fresh.length);
  if (g.fresh.length) html += `<h3 class="new">New, batch ${newestBatch}</h3>${cards(g.fresh)}`;
  if (g.ranked.length) html += `<h3>Ranked, best first</h3>${g.ranked.map((t, i) => card(t, s, i)).join('')}`;
  if (g.rest.length) html += `<h3>${s.free ? 'Takes' : 'Not ranked yet'}</h3>${cards(g.rest)}`;

  if (g.older.length) html += `<h3>Older camera takes (${g.older.length}) ${foldButton('older', '')}</h3>`;
  if (g.replaced.length) {
    const count = g.replaced.length;
    const ranked = count - g.older.length;
    const text = count === 1 ? 'Trash the older camera take' : `Trash the ${count} older camera takes`;
    html += `<button class="old" data-old="1">${text}${ranked ? ` (${ranked} ranked)` : ''}</button>`;
    if (unfolded.older) html += cards(g.older);
  }

  if (!g.ranked.length && !g.open.length) {
    const why = s.free ? 'Nothing here.' : g.trash.length ? 'Everything here is in the trash.' : 'Nothing recorded for this section.';
    html += `<div class="empty">${why}</div>`;
  }
  html += folded('falseStarts', 'False starts') + folded('trash', 'Trash');
  box.innerHTML = html;
  box.scrollTop = scroll;

  const inView = [currentSection, currentTake, listOrder().indexOf(currentTake)].join();
  if (inView !== lastInView) {
    lastInView = inView;
    $('.take.on', box)?.scrollIntoView({ block: 'nearest' });
  }
}
