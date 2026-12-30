'use strict';
/* Words: compares what was said with the script, and the small labels (chips) of a take. */

// spellings that count as the same word
const SAME = [
  [/^centimet(er|re)s?$/, 'centimetres'],
  [/^met(er|re)s?$/, 'metres'],
  [/^percent$/, '%'],
];

// a word without capitals, commas and so on, only for comparing
function plain(word) {
  const bare = word.toLowerCase().replace(/’/g, "'").replace(/[^\p{L}\p{M}\p{N}'.%]/gu, '').replace(/^[.']+|[.']+$/g, '');
  const same = SAME.find(([pattern]) => pattern.test(bare));
  return same ? same[1] : bare;
}

const splitWords = text => text.replace(/[–—-]/g, ' ').split(/\s+/).filter(plain);

// the words of a recording that lie in this take: [word, from, to, probability]
function wordsOf(t) {
  return (t.src.words || []).filter(w => {
    const middle = (w[1] + w[2]) / 2;
    return middle >= t.start - .05 && middle <= t.end + .05;
  });
}

// longest common subsequence: pairs of places at which both lists have the same word, in order
function commonWords(a, b) {
  const best = Array.from({ length: a.length + 1 }, () => new Uint16Array(b.length + 1));
  for (let i = a.length - 1; i >= 0; i--) {
    for (let j = b.length - 1; j >= 0; j--) {
      best[i][j] = a[i] === b[j] ? best[i + 1][j + 1] + 1 : Math.max(best[i + 1][j], best[i][j + 1]);
    }
  }
  const pairs = [];
  let i = 0;
  let j = 0;
  while (i < a.length && j < b.length) {
    if (a[i] === b[j]) pairs.push([i++, j++]);
    else if (best[i + 1][j] >= best[i][j + 1]) i++;
    else j++;
  }
  return pairs;
}

/* What was said, compared with the script: [{word, start, end, mark}]
   mark: 'add' = not in the script, 'mis' = in the script but not said (has no time), 'low' = the transcript is not sure.
   There may be an older wording of the script. The one that is closer to what was said counts. */
function compareWithScript(t, s) {
  const said = wordsOf(t).flatMap(([word, from, to, sure]) => {
    const parts = splitWords(word);  // "take-off" counts as two words
    if (parts.length < 2) return [{ word, start: from, end: to, sure }];
    const step = (to - from) / parts.length;
    return parts.map((part, i) => ({ word: part, start: from + step * i, end: from + step * (i + 1), sure }));
  });
  const unsure = w => w.sure < .35;
  if (!s || s.free || !s.lines.length) return said.map(w => ({ ...w, mark: unsure(w) ? 'low' : '' }));

  // the lines that this take covers, they may belong to several sections
  let lines = s.lines;
  if (lines.some(l => t.lines.includes(l.id))) {
    const allLines = data.sections.flatMap(x => x.lines);
    lines = t.lines.map(id => allLines.find(l => l.id === id)).filter(Boolean);
  }
  const saidPlain = said.map(w => plain(w.word));
  let best = null;
  for (const version of ['t', 'old']) {
    if (version === 'old' && !lines.some(l => l.old)) continue;
    const script = splitWords(lines.map(l => l[version] || l.t).join(' '));
    const pairs = commonWords(saidPlain, script.map(plain));
    const share = pairs.length / script.length;
    if (!best || share > best.share + .04) best = { script, pairs, share };
  }

  const out = [];
  let nextSaid = 0;
  let nextScript = 0;
  for (const [i, j] of [...best.pairs, [said.length, best.script.length]]) {
    if (j > nextScript) out.push({ word: best.script.slice(nextScript, j).join(' '), mark: 'mis' });
    for (; nextSaid < i; nextSaid++) {
      const w = said[nextSaid];
      out.push({ ...w, mark: unsure(w) ? 'add low' : 'add' });
    }
    if (i < said.length) out.push({ ...said[i], mark: '' });
    nextSaid = i + 1;
    nextScript = j + 1;
  }
  return out;
}

// the text of a take with these marks, for the lists
function textOf(t, s) {
  const key = [t.id, t.start, t.end, s.id].join();
  if (!textCache.has(key)) {
    textCache.set(key, compareWithScript(t, s).map(w => `<span class="${w.mark}">${esc(w.word)}</span>`).join(' '));
  }
  return textCache.get(key);
}

/* ---------- labels ---------- */

// flag: [text, colour]. Colours: w = yellow, b = red, g = green. A flag that is not in here is shown as it is
const FLAGS = {
  'other-mic': ['not the usual mic', 'w'],
  'both-lines': ['both lines in one go', 'g'],
  'maybe-incomplete': ['maybe incomplete', 'w'],
  'tight-in': ['starts close to other sound', ''],
  'tight-out': ['ends close to other sound', ''],
  'cut-off': ['cut off', 'w'],
  'camera-sound': ['camera sound', 'w'],
  'clipping': ['distorted', 'b'],
  'noise': ['noise', 'w'],
  'other-voice': ['someone else talks', 'w'],
  'focus': ['out of focus', 'b'],
  'soft': ['slightly out of focus', 'w'],
  'stumble': ['stumble', 'w'],
  'quiet': ['quiet', 'w'],
  'echo': ['echo', 'w'],
  'dark': ['dark', ''],
  'wording': ['other wording', ''],
};

const chip = (text, colour = '') => `<span class="chip ${colour}">${esc(text)}</span>`;
const batchChip = x => (x.batch > 1 ? chip(`batch ${x.batch}`, x.batch === newestBatch ? 'nw' : '') : '');

function chipsOf(t) {
  return [
    batchChip(t),
    t.adjusted && chip('cut adjusted'),
    t.moved && chip('moved here'),
    ...t.flags.map(f => chip(...(FLAGS[f] || [f]))),
  ].filter(Boolean).join('');
}

// the first one in project.json is the main speaker, only the others are named
const otherSpeaker = t => (t.speaker && t.speaker !== project.speakers[0] ? t.speaker : '');

function kindOf(t) {
  if (t.src.kind === 'sound') return 'sound only';
  return (t.voiceOnly ? 'voice only · ' : '') + (micOf(t) ? 'camera + mic' : 'camera sound');
}
