'use strict';
/* Recordings: everything that was recorded, second by second. Click to listen, drag to make a take. */

const FULL_WIDTH = 150;  // seconds that fill the width of the window

const recordings = {
  marked: null,   // the stretch that was dragged: {source, start, end}
  hit: null,      // id of the take that was clicked
  noPeaks: false, // some waveforms were not there yet, so draw all of it again next time
  frame: 0,
};

const recordingList = () => Object.values(sources).sort((a, b) => a.order - b.order);
const stripOf = id => $(`.rec[data-r="${id}"] .strip`);

// what is known about a recording: [{start, end, look, id, title}]. The looks are explained in the legend
function stretchesOf(id) {
  const look = t => {
    if (t.status === 'trash') return 't';
    if (t.kind === 'falsestart') return 'f';
    return t.kind === 'broll' || t.section === 'broll' ? 'v' : 'k';
  };
  const takes = allTakes().filter(t => t.source === id && t.status !== 'joined')
    .map(t => ({ start: t.start, end: t.end, look: look(t), id: t.id, title: t.id }));
  const ignored = (data.ignored || []).filter(x => x.source === id)
    .map(x => ({ start: x.in, end: x.out, look: 'i', id: '', title: x.reason }));
  return [...takes, ...ignored];
}

function whatItIs(src) {
  if (src.silent) return 'silent';
  if (src.kind === 'sound') return src.clips?.length ? 'sound for ' + src.clips.join(', ') : 'sound only';
  return src.sync?.length ? 'picture, sound from ' + src.sync.map(y => y.mic).join(', ') : 'picture with camera sound';
}

function drawRecordings() {
  const box = $('#raw');
  if (!box.dataset.ready) {
    const scroll = box.scrollTop;
    const row = src => `
      <div class="rec" data-r="${esc(src.id)}">
        <div class="top">
          <b>${esc(src.id)}</b>
          ${batchChip(src)}
          <span>${esc(fileName(src.file))}</span>
          <span>${minutes(src.dur)}</span>
          <span>${esc(src.clock)}</span>
          ${src.mic ? chip(src.mic) : ''}
          <span>${esc(whatItIs(src))}</span>
        </div>
        <div class="strip" style="width:${Math.max(src.dur / FULL_WIDTH * 100, 9)}%"><canvas></canvas><div class="ov"></div></div>
      </div>`;
    box.innerHTML = `
      <h2>All recordings</h2>
      <p class="lead">Everything that was recorded, second by second. Click to listen.
        Drag over a stretch to make a take out of it, in case one was missed.</p>
      <div class="legend">
        <span><i class="seg k"></i>take</span>
        <span><i class="seg f"></i>false start</span>
        <span><i class="seg v"></i>b-roll</span>
        <span><i class="seg t"></i>trash</span>
        <span><i class="seg i"></i>left out, point at it for the reason</span>
      </div>
      <div id="rawbar"></div>
      ${recordingList().map(row).join('') || '<p class="lead">There are no recordings yet.</p>'}`;
    box.dataset.ready = 1;
    box.scrollTop = scroll;
    paintWhenSeen(box);
  }
  for (const src of recordingList()) {
    const part = x => {
      const left = x.start / src.dur * 100;
      const width = (x.end - x.start) / src.dur * 100;
      return `<div class="seg ${x.look}" style="left:${left}%;width:${width}%" title="${esc(x.title)}">${esc(x.id)}</div>`;
    };
    const overlay = $(`.rec[data-r="${src.id}"] .ov`, box);
    if (overlay) overlay.innerHTML = stretchesOf(src.id).map(part).join('');
  }
  drawMarked();
}

// the waveforms are only loaded for recordings that are on the screen
function paintWhenSeen(box) {
  const observer = new IntersectionObserver(entries => entries.forEach(async entry => {
    if (!entry.isIntersecting) return;
    const id = entry.target.dataset.r;
    observer.unobserve(entry.target);
    const peaks = await loadPeaks(id);
    if (!peaks.length) recordings.noPeaks = true;
    if (sources[id]) paintPeaks($('canvas', entry.target), peaks, 0, sources[id].dur, () => '#7d848d');
  }), { root: box, rootMargin: '300px' });
  for (const row of $$('.rec', box)) observer.observe(row);
}

