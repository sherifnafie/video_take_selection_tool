#!/usr/bin/env python3
"""script.json + matching + transcripts + work/find/final/<id>.json (what the agents found) + clip_notes.json + fixes.json -> takes.json, final.json
usage: build.py
Ids never change: work/id_registry.json remembers which stretch of which recording has which id.
work/fixes.json holds corrections per take id, times on the clock of the recording named in found_in. They are applied after the ids are given.
"found" is the cut a correction was made for. If the take is somewhere else by now, the correction is left out and build.py says so."""
import math, os, re, sys, time, warnings
from datetime import datetime
from functools import lru_cache
import numpy as np
import pyloudnorm
import dump, resolve
from common import PROJECT, SR, cfg, is_mic, path, read, write
from ids import KINDS, clips, matches, mics
from media import read_wav, rms, sound
warnings.filterwarnings('ignore', module='pyloudnorm')

C, A, CFG = clips(), mics(), cfg()
SY = {**{c: [] for c in C}, **matches()}
FIX = read('work/fixes.json', {}); NOTES = read('work/clip_notes.json', {}); REG = read('work/id_registry.json', {})
corrected = {}      # recording: [(in, out, words)] from fixes.json


@lru_cache(4)      # not all of them, that would not fit into memory
def aud(sid):
    return sound(sid)


@lru_cache(None)
def words(sid):
    """[[word, from, to, probability]] as transcribed"""
    return dump.clean((dump.load(sid) or {}).get('words', []))


def spelled(w):
    """one word the way project.json wants it written"""
    for wrong, right in CFG['spelling'].items():
        w = re.sub(rf'\b{re.escape(wrong)}\b', lambda m: right[:1].upper() + right[1:] if m[0][0].isupper() else right, w, flags=re.I)
    return w


def final_words(sid):
    """all words of a recording with the corrected ones in place, this is what the app and final.json show"""
    W = words(sid)
    for a, b, ws in corrected.get(sid, []):
        W = [w for w in W if not a - .05 <= (w[1] + w[2]) / 2 <= b + .05] + [[*w[:3], w[3] if len(w) > 3 else .99] for w in ws]
    return [[spelled(w[0]), *w[1:4]] for w in (sorted(W, key=lambda w: w[1]) if sid in corrected else W)]


def text_between(sid, a, b):
    return ' '.join(w[0] for w in words(sid) if a <= (w[1] + w[2]) / 2 <= b)


