# Files and formats

Everything about one film is in one project folder: `project/` in this repo by default, or the folder that the environment variable `TAKES_PROJECT` names. Git ignores it.

```
project/
  project.json          settings (start from examples/project.example.json)
  script.json           the script, cut into sections (start from examples/script.example.json)
  originals/camera/     checked copies of the camera clips, read-only
  originals/audio/      checked copies of the sound recordings, read-only
  previews/             small versions for the app: C01.mp4, A01.m4a, C01.peaks, A01.peaks
  work/                 everything in between, see below
  takes.json            made by pipeline/build.py, never edited by hand
  decisions.json        what the person did in the app. Nothing but the app may write this file
  final.json            both joined: for every section the ranked takes. The edit reads this one
  logs/                 app.log and app.json (which server is running)
```

## Ids

- `A01`, `A02` ... sound recordings, `C01`, `C02` ... camera clips, in the order they were recorded within each batch. `work/audio_ids.json` and `work/camera_ids.json` say which file is which.
- `b1-03` is the third take that was found for section `b1`. An id is never reused or renumbered, and it stays with the take when the person moves it to another section. `work/id_registry.json` remembers them.
- `b1-m1`: a take that the person made in the app (split off, or cut out of a recording).
- Batch: 1 for the first import, one higher for every later one. The app marks sections that got new takes in the newest batch.

`work/audio_ids.json`, `work/camera_ids.json`: `{"A01": {"file": "...", "dur": 12.3, "start": 1798559726.8, "batch": 1, "mic": "lavalier"}}`. `start` is the clock of the device in seconds. `mic` (sound only) is optional free text, shown in the app.

## project.json

See `examples/project.example.json`. The first of `speakers` is the main one. `terms` go into the prompt of the speech model. `prompt` (optional) replaces that prompt: for a language other than English, write one in that language with a few fillers and restarts. `backup_dir: null` switches the backup off.

## script.json

`{"sections": [...]}` in film order. One section = one thing that is recorded on its own, so one or two sentences.

| key | meaning |
|---|---|
| `id` | short and stable, letters and digits, e.g. `b1` |
| `scene` | heading in the app |
| `cam` | `true` = planned on camera, `false` = voiceover, `"both"` = some lines on camera |
| `place` | where it is filmed, or null |
| `optional` | true if the film works without it |
| `extra` | true for things that are not in the script |
| `lines` | `{"id", "t": planned wording, "old": an older wording, "cam", "note"}`. The first line has the id of the section |

Two more sections always exist: `misc` (sounds like a finished line but fits nowhere) and `broll` (pictures without a line).

## takes.json

`sections`, `shots`, `takes`, `replaced` (old id: new id), `ignored` (all other speech, each with a reason), `sources`.

A take:

| key | meaning |
|---|---|
| `id`, `section`, `lines` | the lines it covers |
| `kind` | `take`, `falsestart` or `broll` |
| `source`, `in`, `out` | recording it belongs to, seconds on the clock of that file. A voice take that was filmed belongs to the camera clip |
| `picture`, `sound` | `{source, file, in, out}` in the original files. `picture` is null for sound only |
| `type` | `sound only`, `camera and mic` or `camera sound` |
| `sync` | `{mic, offset, drift_ppm, confidence}` or null |
| `words`, `text` | `[word, from, to]`, seconds from the start of the take |
| `complete` | `yes` or `maybe` |
| `flags` | e.g. `maybe-incomplete`, `stumble`, `other-voice`, `wording`, `clipping`, `noise`, `other-mic` (not the usual mic), `camera-sound`, `tight-in`, `tight-out` |
| `remark` | short note from the sorting |
| `speaker`, `batch`, `gain_db` | `gain_db` only evens out the loudness in the app |
| `found_in` | recording and word numbers it was found in |
| `title`, `shot` | b-roll only |

A source: `{kind: "camera"|"sound", file, dur, order, clock: "14:05", preview, batch, words: [[word, from, to, probability]], sync: [...] (camera), clips: [...] (sound), mic (sound), silent (sound, true if nothing is on it)}`. An entry of `sync`: `{mic: "A03", offset, drift_ppm, from, to, confidence: "certain"|"likely", start_ms, end_ms}`.

