'use strict';
/* Everything the person can do with takes and sections. The keys and buttons that call these are in main.js. */

/* ---------- going around ---------- */

function openSection(id, play = false) {
  if (id !== currentSection) unfolded.older = false;
  currentSection = id;
  currentTake = null;
  const g = groups(id);
  const first = g.fresh[0] || g.ranked[0] || g.open[0];
  if (first) pickTake(first.id, play);
  else showNoTake();
  store.set('section:' + project.id, id);
  $('.sec.on')?.scrollIntoView({ block: 'nearest' });
  $('#mid').scrollTop = 0;
}

function showNoTake() {
  player.pause();
  player.take = null;
  for (const slot of player.pool) slot.el.classList.remove('on');
  $('#stage').className = 'snd';
  $('#soundface').textContent = section(currentSection).free ? ''
    : groups(currentSection).trash.length ? 'Everything here is in the trash' : 'No take yet';
  $('#tag').textContent = '';
  clearWave();
  draw();
}

function pickTake(id, play = autoplay) {
  const t = take(id);
  if (!t) return;
  if (currentTake !== id) $('#mid').scrollTop = 0;
  currentTake = id;
  if (t.kind === 'falsestart') unfolded.falseStarts = true;
  if (t.status === 'trash') unfolded.trash = true;
  $('#wavebox').classList.remove('off');
  frameTake(t);
  player.set(t, play);
  loadWave();
  draw();
  tryAgain();
  const order = listOrder();
  const next = order[order.indexOf(id) + 1];
  if (next) player.prepare(take(next));
}

// the ids of all takes that can be seen in the list, from top to bottom
function listOrder() {
  const g = groups(currentSection);
  return [
    ...g.fresh,
    ...g.ranked,
    ...g.rest,
    ...(unfolded.older ? g.older : []),
    ...(unfolded.falseStarts ? g.falseStarts : []),
    ...(unfolded.trash ? g.trash : []),
  ].map(t => t.id);
}

// the take below this one, or the one above if it is the last
function neighbourOf(id) {
  const order = listOrder();
  const i = order.indexOf(id);
  return order[i + 1] || order[i - 1];
}

function stepTake(by) {
  const order = listOrder();
  if (order.length) pickTake(order[clamp(order.indexOf(currentTake) + by, 0, order.length - 1)]);
}

function stepSection(by) {
  const i = sections.findIndex(s => s.id === currentSection);
  openSection(sections[clamp(i + by, 0, sections.length - 1)].id, autoplay);
}

const sectionsWithNew = () => sections.filter(s => groups(s.id).fresh.length);

function nextNew() {
  if (film) toggleFilm();
  const list = sectionsWithNew();
  if (!list.length) return toast('No new takes left');
  const here = sections.findIndex(s => s.id === currentSection);
  const next = list.find(s => sections.indexOf(s) > here) || list[0];
  if (view !== 'judge') show('judge');
  openSection(next.id, autoplay);
}

/* ---------- ranking ---------- */

// ids: the new ranking of the current section, best first. extra: other changes of single takes
function setRanking(ids, extra = {}, label) {
  const patch = { takes: {} };
  for (const t of takesIn(currentSection)) {
    const i = ids.indexOf(t.id);
    const rank = i < 0 ? null : i + 1;
    if (t.rank !== rank || extra[t.id]) patch.takes[t.id] = takeEntry(t.id, { rank, ...extra[t.id] });
  }
  // the retake is there: a new take got the first place
  const best = take(ids[0]);
  if (sectionChoice(currentSection).retake && best && isNewest(best) && best.rank !== 1) {
    patch.sections = { [currentSection]: sectionEntry(currentSection, { retake: false }) };
    label = 'Retake mark removed, you picked a new take. Z undoes it';
  }
  save(patch, { label });
}

// put a take on a place of the ranking, 0 = best
function placeAt(id, place) {
  const ids = groups(currentSection).ranked.map(t => t.id).filter(x => x !== id);
  ids.splice(clamp(place, 0, ids.length), 0, id);
  const kind = take(id).kind === 'falsestart' ? 'take' : decisions.takes[id]?.kind;
  setRanking(ids, { [id]: { rank: ids.indexOf(id) + 1, status: null, kind } });
}

// the others move up when this take leaves the ranking
function closeGap(id) {
  const entries = {};
  const others = groups(take(id).section).ranked.filter(t => t.id !== id);
  others.forEach((t, i) => {
    if (t.rank !== i + 1) entries[t.id] = takeEntry(t.id, { rank: i + 1 });
  });
  return entries;
}