def cut(sid, i0, i1):
    """in and out on real silence: a little air before the first and after the last word, never inside a word"""
    W = words(sid); e = 20 * np.log10(rms(aud(sid), SR // 100))      # dB, 100 values per second
    e = np.convolve(np.pad(e, 1, 'edge'), [.25, .5, .25], 'valid')
    T = len(e) / 100; a, b = W[i0][1], W[i1][2]
    before = (W[i0 - 1][1] + W[i0 - 1][2]) / 2 if i0 else 0.; after = (W[i1 + 1][1] + W[i1 + 1][2]) / 2 if i1 + 1 < len(W) else T
    near = e[int(max(0, a - 1) * 100):int(min(T, b + 1) * 100)]; speech, floor = np.percentile(near, 85), np.percentile(near, 4)
    limit = min(speech - 14, floor + (speech - floor) * .42)

    def pause(lo, hi, last):
        """the last or first quiet run of at least 60 ms between lo and hi, else the quietest point -> from, to, True if there was none"""
        i, j = int(max(0, lo) * 100), int(min(T, hi) * 100); runs = []; start = None
        for k, quiet in enumerate([*(e[i:j] < limit), False]):
            if quiet and start is None:
                start = k
            if not quiet and start is not None:
                if k - start >= 6:
                    runs.append((i + start, i + k))
                start = None
        if not runs:
            k = i + int(np.argmin(e[i:j])) if j > i else i
            return k / 100, k / 100, True
        r = runs[-1 if last else 0]
        return r[0] / 100, r[1] / 100, False

    # the start is between the middle of the word before and the middle of the first word, the end the same way
    p0, p1, tight_in = pause(max(before, a - 1.6), min((W[i0][1] + W[i0][2]) / 2, a + .35), True)
    q0, q1, tight_out = pause(max((W[i1][1] + W[i1][2]) / 2, b - .35), min(after, b + 1.6), False)
    lo = max(p0 + (0 if i0 == 0 else min(.05, (p1 - p0) * .3)), p1 - .25)
    hi = min(q1 - (0 if i1 + 1 >= len(W) else min(.05, (q1 - q0) * .3)), q0 + .35)
    flags = [f for f, tight in (('tight-in', tight_in), ('tight-out', tight_out)) if tight]
    return round(max(0, lo), 3), round(min(T, max(hi, lo + .2)), 3), flags


def to_clip(m, a, b):
    """the camera clip that filmed a..b of recording m -> clip, in, out on its clock, and why not if it is only partly on it"""
    best = None
    for c in C:
        for s in SY[c]:
            if s['mic'] == m:
                ca, cb = a - s['offset'], b - s['offset']; ov = min(cb, C[c]['dur']) - max(ca, 0)
                if ov > 0 and (best is None or ov > best[0]):
                    best = ov, c, ca, cb
    if best:
        ov, c, ca, cb = best
        if ca > -.3 and cb < C[c]['dur'] + .35:
            return c, max(0, ca), min(C[c]['dur'], cb), None
        if ov / (b - a) > .15:
            return None, a, b, f'the camera ran only for {ov / (b - a) * 100:.0f} % of it ({c})'
    return None, a, b, None


def gain(sid, a, b):
    """what brings a take to the same loudness as the others, in dB. Camera clips are measured on the sound that the app plays"""
    played = path('work', 'audio48', sid + '.wav')
    y, sr = read_wav(played, a, b) if not is_mic(sid) and os.path.exists(played) else (aud(sid)[int(a * SR):int(b * SR)], SR)
    if len(y) < .45 * sr:
        return 0.
    l = pyloudnorm.Meter(sr).integrated_loudness(y.astype(np.float64))
    return round(float(np.clip(-18 - l, -24, 40)), 1) if math.isfinite(l) else 0.


def autoflags(sid, a, b):
    x = aud(sid)[int(a * SR):int(b * SR)]; f = []
    if len(x) < SR // 100:
        return f
    hot = np.abs(x) > .985; e = 20 * np.log10(rms(x, SR // 100))
    if (hot[1:] & hot[:-1]).sum() > 25:
        f.append('clipping')
    if np.percentile(e, 90) - np.percentile(e, 5) < 17:
        f.append('noise')
    return f


def give_id(section, src, a, b, taken):
    """the id this stretch already has (at least half of it is the same), or a new one"""
    for i, r in REG.items():
        if r['source'] == src and i not in taken and min(b, r['out']) - max(a, r['in']) > .5 * max(b - a, r['out'] - r['in']):
            r.update({'in': a, 'out': b}); return i
    n = 1 + max([int(i.rsplit('-', 1)[1]) for i in REG if i.rsplit('-', 1)[0] == section], default=0); i = f'{section}-{n:02d}'
    REG[i] = dict(source=src, **{'in': a, 'out': b}); return i


def speech_takes(ignored, problems, replaced):
    """one take or false start for every item the agents found; everything else goes to ignored"""
    takes, taken = [], set(); known = {s['id'] for s in read('script.json')['sections']} | {'misc', 'broll'}
    found = {s: read(f'work/find/final/{s}.json', dict(items=[]))['items'] for s in [*A, *C]}
    for s, it in [(s, it) for s in found for it in found[s]]:
        i0, i1 = it['words']; a, b, tight = cut(s, i0, i1) if it.get('cut') is None else (*it['cut'], [])
        if it['kind'] == 'ignored':
            text = ' '.join(w[0] for w in words(s)[i0:i1 + 1])
            ignored.append(dict(source=s, reason=it.get('reason', ''), text=text, **{'in': a, 'out': b})); continue
        if it['section'] not in known:
            sys.exit(f"{s}, words {i0}-{i1}: section {it['section']} is not in script.json")
        if it.get('id'):      # joined by hand, has its own id
            i = it['id']; REG[i] = dict(source=s, **{'in': a, 'out': b}); replaced.update({old: i for old in it.get('replaces', [])})
        else:
            i = give_id(it['section'], s, a, b, taken)
        taken.add(i); fx = FIX.get(i, {})
        if fx and max(abs(fx['found'][0] - a), abs(fx['found'][1] - b)) > .3:
            problems.append(f"{i}: the correction was made for {fx['found']}, the take is now at {a}-{b}"); fx = {}
        if fx:
            a0, b0 = a, b; a, b = fx.get('in', a), fx.get('out', b)
            it = dict(it, **{k: fx[k] for k in ('kind', 'complete', 'remark') if k in fx}); tight = [] if 'in' in fx or 'out' in fx else tight
            for u, v in ((a0, a), (b, b0)):      # what the new cut leaves out stays accounted for
                if v - u > .3:
                    ignored.append(dict(source=s, reason=f'cut off from {i}', text=text_between(s, u, v),
                                        **{'in': round(u, 3), 'out': round(v, 3)}))
            if 'words' in fx:
                if not all(a - .05 <= (w[1] + w[2]) / 2 <= b + .05 for w in fx['words']):
                    sys.exit(f'fixes.json, {i}: some of the words are outside of {a}-{b}')
                corrected.setdefault(s, []).append((a, b, fx['words']))
        c, x, y, why = to_clip(s, a, b) if is_mic(s) else (None, a, b, None)
        flags = ['maybe-incomplete'] * (it.get('complete') == 'maybe') + ['camera-sound'] * (not is_mic(s))
        flags += it.get('flags', []) + autoflags(s, a, b)
        flags = [f for f in dict.fromkeys(flags + tight + fx.get('flags_add', [])) if f not in fx.get('flags_remove', [])]
        takes.append(dict(
            id=i, section=it['section'], kind=it['kind'], lines=it.get('lines', []), complete=it.get('complete', 'yes'),
            speaker=it.get('speaker', CFG['speakers'][0]), source=c or s, **{'in': round(x, 3), 'out': round(y, 3)},
            found_in=dict(source=s, words=[i0, i1], **{'in': a, 'out': b}), flags=flags,
            remark='. '.join(q for q in (it.get('remark', ''), why and 'Sound only: ' + why) if q), gain_db=gain(c or s, x, y)))
    problems += [f'{i}: correction without a take' for i in FIX if i not in taken]
    return takes


def broll_takes():
    out, taken = [], set()
    for b in NOTES.get('broll', []):
        i = give_id('broll', b['source'], b['in'], b['out'], taken); taken.add(i)
        out.append(dict(id=i, section='broll', kind='broll', lines=[], complete='yes', speaker=None, source=b['source'],
                        **{'in': b['in'], 'out': b['out']}, title=b['title'], shot=b.get('shot'), flags=b.get('flags', []),
                        remark=b.get('remark', ''), gain_db=min(12, gain(b['source'], b['in'], b['out']))))
    return out


def all_sources():
    """every recording in the order of time, with all its words. A clip has the words of the mic where one ran, else those of its own sound"""
    clock = [s['clock'] for L in SY.values() for s in L]; usual = float(np.median(clock)) if clock else 0.; S = {}
    when = {**{m: r['start'] for m, r in A.items()}, **{c: r['start'] + (SY[c][0]['clock'] if SY[c] else usual) for c, r in C.items()}}
    for n, (s, t) in enumerate(sorted(when.items(), key=lambda q: q[1])):
        mic = is_mic(s); r = (A if mic else C)[s]; W = [w[:4] for w in final_words(s)]
        S[s] = dict(kind='sound' if mic else 'camera', file=f"{KINDS[s[0]][0]}/{r['file']}", dur=round(r['dur'], 3), order=n + 1,
                    clock=datetime.fromtimestamp(t).strftime('%H:%M'), preview=f"previews/{s}.{'m4a' if mic else 'mp4'}",
                    batch=r.get('batch', 1))
        if mic:
            S[s]['clips'] = [c for c in C if any(g['mic'] == s for g in SY[c])]
            if r.get('mic'):
                S[s]['mic'] = r['mic']
            if not W and np.abs(aud(s)).max(initial=0) < .001:
                S[s]['silent'] = True
        else:
            keys = 'mic', 'offset', 'drift_ppm', 'from', 'to', 'confidence', 'start_ms', 'end_ms'
            S[s]['sync'] = [{k: g.get(k) for k in keys} for g in SY[s]]
            W = [w for w in W if not any(g['from'] <= (w[1] + w[2]) / 2 <= g['to'] for g in SY[s])]
            for g in SY[s]:
                moved = [[w[0], round(w[1] - g['offset'], 3), round(w[2] - g['offset'], 3), w[3]] for w in final_words(g['mic'])]
                W += [w for w in moved if g['from'] <= (w[1] + w[2]) / 2 <= g['to']]
            W.sort(key=lambda w: w[1])
        S[s]['words'] = W
    return S


def complete(takes, S):
    """add picture, sound, words and batch to the takes, and what was seen in the pictures"""
    for t in takes:
        a, b = t['in'], t['out']; pic, snd, y = resolve.windows(S, t['source'], a, b)
        t.update(picture=pic, sound=snd, type='sound only' if not pic else 'camera and mic' if is_mic(snd['source']) else 'camera sound',
                 sync=y and {k: y[k] for k in ('mic', 'offset', 'drift_ppm', 'confidence')},
                 words=[[w[0], round(w[1] - a, 3), round(w[2] - a, 3)] for w in S[t['source']]['words'] if a - .05 <= (w[1] + w[2]) / 2 <= b + .05],
                 batch=max(S[s]['batch'] for s in (t['source'], t.get('found_in', t)['source'])))
        t['text'] = ' '.join(w[0] for w in t['words'])
    for n in NOTES.get('takeflags', []):
        for t in takes:
            if 'ids' in n:
                hit = t['id'] in n['ids']
            else:
                hit = t['kind'] != 'broll' and n['rec'] in (t['source'], t['found_in']['source'])
                hit = hit and min(t['out'], n.get('out', 1e9)) - max(t['in'], n.get('in', 0)) > .3
            if hit:
                t['flags'] = list(dict.fromkeys(t['flags'] + n['flags']))
                t['remark'] = '. '.join(q for q in (t['remark'], n.get('remark', '')) if q)


def main():
    ignored, problems, replaced = [], [], {}
    takes = speech_takes(ignored, problems, replaced) + broll_takes(); S = all_sources()      # in this order: the words need all corrections
    takes.sort(key=lambda t: (S[t['source']]['order'], t['in'])); complete(takes, S)
    before = {t['id']: t['source'] for t in read('takes.json', dict(takes=[]))['takes']}; choices = read('decisions.json', {}).get('takes', {})
    for t in takes:      # the times in decisions.json are on the clock of the source
        e = choices.get(t['id'], {})
        if before.get(t['id'], t['source']) != t['source'] and ('in' in e or 'out' in e):
            problems.append(f"{t['id']} belongs to {t['source']} now, but the person cut it when it belonged to {before[t['id']]}: "
                            'the cut must be made again')
    write('work/id_registry.json', REG)
    write('takes.json', dict(
        version=1, made=time.strftime('%Y-%m-%dT%H:%M:%S%z'),
        about='in/out: seconds from the start of the file named in source. picture/sound: the same in the original files. '
              'words: seconds from the start of the take.',
        sections=read('script.json')['sections'], shots=NOTES.get('shots', []), takes=takes, replaced=replaced,
        ignored=ignored + NOTES.get('ignored', []), sources=S))
    resolve.write(PROJECT)
    n = {k: sum(t['kind'] == k for t in takes) for k in ('take', 'falsestart', 'broll')}
    print(f"{n['take']} takes, {n['falsestart']} false starts, {n['broll']} b-roll, {len(ignored)} stretches left out, {len(FIX)} corrections")
    if tight := [t['id'] for t in takes if {'tight-in', 'tight-out'} & set(t['flags'])]:
        print('no pause at the cut:', ' '.join(tight))
    for p in problems:
        print('PROBLEM', p)


if __name__ == '__main__':
    main()
