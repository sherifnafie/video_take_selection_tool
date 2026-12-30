'use strict';
/* Player: plays the preview of a recording from the start to the end of a take.
   A few recordings stay loaded, so that the next take starts without a pause. */

const KEEP_LOADED = 5;
const missing = new Set();  // recordings that could not be loaded, mostly clips whose preview is still being made
let serverDown = false;

// the project is part of the address, so that the browser never shows a file of another project that ran on this port
const previewOf = src => `/${src.preview}?p=${project.id}`;
const isThere = async id => (await fetch(previewOf(sources[id]), { method: 'HEAD' }).catch(() => null))?.ok === true;

// as loud as the other takes of this recording
function gainOf(id) {
  const gains = data.takes.filter(t => t.source === id).map(t => t.gain_db || 0).sort((a, b) => a - b);
  if (gains.length) return gains[gains.length >> 1];
  return sources[id].kind === 'sound' ? 0 : 6;
}

const player = {
  pool: [],      // loaded recordings: {id, el, gain}
  slot: null,    // the one in use
  take: null,    // what is played: a take, or a stretch of a recording ({raw: true})
  el: null,      // its video element (sound recordings use one too)
  offset: 0,     // time in the file = time in the recording + offset, see fileFor()
  wanted: false, // it should be playing, even if the file is still loading
  stopAt: null,
  next: null,    // what to do at the end of the take
  audio: null,

  get time() { return this.el.currentTime - this.offset; },
  set time(x) { this.el.currentTime = Math.max(0, x + this.offset); },
  get on() { return !!this.el && !this.el.paused && !this.el.error; },

  // the clip itself, or the mic recording as long as the clip has no preview
  fileFor(t) {
    if (t.src.kind !== 'sound' && missing.has(t.source)) {
      const sync = t.raw ? (t.src.sync || []).find(y => y.from - .05 <= t.start && t.start < y.to) : syncOf(t);
      if (sync && !missing.has(sync.mic)) return { src: sources[sync.mic], offset: sync.offset };
    }
    return { src: t.src, offset: 0 };
  },

  // gain per take and a limiter behind it. The browser allows this only after the first click or key
  startAudio() {
    if (this.audio) return this.audio.resume();
    try {
      this.audio = new AudioContext();
      const limiter = this.audio.createDynamicsCompressor();
      limiter.threshold.value = -3;
      limiter.knee.value = 0;
      limiter.ratio.value = 20;
      limiter.attack.value = .002;
      limiter.release.value = .08;
      limiter.connect(this.audio.destination);
      this.output = limiter;
      for (const slot of this.pool) this.connect(slot);
    } catch (e) {
      console.warn(e);
    }
  },

  connect(slot) {
    if (!this.audio || slot.gain) return;
    slot.gain = this.audio.createGain();
    this.audio.createMediaElementSource(slot.el).connect(slot.gain).connect(this.output);
  },

  // A loaded recording, at this time if possible. ahead: for later, so never the one that is in use
  get(src, time = 0, ahead = false) {
    const free = slot => !ahead || slot !== this.slot;
    for (const slot of this.pool.filter(s => s.el.error && free(s))) this.drop(slot);  // failed before: try again
    const distance = slot => Math.abs(slot.el.currentTime - time);
    let slot = this.pool.filter(s => s.id === src.id && free(s)).sort((a, b) => distance(a) - distance(b))[0];
    if (!slot) {
      if (this.pool.length >= KEEP_LOADED) this.drop(this.pool.find(s => s !== this.slot));
      slot = this.open(src, time);
    }
    this.pool.splice(this.pool.indexOf(slot), 1);  // the last one in the list was used last
    this.pool.push(slot);
    return slot;
  },

  open(src, time) {
    const el = document.createElement('video');
    const slot = { id: src.id, el };
    el.playsInline = true;
    el.preload = 'auto';
    el.src = previewOf(src);
    el.currentTime = time;
    $('#vids').append(el);
    el.addEventListener('timeupdate', () => this.tick());
    el.addEventListener('error', () => this.lost(slot));
    el.addEventListener('ended', () => {
      if (slot === this.slot && this.take && el.ended) this.finished();
    });
    el.addEventListener('loadedmetadata', () => {
      if (missing.delete(slot.id) && slot === this.slot && this.take) drawStage(this.take);
    });
    this.connect(slot);
    this.pool.push(slot);
    return slot;
  },

  drop(slot) {
    this.pool.splice(this.pool.indexOf(slot), 1);
    if (slot === this.slot) this.slot = null;
    slot.el.pause();
    slot.el.removeAttribute('src');
    slot.el.load();
    slot.el.remove();
  },

  // load the take that probably comes next
  prepare(t) {
    if (!t) return;
    const { src, offset } = this.fileFor(t);
    if (missing.has(src.id)) return;
    const slot = this.get(src, t.start + offset, true);
    if (slot !== this.slot && Math.abs(slot.el.currentTime - t.start - offset) > .02) slot.el.currentTime = t.start + offset;
  },

  // a file could not be loaded: take the mic recording instead if there is one
  lost(slot) {
    const t = this.take;
    const known = missing.has(slot.id);
    missing.add(slot.id);
    if (slot !== this.slot || !t) return;
    if ((!known || slot.id !== t.source) && this.fileFor(t).src.id !== slot.id) {
      this.swap();
      loadWave();
      return;
    }
    this.wanted = false;
    drawStage(t);
    drawPlayButton();
    const next = this.next;
    if (!next) return;
    setTimeout(async () => {  // the film goes on after a moment
      const up = await fetch('/api/stamp').then(r => r.ok, () => false);
      if (this.next !== next) return;
      if (up) next();
      else toggleFilm();
    }, 2000);
  },

  // the same take from another file, going on at the same place
  swap() {
    const { take: t, next, stopAt, wanted } = this;
    const at = this.el.readyState ? this.time : t.start;
    this.set(t);
    this.next = next;
    this.stopAt = stopAt;
    if (at !== t.start) this.time = at;
    if (wanted) this.play(at);
  },

  set(t, play) {
    this.pause();
    this.take = t;
    this.next = null;
    const { src, offset } = this.fileFor(t);
    this.slot = this.get(src, t.start + offset);
    this.el = this.slot.el;
    this.offset = offset;
    for (const slot of this.pool) slot.el.classList.toggle('on', slot === this.slot && src.kind !== 'sound');
    if (Math.abs(this.time - t.start) > .001) this.time = t.start;
    this.stopAt = t.end;
    drawStage(t);
    if (play) this.play();
  },

  async play(from) {
    const t = this.take;
    if (!t) return;
    this.startAudio();
    this.wanted = true;
    if (from != null) this.time = from;
    else if (this.time >= this.stopAt - .04 || this.time < t.start - .05) this.time = t.start;
    if (this.stopAt !== t.end && from == null) this.stopAt = t.end;
    if (this.slot.gain) {
      const db = this.slot.id === t.source ? t.gain_db || 0 : gainOf(this.slot.id);
      this.slot.gain.gain.setValueAtTime(10 ** (db / 20), this.audio.currentTime);
    }
    try {
      await this.el.play();
    } catch (e) {
      if (e.name === 'NotAllowedError') toast('Press Space to play');
    }
    drawPlayButton();
    followPlayer();
  },

  pause() {
    this.wanted = false;
    this.el?.pause();
    drawPlayButton();
  },

  toggle() {
    if (!this.take) return;
    if (this.el.error) {
      this.wanted = true;
      tryAgain();
    } else if (this.el.paused) {
      this.stopAt = this.take.end;
      this.play();
    } else {
      this.pause();
    }
  },

  // after a cut was changed: play the first or the last second, that is what counts now
  playEdge(side) {
    const t = this.take;
    if (side === 'in') {
      this.stopAt = Math.min(t.end, t.start + 1.2);
      this.play(t.start);
    } else {
      this.stopAt = t.end;
      this.play(Math.max(t.start, t.end - 1.4));
    }
  },

  // the timer stops it at the right moment even if the screen is drawn slowly
  tick() {
    clearTimeout(this.timer);
    if (!this.take || !this.el || this.el.paused) return;
    const left = this.stopAt - this.time;
    if (left <= 0) return this.finished();
    this.timer = setTimeout(() => this.tick(), Math.max(2, left * 1000));
  },

  finished() {
    this.wanted = false;
    this.el.pause();
    drawPlayButton();
    if (this.next && this.stopAt >= this.take.end - .01) this.next();
  },
};