**Offset: time in the sound recording = time in the camera clip + offset.**

## decisions.json

Only what the person did. `rev` counts up with every change.

- `takes.<id>`: `status` (`trash`, `joined`), `rank` (1 = best), `voiceOnly`, `in`, `out` (new cut, clock of `source`), `section` (moved), `kind`, `note`
- `sections.<id>`: `retake`, `note`
- `made.<id>`: takes the person made

The app only accepts a change that carries the id of this project. Every change is also added to `work/decisions.log.jsonl`. `decisions.json.bak` is the state before the last change, and dated copies go to `backup_dir`. Trash never deletes a recording: one recording holds many takes.

## final.json

`sections` in film order, and `other` (false starts, b-roll, misc). Per section:

- `state`: `chosen`, `not ranked yet`, `retake`, `all in trash`, `nothing recorded`, or `covered` (the best take of another section already holds these lines, `covered_by` names it)
- `best`, `ranked` (best first), `not_ranked`, `trash`, `retake`, `note`

Every take there has `picture`, `sound` (seconds in the original files), `use` (`picture and sound` or `voice only`), `sync`, `length`, `text`, `flags`, `remark`, `note` (from the person), `adjusted` (the person changed the cut).

## work/

| file | made by | what |
|---|---|---|
| `copy_camera.json`, `copy_audio.json` | `copy_verified.py` | where each file came from, SHA-256 |
| `audio16/<id>.wav` | `audio.py` | 16 kHz mono for measuring and transcribing |
| `sync_fixes.json` | main agent | matches decided by hand: `{"C05": [{"mic": "A03", "confidence": "likely", "offset": optional, "about": "why"}]}` |
| `sync.json`, `sync_final.json` | `sync.py`, `sync2.py` | which sound recording belongs to which clip, and the offset |
| `tx_first/<id>.json` | `transcribe.py` | first transcript, all words with times. Its word numbers are used everywhere |
| `tx_second/<id>.json` | `transcribe.py --second` | optional second transcript, shown below the first one for the sorting agents |
| `audio48/<id>.wav`, `vad.json` | `previews.py`, `check_coverage.py` | sound of the previews, detected speech. Can be made again |
| `find/in/<id>.txt` | `dump.py` | numbered transcript for the sorting agents |
| `find/SECTIONS.md` | `dump.py` | the script for the sorting agents |
| `find/out/`, `find/check/` | sorting agents | first and second, independent sorting |
| `find/decided.json` | main agent | what holds where the two differ |
| `find/final/` | `merge_find.py` | the result that `build.py` reads |
| `clip_notes.json` | picture agent | `broll`, `shots`, `takeflags`, `ignored` |
| `second_listen.json` | `second_listen.py` | second transcript of every take with a larger model |
| `fixes.json` | main agent | corrected cuts and texts per take, each with a reason |
| `sheets/<id>.jpg` | `sheets.py` | small pictures with times, to look at a clip without playing it |

`find/out/<id>.json`: `{"items": [{"words": [i0, i1], "kind": "take", "section": "b1", "lines": ["b1"], "complete": "yes", "speaker": "Alex", "flags": [], "remark": ""}]}`, see `docs/sorting_brief.md`.

`find/decided.json`: `{"A07": [[item, item, ...], ...]}`: every inner list replaces all items of that recording between its first and its last word. An item may carry its own `id` and `replaces` when takes were joined by hand.

`clip_notes.json`:
- `broll`: `{source, in, out, title, shot, flags, remark}`
- `shots`: planned pictures, `{id, name, what, state: "some"|"none", label}`
- `takeflags`: `{ids: [...]}` or `{rec, in, out}` plus `flags`, `remark`
- `ignored`: `{source, in, out, reason}`

`fixes.json`: `{"b1-03": {"found": [in, out] as it was, "in", "out", "words": [[word, from, to]], "complete", "kind", "remark", "flags_add", "flags_remove", "why"}}`, times on the clock of the recording named in `found_in`.
