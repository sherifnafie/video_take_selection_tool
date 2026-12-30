'use strict';
/* State: what the server sent, what can be worked out from it, saving and undo.

   data       takes.json, made by the pipeline. The app never changes it.
   decisions  what the person did. Every change goes to the server at once, see save().

   take(id) joins both: a take with the person's choices applied. */

const $ = (selector, from = document) => from.querySelector(selector);
const $$ = (selector, from = document) => [...from.querySelectorAll(selector)];
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const clamp = (x, low, high) => Math.max(low, Math.min(high, x));
const sleep = ms => new Promise(done => setTimeout(done, ms));
const round3 = x => Math.round(x * 1000) / 1000;
const minutes = s => `${Math.floor(s / 60)}:${(s % 60).toFixed(1).padStart(4, '0')}`;
const fileName = path => path.split('/').pop();

// small settings of this browser, e.g. the section that was open last
const store = {
  get(key) {
    try { return localStorage.getItem(key); } catch { return null; }
  },
  set(key, value) {
    try { localStorage.setItem(key, value); } catch { /* private window: then it is not remembered */ }
  },
};

let project = null;      // {id, title, speakers}
let data = null;         // takes.json
let decisions = null;    // decisions.json
let sources = {};        // recordings by id
let sections = [];       // the sections of the script, then misc and b-roll
let newestBatch = 1;

let view = 'judge';      // judge, record or raw
let currentSection = null;
let currentTake = null;
let autoplay = true;     // play a take as soon as it is picked

/* ---------- loading ---------- */

// false: there is no takes.json yet, or something was changed here meanwhile and the answer is already old
async function load() {
  const before = edits;
  const reply = await fetch('/api/state');
  const state = await reply.json();
  if (!reply.ok) throw new Error(state.error);
  if (edits !== before || saving) return false;
  if (project && project.id !== state.project.id) {  // another project runs on this port now
    location.reload();
    return false;
  }
  project = state.project;
  if (!state.takes) return false;

  data = state.takes;
  decisions = state.decisions;
  sources = data.sources;
  for (const [id, source] of Object.entries(sources)) source.id = id;
  sections = [
    ...data.sections,
    { id: 'misc', scene: 'Without a section', title: 'Misc: seems complete, fits no line', lines: [], free: true },
    { id: 'broll', scene: 'Without a section', title: 'B-roll: pictures without speech', lines: [], free: true },
  ];
  pipelineTakes = new Map(data.takes.map(t => [t.id, t]));
  newestBatch = Math.max(1, ...data.takes.map(t => t.batch || 1));
  findOtherMics();
  textCache.clear();
  forget();
  return true;
}

/* ---------- takes ---------- */

let pipelineTakes = new Map();  // takes from takes.json; the others were made by the person
let otherMics = new Set();      // recordings, and names of mics, whose takes are marked as "not the usual mic"
let allCache = null;
let groupCache = {};
const textCache = new Map();

// forget what was worked out, because something has changed
function forget() {
  allCache = null;
  groupCache = {};
}

const storedTake = id => pipelineTakes.get(id) || decisions.made[id];

function take(id) {
  const stored = storedTake(id);
  const src = stored && sources[stored.source];
  if (!src) return null;
  const choice = decisions.takes[id] || {};
  const t = {
    ...stored,
    src,
    section: choice.section || stored.section,
    kind: choice.kind || stored.kind || 'take',  // take, falsestart or broll
    start: choice.in ?? stored.in,               // seconds in the recording
    end: choice.out ?? stored.out,
    status: choice.status || 'open',             // open, trash or joined
    rank: choice.rank || null,                   // 1 = best
    voiceOnly: !!choice.voiceOnly,
    note: choice.note || '',
    lines: stored.lines || [],
    flags: stored.flags || [],
    batch: stored.batch || src.batch || 1,
    moved: !!choice.section && choice.section !== stored.section,
    adjusted: choice.in != null || choice.out != null,
  };
  // the pipeline marks its takes itself, takes made here get the mark from their recording
  if (!pipelineTakes.has(id) && !t.flags.includes('other-mic')) {
    const mic = micOf(t);
    if (mic && (otherMics.has(mic.id) || otherMics.has(mic.mic))) t.flags = ['other-mic', ...t.flags];
  }
  return t;
}

