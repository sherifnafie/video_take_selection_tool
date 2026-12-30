'use strict';
/* Waveform: shows the take with a bit of what is around it. The two blue handles set the cut. */

const PEAKS_PER_SECOND = 100;
const peaksCache = {};

// the loudness of a recording, one byte for every 1/100 s
function loadPeaks(id) {
  if (!peaksCache[id]) {
    peaksCache[id] = fetch(`/previews/${id}.peaks?p=${project.id}`)
      .then(reply => (reply.ok ? reply.arrayBuffer() : new ArrayBuffer(0)))
      .catch(() => new ArrayBuffer(0))
      .then(bytes => {
        if (!bytes.byteLength) delete peaksCache[id];  // not made yet: ask again next time
        return new Uint8Array(bytes);
      });
  }
  return peaksCache[id];
}

// draws the seconds from..to of a recording. colour(second) gives the colour
function paintPeaks(canvas, peaks, from, to, colour) {
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  if (!width) return false;
  const ratio = Math.min(devicePixelRatio || 1, 16000 / width);  // browsers can't draw much wider pictures than that
  if (canvas.width !== Math.round(width * ratio)) {
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
  }
  const g = canvas.getContext('2d');
  g.setTransform(ratio, 0, 0, ratio, 0, 0);
  g.clearRect(0, 0, width, height);
  const second = x => from + (to - from) * x / width;
  for (let x = 0; x < width; x++) {
    const first = Math.floor(second(x) * PEAKS_PER_SECOND);
    const last = Math.max(first + 1, Math.floor(second(x + 1) * PEAKS_PER_SECOND));
    let peak = 0;
    for (let i = first; i < last && i < peaks.length; i++) if (peaks[i] > peak) peak = peaks[i];
    const bar = Math.max(1, peak / 255 * (height - 8));
    g.fillStyle = colour(second(x));
    g.fillRect(x, (height - bar) / 2, 1, bar);
  }
  return true;
}

const waveView = { from: 0, to: 1, drag: null };  // the seconds that are shown, and the handle that is being dragged
let wavePeaks = null;
let waveOffset = 0;    // not 0 if these are the peaks of the mic recording, because the clip has none yet
let wavePainted = '';  // what is painted right now, so that it is only painted again after a change
let wordSpans = [];    // the words under the player, set in drawWords()

// show this take with some air around it
function frameTake(t) {
  const air = Math.max(1.5, (t.end - t.start) * .12);
  waveView.from = Math.max(0, t.start - air);
  waveView.to = Math.min(t.src.dur, t.end + air);
}

async function loadWave() {
  const t = player.take;
  if (!t) return;
  wavePeaks = null;
  let peaks = await loadPeaks(t.source);
  let offset = 0;
  const sync = !peaks.length && t.src.kind !== 'sound' && syncOf(t);
  if (sync) {
    peaks = await loadPeaks(sync.mic);
    offset = sync.offset;
  }
  if (player.take?.id !== t.id) return;
  wavePeaks = peaks;
  waveOffset = offset;
  wavePainted = '';
  drawPlayhead();
}

function clearWave() {
  wavePeaks = null;
  wavePainted = '';
  $('#wavebox').classList.add('off');
  $('#wave').getContext('2d').clearRect(0, 0, 9999, 99);
}

// waveform, handles, white line, time and the word that is spoken
function drawPlayhead() {
  const t = player.take;
  const canvas = $('#wave');
  if (!t || !wavePeaks || view !== 'judge') return;
  const width = canvas.clientWidth;
  const { from, to } = waveView;
  const place = second => (second - from) / (to - from) * width;
  const now = player.time;

  const wanted = [from, to, t.start, t.end, width, devicePixelRatio].join();
  if (wanted !== wavePainted) {
    const inTake = second => second - waveOffset >= t.start && second - waveOffset <= t.end;
    const done = paintPeaks(canvas, wavePeaks, from + waveOffset, to + waveOffset, s => (inTake(s) ? '#cfd6df' : '#555'));
    if (!done) return;
    wavePainted = wanted;
    $('#hin').style.left = place(t.start) + 'px';
    $('#hout').style.left = place(t.end) + 'px';
  }

  $('#now').style.transform = `translateX(${place(now)}px)`;
  const time = $('#bar .time');
  const text = `${minutes(clamp(now - t.start, 0, t.end - t.start))} / ${minutes(t.end - t.start)}`;
  if (time && time.textContent !== text) time.textContent = text;
  for (const span of wordSpans) {
    const spoken = now >= span.start && now < span.end;
    if (spoken !== span.spoken) {
      span.spoken = spoken;
      span.el.classList.toggle('now', spoken);
    }
  }
}

/* ---------- mouse ---------- */

function secondAt(event) {
  const box = $('#wave').getBoundingClientRect();
  return waveView.from + (waveView.to - waveView.from) * clamp((event.clientX - box.left) / box.width, 0, 1);
}

// a click moves the white line, dragging a handle changes the cut
$('#wavebox').addEventListener('pointerdown', e => {
  const t = player.take;
  if (!t) return;
  waveView.drag = { hin: 'in', hout: 'out' }[e.target.id] || null;
  if (waveView.drag) {
    $('#wavebox').setPointerCapture(e.pointerId);
    player.pause();
    return;
  }
  player.stopAt = t.end;
  player.time = player.on ? clamp(secondAt(e), waveView.from, t.end - .05) : Math.min(secondAt(e), t.src.dur - .02);
  drawPlayhead();
});

$('#wavebox').addEventListener('pointermove', e => {
  if (!waveView.drag) return;
  const t = player.take;
  if (waveView.drag === 'in') t.start = clamp(secondAt(e), 0, t.end - .2);
  else t.end = clamp(secondAt(e), t.start + .2, t.src.dur);
  player.time = waveView.drag === 'in' ? t.start : t.end;
  drawPlayhead();
});

$('#wavebox').addEventListener('pointerup', () => {
  if (!waveView.drag) return;
  const side = waveView.drag;
  waveView.drag = null;
  setCut(player.take.start, player.take.end, side);

  // a handle close to the edge: show more on that side
  const t = player.take;
  const edge = (waveView.to - waveView.from) * .04;
  const atStart = t.start - waveView.from < edge && waveView.from > 0;
  const atEnd = waveView.to - t.end < edge && waveView.to < t.src.dur;
  if (atStart || atEnd) {
    frameTake(t);
    drawPlayhead();
  }
});

// a new cut for the current take. side: which end was changed, a bit of it is played
function setCut(start, end, side) {
  const stored = storedTake(currentTake);
  start = round3(start);
  end = round3(end);
  save({
    takes: {
      [currentTake]: takeEntry(currentTake, {
        in: start === stored.in ? null : start,
        out: end === stored.out ? null : end,
      }),
    },
  });
  const t = take(currentTake);
  player.take = t;
  player.stopAt = t.end;
  if (side) player.playEdge(side);
}