// by: -1 = higher, 1 = lower
function moveRank(by) {
  const t = take(currentTake);
  if (!t) return;
  if (section(currentSection).free) return toast('Move it to a section first (M)');
  const ids = groups(currentSection).ranked.map(x => x.id);
  const i = ids.indexOf(currentTake);
  if (i < 0) {
    if (by < 0) placeAt(currentTake, ids.length);
  } else if (by > 0 && i === ids.length - 1) {
    setRanking(ids.filter(x => x !== currentTake), {}, 'No longer ranked');
  } else {
    placeAt(currentTake, i + by);
  }
}

/* ---------- trash, marks, notes ---------- */

function toggleTrash() {
  const t = take(currentTake);
  if (!t) return;
  const id = currentTake;
  if (t.status === 'trash') {
    return save({ takes: { [id]: takeEntry(id, { status: null }) } }, { label: `${id} is back` });
  }
  const next = neighbourOf(id);
  save(
    { takes: { ...closeGap(id), [id]: takeEntry(id, { status: 'trash', rank: null }) } },
    { label: `${id} is in the trash. Z brings it back` },
  );
  if (film) playFilm();
  else if (next) pickTake(next);
}

// a section was filmed again: all camera takes from before go to the trash, also ranked ones
function trashOlder() {
  const g = groups(currentSection);
  const count = g.replaced.length;
  if (!count) return;
  if (film) toggleFilm();
  const entries = {};
  for (const t of g.replaced) entries[t.id] = takeEntry(t.id, { status: 'trash', rank: null });
  g.ranked.filter(t => !entries[t.id]).forEach((t, i) => {
    if (t.rank !== i + 1) entries[t.id] = takeEntry(t.id, { rank: i + 1 });
  });
  save({ takes: entries }, {
    label: count === 1
      ? '1 older camera take is in the trash. Z brings it back'
      : `${count} older camera takes are in the trash. Z brings them back`,
  });
  if (take(currentTake)?.status === 'trash') openSection(currentSection);
}

function toggleVoiceOnly() {
  const t = take(currentTake);
  if (!t || t.src.kind === 'sound') return;
  save({ takes: { [currentTake]: takeEntry(currentTake, { voiceOnly: !t.voiceOnly }) } });
  player.take.voiceOnly = !t.voiceOnly;
  drawStage(take(currentTake));
}

function falseStartIsTake() {
  if (take(currentTake)?.kind !== 'falsestart') return;
  save(
    { takes: { [currentTake]: takeEntry(currentTake, { kind: 'take' }) } },
    { label: `${currentTake} counts as a take now` },
  );
}

// the whole entry of a section in decisions.json with this change, null if nothing is left of it
function sectionEntry(id, change) {
  const entry = { ...sectionChoice(id), ...change };
  for (const key in entry) if (!entry[key]) delete entry[key];
  return Object.keys(entry).length ? entry : null;
}

const saveSectionChoice = (id, change) => save({ sections: { [id]: sectionEntry(id, change) } });

function toggleRetake() {
  if (section(currentSection).free) return;
  const retake = !sectionChoice(currentSection).retake;
  saveSectionChoice(currentSection, { retake });
  if (retake && !film) $('#snote')?.focus();
}

/* ---------- cutting ---------- */

function newTakeId(sectionId) {
  let n = 1;
  while (storedTake(`${sectionId}-m${n}`)) n++;
  return `${sectionId}-m${n}`;
}

// two takes out of one, cut at the white line
function splitTake() {
  const t = take(currentTake);
  if (!t) return;
  const at = player.time;
  if (at < t.start + .15 || at > t.end - .15) return toast('Move the white line to the place where the cut should be');

  // Between two words. In a long pause both parts get a bit of silence, else they meet in the middle
  const words = wordsOf(t);
  const middle = w => (w[1] + w[2]) / 2;
  const left = words.filter(w => middle(w) < at).pop();
  const right = words.find(w => middle(w) >= at);
  let firstEnd = at;
  let secondStart = at;
  if (left && right) {
    const pause = right[1] - left[2];
    firstEnd = pause > .5 ? left[2] + .25 : (left[2] + right[1]) / 2;
    secondStart = pause > .5 ? right[1] - .25 : firstEnd;
  }

  const id = newTakeId(t.section);
  const stored = storedTake(currentTake);
  save({
    made: {
      [id]: {
        id,
        section: t.section,
        kind: 'take',
        source: t.source,
        in: round3(secondStart),
        out: round3(t.end),
        lines: [],
        speaker: t.speaker,
        flags: [],
        gain_db: t.gain_db || 0,
        remark: `split off from ${currentTake}`,
      },
    },
    takes: {
      [currentTake]: takeEntry(currentTake, { in: t.start === stored.in ? null : t.start, out: round3(firstEnd) }),
    },
  }, { label: `Second part is now ${id}` });
  pickTake(currentTake, false);
}