const allTakes = () =>
  allCache || (allCache = [...data.takes, ...Object.values(decisions.made)].map(t => take(t.id)).filter(Boolean));
const takesIn = sectionId => allTakes().filter(t => t.section === sectionId);

// the matched stretch of a mic recording that covers the whole take
const syncOf = t => (t.src.sync || []).find(y => y.from - .05 <= t.start && t.end <= y.to + .05);

// the recording of the mic that is heard in this take, or null for camera sound
function micOf(t) {
  if (t.src.kind === 'sound') return t.src;
  const sync = syncOf(t);
  return sync ? sources[sync.mic] : null;
}

function findOtherMics() {
  otherMics = new Set();
  for (const t of data.takes) {
    if (!t.flags?.includes('other-mic')) continue;
    const mic = sources[t.sound?.source || t.source];
    if (mic?.kind !== 'sound') continue;
    otherMics.add(mic.id);
    if (mic.mic) otherMics.add(mic.mic);
  }
}

const isNewest = t => newestBatch > 1 && t.batch === newestBatch;
// new: of the newest batch and not judged yet
const isNew = t => isNewest(t) && t.status === 'open' && !t.rank && t.kind === 'take';
const isPicture = t => t.src.kind === 'camera' && !t.voiceOnly;

// order in the lists: camera clips first, then by the time of recording
function byTime(a, b) {
  return (a.src.kind === 'sound') - (b.src.kind === 'sound') || a.src.order - b.src.order || a.start - b.start;
}

// among takes that are not ranked: complete ones first, then the ones from the usual mic
function byUse(a, b) {
  return (a.complete === 'maybe') - (b.complete === 'maybe')
    || a.flags.includes('other-mic') - b.flags.includes('other-mic')
    || byTime(a, b);
}

/* The takes of one section, as the list on the right shows them:
   ranked       best first
   fresh        new and not judged yet
   rest         not ranked
   older        not ranked, on camera, from before the newest camera takes of this section
   replaced     all of these older camera takes, also ranked ones: what "Trash the older camera takes" takes away
   open         fresh + rest + older */
function groups(sectionId) {
  if (groupCache[sectionId]) return groupCache[sectionId];
  const here = takesIn(sectionId);
  const usable = here.filter(t => t.status === 'open' && t.kind !== 'falsestart');
  const unranked = usable.filter(t => !t.rank).sort(byUse);
  const filmedAgain = !section(sectionId)?.free && usable.some(t => isNewest(t) && isPicture(t));
  const isOlder = t => filmedAgain && t.batch < newestBatch && isPicture(t);

  const fresh = unranked.filter(isNew);
  const rest = unranked.filter(t => !isNew(t) && !isOlder(t));
  const older = unranked.filter(isOlder);
  return groupCache[sectionId] = {
    ranked: usable.filter(t => t.rank).sort((a, b) => a.rank - b.rank),
    fresh,
    rest,
    older,
    replaced: usable.filter(isOlder),
    open: [...fresh, ...rest, ...older],
    trash: here.filter(t => t.status === 'trash').sort(byTime),
    falseStarts: here.filter(t => t.status === 'open' && t.kind === 'falsestart').sort(byTime),
  };
}

/* ---------- sections ---------- */

const section = id => sections.find(s => s.id === id);
const sectionChoice = id => decisions.sections[id] || {};
const planOf = s => s.lines.map(l => l.t).join(' ') || s.title;
const directionsOf = s => [...new Set(s.lines.map(l => l.note).filter(Boolean))].join(' ');

// takes of another section that hold every line of this one too
function takesElsewhere(s) {
  const key = '+' + s.id;
  if (groupCache[key]) return groupCache[key];
  const holdsAll = t => s.lines.every(l => t.lines.includes(l.id));
  const holdsOwn = t => section(t.section)?.lines.some(l => t.lines.includes(l.id));
  return groupCache[key] = s.free || !s.lines.length ? [] : allTakes().filter(t =>
    t.section !== s.id && t.status === 'open' && t.kind === 'take' && t.lines.length > 1 && holdsAll(t) && holdsOwn(t));
}