function drawMarked() {
  for (const el of $$('.strip .sel')) el.remove();
  const m = recordings.marked;
  if (m) {
    const dur = sources[m.source].dur;
    const place = `left:${m.start / dur * 100}%;width:${(m.end - m.start) / dur * 100}%`;
    stripOf(m.source).insertAdjacentHTML('beforeend', `<div class="sel" style="${place}"></div>`);
  }
  drawRecordingsBar();
}

function drawRecordingsBar() {
  const bar = $('#rawbar');
  if (!bar) return;
  const m = recordings.marked;
  let html = '';
  if (player.take && view === 'raw') html += '<button id="rawplay">Play or pause<kbd>Space</kbd></button>';
  if (m) html += `<button id="rawtake" class="act">Make this a take (${(m.end - m.start).toFixed(1)} s)</button>`;
  else if (recordings.hit) html += `<button id="rawopen">Open ${esc(recordings.hit)}</button>`;
  bar.innerHTML = html + '<span class="say"></span>';

  if ($('#rawplay')) $('#rawplay').onclick = () => player.toggle();
  if ($('#rawtake')) $('#rawtake').onclick = () => askSection('Which section?', to => makeTake(m, to));
  if ($('#rawopen')) {
    $('#rawopen').onclick = () => {
      const t = take(recordings.hit);
      show('judge');
      currentSection = t.section;
      pickTake(t.id, false);
    };
  }
}

function makeTake({ source, start, end }, to) {
  const id = newTakeId(to);
  save({
    made: {
      [id]: {
        id,
        section: to,
        kind: 'take',
        source,
        in: round3(start),
        out: round3(end),
        lines: [],
        flags: [],
        gain_db: gainOf(source),
        remark: 'made by hand from the recording',
      },
    },
  }, { label: `New take ${id}` });
  recordings.marked = null;
  show('judge');
  openSection(to);
  pickTake(id, false);
}

// play a stretch of a recording, with a white line in its strip and the words around it at the top
function playStretch(id, start, end) {
  const src = sources[id];
  player.set({ id, src, source: id, start, end, raw: true, gain_db: gainOf(id) }, true);
  tryAgain();
  drawMarked();
  for (const el of $$('.strip .ph')) el.remove();
  cancelAnimationFrame(recordings.frame);
  const step = () => {
    if (view !== 'raw' || player.take?.id !== id) return;
    let line = $('.strip .ph');
    if (!line) {
      line = document.createElement('div');
      line.className = 'ph';
      stripOf(id).append(line);
    }
    const now = player.time;
    line.style.left = now / src.dur * 100 + '%';
    const text = $('#rawbar .say');
    if (text) {
      text.textContent = player.el.error ? $('#soundface').textContent
        : (src.words || []).filter(w => w[1] > now - 4 && w[1] < now + 5).map(w => w[0]).join(' ');
    }
    recordings.frame = requestAnimationFrame(step);
  };
  step();
}

/* ---------- mouse ---------- */

{
  const box = $('#raw');
  let drag = null;  // {id, x, second, secondAt}
  const isClick = e => Math.abs(e.clientX - drag.x) < 5;

  box.addEventListener('pointerdown', e => {
    const strip = e.target.closest('.strip');
    if (!strip) return;
    const id = strip.parentNode.dataset.r;
    const area = strip.getBoundingClientRect();
    const secondAt = x => sources[id].dur * clamp((x - area.left) / area.width, 0, 1);
    drag = { id, x: e.clientX, second: secondAt(e.clientX), secondAt };
    strip.setPointerCapture(e.pointerId);
  });

  box.addEventListener('pointermove', e => {
    if (!drag || isClick(e)) return;
    const other = drag.secondAt(e.clientX);
    recordings.marked = { source: drag.id, start: Math.min(drag.second, other), end: Math.max(drag.second, other) };
    drawMarked();
  });

  box.addEventListener('pointerup', e => {
    if (!drag) return;
    if (isClick(e)) {
      const { id, second } = drag;
      recordings.marked = null;
      recordings.hit = stretchesOf(id).find(x => x.id && x.start <= second && x.end >= second)?.id || null;
      playStretch(id, second, sources[id].dur);
    } else {
      playStretch(drag.id, recordings.marked.start, recordings.marked.end);
    }
    drag = null;
  });
  box.addEventListener('pointercancel', () => { drag = null; });
}