// the take that follows soon after this one in the same recording
function followingTake(t) {
  return allTakes()
    .filter(x => x.id !== t.id && x.source === t.source && x.status === 'open' && x.start > t.start + .1 && x.start - t.end < 20)
    .sort((a, b) => a.start - b.start)[0];
}

// one take out of two that follow each other
function joinNext() {
  const t = take(currentTake);
  const next = t && followingTake(t);
  if (!next) return;
  const stored = storedTake(currentTake);
  const end = Math.max(t.end, next.end);
  const others = closeGap(next.id);
  save({
    takes: {
      ...others,
      [currentTake]: takeEntry(currentTake, {
        in: t.start === stored.in ? null : t.start,
        out: end === stored.out ? null : end,
        rank: others[currentTake]?.rank || t.rank,
      }),
      [next.id]: takeEntry(next.id, { status: 'joined', rank: null }),
    },
  }, { label: `${next.id} is now part of ${currentTake}` });
  pickTake(currentTake, false);
}

function originalCut() {
  save({ takes: { [currentTake]: takeEntry(currentTake, { in: null, out: null }) } });
  pickTake(currentTake, false);
}

/* ---------- dialog, and moving to another section ---------- */

const dialog = $('#dlg');

function openDialog(html) {
  player.pause();
  emptyDialog();
  dialog.innerHTML = html;
  dialog.showModal();
}

function emptyDialog() {
  duel = null;
  for (const el of $$('video,audio', dialog)) {
    el.pause();
    el.removeAttribute('src');
    el.load();
  }
  dialog.innerHTML = '';
}

dialog.addEventListener('close', () => {
  if (!dialog.open) emptyDialog();  // the event can come late, when the next one is already open
});
dialog.addEventListener('click', e => {
  if (e.target.closest('[data-close]')) dialog.close();
});

// a search over all sections. done(sectionId) is called with the one that was picked
function askSection(title, done) {
  openDialog(`<h2>${esc(title)}</h2>
    <input type="search" placeholder="Type a few words of the line" autofocus>
    <div class="pick"></div>`);
  const input = $('input', dialog);
  const box = $('.pick', dialog);
  let found = [];
  let marked = 0;

  const search = () => {
    const words = input.value.toLowerCase().split(/\s+/);
    const textFor = s => [s.id, s.scene, planOf(s), ...s.lines.map(l => l.id)].join(' ').toLowerCase();
    found = sections.filter(s => words.every(w => textFor(s).includes(w)));
    marked = clamp(marked, 0, Math.max(0, found.length - 1));
    box.innerHTML = found.map((s, i) =>
      `<button data-s="${esc(s.id)}" class="${i === marked ? 'on' : ''}"><b>${esc(s.id)}</b> ${esc(planOf(s))}</button>`).join('')
      || '<span class="low">Nothing found</span>';
    $('.on', box)?.scrollIntoView({ block: 'nearest' });
  };
  const finish = id => {
    dialog.close();
    done(id);
  };

  input.oninput = () => {
    marked = 0;
    search();
  };
  input.onkeydown = e => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      marked += e.key === 'ArrowDown' ? 1 : -1;
      search();
    } else if (e.key === 'Enter' && found[marked]) {
      e.preventDefault();
      finish(found[marked].id);
    }
  };
  box.onclick = e => {
    const button = e.target.closest('button');
    if (button) finish(button.dataset.s);
  };
  search();
}

function moveTake() {
  const id = currentTake;
  if (id) askSection(`Move ${id} to which section?`, to => sendTo(id, to));
}

function sendTo(id, to) {
  if (to === take(id).section) return;
  const stored = storedTake(id);
  const next = neighbourOf(id);
  // in a section of the script it counts as a take, whatever it was before
  const kind = section(to).free ? decisions.takes[id]?.kind : (stored.kind || 'take') === 'take' ? null : 'take';
  save({
    takes: {
      ...closeGap(id),
      [id]: takeEntry(id, { section: to === stored.section ? null : to, rank: null, kind }),
    },
  }, { label: `${id} is now in ${to}` });
  if (currentTake !== id) return;
  if (next) pickTake(next, false);
  else openSection(currentSection);
}