// the one of them that is the best take of its own section. Then nothing has to be picked here
function coveredBy(s, bestOf = id => groups(id).ranked[0]?.id) {
  return takesElsewhere(s).find(t => bestOf(t.section) === t.id);
}

function stateOf(s) {
  const g = groups(s.id);
  if (s.free) return 'free';
  if (sectionChoice(s.id).retake) return 'retake';
  if (g.ranked.length || coveredBy(s)) return 'done';
  return g.open.length ? 'todo' : 'none';
}

/* ---------- saving and undo ---------- */

let edits = 0;                  // counts the changes made in this window
let saving = 0;                 // changes that are not on disk yet
let queue = Promise.resolve();  // they are sent one after the other
const undoList = [];

/* patch: {takes: {id: entry or null}, sections: {...}, made: {...}}. Always whole entries, null removes one.
   silent: this is an undo itself. label: what the short message says. */
function save(patch, { silent, label } = {}) {
  const before = {};
  let count = 0;
  for (const part in patch) {
    before[part] = {};
    for (const id in patch[part]) {
      const now = decisions[part][id];
      const next = patch[part][id];
      if (JSON.stringify(now ?? null) === JSON.stringify(next)) {
        delete patch[part][id];
        continue;
      }
      count++;
      before[part][id] = now ? structuredClone(now) : null;
      if (next === null) delete decisions[part][id];
      else decisions[part][id] = next;
    }
  }
  if (label) toast(label);
  if (!count) return draw();

  edits++;
  forget();
  if (!silent) {
    undoList.push({ before, section: currentSection, take: currentTake });
    if (undoList.length > 200) undoList.shift();
  }
  const status = $('#saved');
  if (!status.className) status.textContent = 'Saving…';
  saving++;
  const body = JSON.stringify({ project: project.id, ...patch });
  queue = queue.then(() => send(body));
  draw();
}

// tries again until it works, nothing is lost as long as the page stays open
async function send(body) {
  const status = $('#saved');
  let backup;
  for (;;) {
    let problem = 'Not saved! Is the server running?';
    try {
      const reply = await fetch('/api/decisions', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body });
      if (reply.ok) {
        const answer = await reply.json();
        backup = answer.backup;
        // another number than expected: another window has changed something too, look() then loads everything again
        decisions.rev = answer.rev === decisions.rev + 1 ? answer.rev : -1;
        break;
      }
      if (reply.status === 409) problem = 'Not saved! The server shows another project now';
    } catch { /* the server does not answer */ }
    status.className = 'err';
    status.textContent = problem;
    await sleep(1500);
  }
  saving--;
  if (saving) return;
  if (status.className) toast('Saved again');
  status.className = '';
  status.textContent = 'Saved ' + new Date().toTimeString().slice(0, 5) + (backup === 'failed' ? ', no backup' : '');
  status.title = backup === 'failed' ? 'The copy to the backup folder did not work, see logs/app.log' : '';
}

window.addEventListener('beforeunload', e => {
  if (saving) e.preventDefault();
});

// the whole entry of a take in decisions.json with this change. Empty values are left out, null: nothing is left
function takeEntry(id, change) {
  const entry = { ...decisions.takes[id], ...change };
  for (const key in entry) {
    if (entry[key] === null || entry[key] === undefined || entry[key] === '' || entry[key] === false) delete entry[key];
  }
  return Object.keys(entry).length ? entry : null;
}

function undo() {
  if (film) toggleFilm();
  const last = undoList.pop();
  if (!last) return toast('Nothing to undo');
  currentSection = last.section;
  currentTake = last.take;
  save(last.before, { silent: true });
  follow();
  toast('Undone');
}

// after an undo or new data: the player only stops if the cut of this take is another one now
function follow() {
  if (view !== 'judge') return draw();
  const t = currentTake && take(currentTake);
  const playing = player.take;
  if (!t || t.section !== currentSection || t.status === 'joined') return openSection(currentSection);

  const sameCut = playing?.start === t.start && playing?.end === t.end;
  if (playing?.id === t.id && playing.source === t.source && (sameCut || player.on)) {
    if (!sameCut) {
      frameTake(t);
      player.stopAt = t.end;
    }
    player.take = t;
    drawStage(t);
    draw();
  } else {
    pickTake(currentTake, false);
  }
}