let playerFrame = 0;

// moves the white line and marks the word that is spoken, as long as it plays
function followPlayer() {
  cancelAnimationFrame(playerFrame);
  const step = () => {
    player.tick();
    drawPlayhead();
    if (player.on) playerFrame = requestAnimationFrame(step);
  };
  step();
}

// is the preview there by now?
async function tryAgain() {
  const t = player.take;
  if (!t || !(missing.has(t.source) || player.el.error)) return;
  if (!await isThere(t.source)) {
    if (player.el?.error) player.wanted = false;
    return;
  }
  missing.delete(t.source);
  if (player.take?.source !== t.source) return;
  if (player.slot?.id === t.source && !player.el.error) drawStage(player.take);
  else player.swap();
  loadWave();
}

const NO_VIDEO = 'The video of this clip is still being made';
const MIC_INSTEAD = NO_VIDEO + '. You hear the sound from the mic.';

// the box with the picture, or what it says when there is none
function drawStage(t) {
  const isSound = t.src.kind === 'sound';
  const failed = !!player.el?.error;
  const micInstead = !!player.slot && player.slot.id !== t.source;
  let text = '';
  if (failed) text = serverDown ? 'The server does not answer' : isSound ? 'This recording cannot be played' : NO_VIDEO;
  else if (micInstead && !t.voiceOnly) text = MIC_INSTEAD;
  else if (isSound) text = `Sound only, no picture. ${t.id}`;
  else if (t.voiceOnly) text = 'Voice only: the picture is not used';

  $('#stage').classList.toggle('snd', isSound);
  $('#stage').classList.toggle('vo', !isSound && (!!t.voiceOnly || failed || micInstead));
  $('#soundface').textContent = text;
  $('#tag').textContent = isSound ? '' : t.id + (t.speaker ? ' · ' + t.speaker : '');
}
