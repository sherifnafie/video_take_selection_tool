'use strict';
/* Compare: two takes side by side, one after the other, and the better one goes ahead of the other. */

let duel = null;  // {again, one, win, refresh} as long as the dialog is open

// the current take against the one it competes with
function compareTakes() {
  const t = take(currentTake);
  if (!t) return;
  if (section(currentSection).free) return toast('Move it to a section first (M)');
  const g = groups(currentSection);
  if (g.ranked.length + g.open.length < 2) return toast('There is only one take here');
  const list = t.rank ? [...g.ranked, ...g.open] : g.open;
  const i = list.findIndex(x => x.id === currentTake);
  if (i < 0) return;

  let other;
  if (t.rank) other = i > 0 ? list[i - 1] : list[1];           // the one above it
  else if (isNew(t)) other = g.ranked[0];                      // a new take: against the best one
  else other = g.ranked.at(-1);                                // an old one: against the last one with a place
  openDuel((other || list[i > 0 ? i - 1 : 1]).id, t.id);
}

function openDuel(leftId, rightId) {
  const s = section(currentSection);
  const ids = [leftId, rightId];
  const takes = ids.map(take);
  const media = [];         // the two video or audio elements
  const offsets = [0, 0];   // see player.fileFor()
  const broken = [false, false];
  let run = 0;              // counts up with every start, so that an older one knows that it is over
  let turn = -1;            // which side plays

  const side = i => {
    const t = takes[i];
    const place = t.rank ? `, place ${t.rank}` : '';
    return `
      <div class="side" data-k="${i}">
        <div class="med"></div>
        <div class="say"><b>${esc(t.id)}</b>${place}, ${(t.end - t.start).toFixed(1)} s ${batchChip(t)}<br>${textOf(t, s)}</div>
        <button data-win="${i}">${esc(t.id)} is better<kbd>${i ? '→' : '←'}</kbd></button>
      </div>`;
  };
  openDialog(`<h2>Which one is better?</h2>
    <div class="cmp">${side(0)}${side(1)}</div>
    <div class="foot">
      <button data-x="again" autofocus>Play both again<kbd>Space</kbd></button>
      <button data-x="0">Only left<kbd>1</kbd></button>
      <button data-x="1">Only right<kbd>2</kbd></button>
      <button data-close>Close<kbd>Esc</kbd></button>
    </div>`);
  player.startAudio();
  const boxes = $$('.med', dialog);
  const sides = $$('.side', dialog);

  const start = i => {
    media[i].currentTime = takes[i].start + offsets[i];
    media[i].play().catch(() => {});
  };

  // put the video or the sound of one side into the dialog
  const mount = i => {
    const t = takes[i];
    const { src, offset } = player.fileFor(t);
    const isMicInstead = src.id !== t.source;
    const hasPicture = src.kind !== 'sound' && !t.voiceOnly;
    const say = text => { boxes[i].innerHTML = `<div class="nov">${text}</div>`; };
    const el = document.createElement(hasPicture ? 'video' : 'audio');
    media[i] = el;
    offsets[i] = offset;
    broken[i] = false;
    boxes[i].innerHTML = '';
    if (!hasPicture) say(t.voiceOnly ? 'Voice only' : isMicInstead ? MIC_INSTEAD : 'Sound only');

    el.preload = 'auto';
    el.playsInline = true;
    el.onerror = () => {
      if (!boxes[i].isConnected || media[i] !== el) return;
      missing.add(src.id);
      if (player.fileFor(t).src.id !== src.id) {  // the mic recording is still there
        mount(i);
        if (turn === i) start(i);
      } else {
        say(t.src.kind === 'sound' ? 'This recording cannot be played' : NO_VIDEO);
        broken[i] = true;
      }
    };
    el.src = previewOf(src);
    el.currentTime = t.start + offset;
    boxes[i].append(el);
    if (player.audio) {
      const gain = player.audio.createGain();
      gain.gain.value = 10 ** ((isMicInstead ? gainOf(src.id) : t.gain_db || 0) / 20);
      player.audio.createMediaElementSource(el).connect(gain).connect(player.output);
    }
  };

  // a preview that was missing may be there now
  const refresh = () => takes.forEach(async (t, i) => {
    if (missing.has(t.source) && await isThere(t.source) && boxes[i].isConnected && turn !== i) {
      missing.delete(t.source);
      mount(i);
    }
  });

  // play one side, then do something else
  const one = (i, then) => {
    const me = ++run;
    turn = i;
    for (const el of media) el.pause();
    sides.forEach((el, k) => el.classList.toggle('play', i === k));
    start(i);
    const watch = () => {
      if (me !== run || !duel) return;
      const over = broken[i] || media[i].ended || media[i].currentTime - offsets[i] >= takes[i].end;
      if (!over) return setTimeout(watch, 15);
      media[i].pause();
      turn = -1;
      sides[i].classList.remove('play');
      if (then) setTimeout(() => me === run && duel && then(), 350);
    };
    watch();
  };

  const win = i => {
    dialog.close();
    const ranking = rankAhead(groups(currentSection).ranked.map(t => t.id), ids[i], ids[1 - i]);
    currentTake = rightId;
    setRanking(ranking, {}, `${ids[i]} is ahead of ${ids[1 - i]}`);
    draw();
  };

  mount(0);
  mount(1);
  refresh();
  duel = { again: () => one(0, () => one(1)), one: i => one(i), win, refresh };
  duel.again();
}

// the ranking after this result. Takes that had no place yet get one next to the other take
function rankAhead(ids, winner, loser) {
  const hasWinner = ids.includes(winner);
  const hasLoser = ids.includes(loser);
  if (!hasWinner && !hasLoser) return [...ids, winner, loser];
  if (!hasLoser) return ids.flatMap(x => (x === winner ? [winner, loser] : [x]));
  if (hasWinner && ids.indexOf(winner) < ids.indexOf(loser)) return ids;
  return ids.filter(x => x !== winner).flatMap(x => (x === loser ? [winner, loser] : [x]));
}

dialog.addEventListener('click', e => {
  if (!duel) return;
  const winner = e.target.closest('[data-win]');
  const button = e.target.closest('[data-x]')?.dataset.x;
  if (winner) duel.win(+winner.dataset.win);
  else if (button === 'again') duel.again();
  else if (button) duel.one(+button);
});
