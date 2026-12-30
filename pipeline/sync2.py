#!/usr/bin/env python3
"""Second step of the matching, writes work/sync_final.json.
usage: sync2.py [--again]     (default: only clips that have no entry yet)
The certain matches of sync.py give the difference between the camera clock and the clock of the mic. With it every overlap of a clip and a
recording is known to about 2 s and is then measured exactly. One clip can have several recordings. Two methods that know nothing of each
other must agree: GCC-PHAT on the waveform, and envelope correlation at 1 kHz (env_ms = how far it is from the first).
If the clocks are of no use, only what sync.py found by the sound alone counts, and it has to be clearer.

work/sync_final.json: {"C01": [{mic, offset, drift_ppm, from, to (seconds in the clip), start_ms, end_ms, env_ms, agree, windows, score,
clock, confidence}]}. confidence: certain, likely or weak. Weak ones are not used.
work/sync_fixes.json, written by hand, has the last word: {"C05": [{"mic": "A03", "confidence": "likely", "offset": 12.34, "about": "why"}]}.
offset can be left out if the measured one is right; "confidence": "weak" throws a wrong match out. After taking something out of this file
again, use --again."""
import sys
from functools import lru_cache
import numpy as np
from scipy.signal import butter, sosfilt
from common import SR, read, write
from ids import clips, mics
from media import sound
from sync import feat, fine


def clock_difference(S1):
    """mic clock against camera clock in seconds, or None if it can't be trusted"""
    best = [r['best'][0] for r in S1.values() if r['best']]
    cl = [b['clock'] for b in best if b['score'] > 12 and b.get('agree', 0) >= 5]
    if len(cl) < 2:
        print(f'only {len(cl)} certain matches, too few to use the clocks: only what the sound alone says counts'); return None
    med = float(np.median(cl)); near = sum(abs(c - med) <= 4 for c in cl)
    print(f'clock difference from {len(cl)} certain matches: {med:.1f} s, from {min(cl):.1f} to {max(cl):.1f}')
    if near < 2 or near < .8 * len(cl):
        print('the clocks do not agree (another camera, or a clock that was set again?): only what the sound alone says counts'); return None
    return med


def env(x):
    y = np.abs(sosfilt(butter(4, [250, 4000], 'bandpass', fs=SR, output='sos'), x)); n = SR // 1000; k = len(y) // n
    e = np.log(y[:k * n].reshape(k, n).mean(1) + 1e-5); e = np.convolve(e, np.hanning(21) / np.hanning(21).sum(), 'same')
    return np.diff(e, prepend=e[0])


@lru_cache(4)
def mic_sound(m):
    y = sound(m); return y, feat(y), env(y)


def span(offset, clip, mic):
    """the part of the clip during which the mic ran"""
    return {'from': round(max(0, -offset), 3), 'to': round(min(clip['dur'], mic['dur'] - offset), 3)}


def measure(x, a, ea, m, exp, clip, mic, least):
    """exact offset of one pair whose offset is about exp, or None. x, a, ea: sound, features and envelope of the clip"""
    y, b, eb = mic_sound(m); best = None
    for k in range(int((exp - 4) * 100), int((exp + 4) * 100)):      # camera frame i belongs to mic frame i + k
        i0, i1 = max(0, -k), min(a.shape[1], b.shape[1] - k)
        if i1 - i0 < 120:
            continue
        s = float((a[:, i0:i1] * b[:, i0 + k:i1 + k]).mean()) * np.sqrt(i1 - i0)
        if best is None or s > best[0]:
            best = (s, k / 100)
    if best is None:
        return None
    q = fine(x, y, best[1]) or dict(offset=best[1], drift_ppm=0, agree=0, windows=0, points=[], overlap=[0, 0])
    k0 = int(round(q['offset'] * 1000)); i0, i1 = max(0, -k0) + 60, min(len(ea), len(eb) - k0) - 60
    if i1 - i0 < 400:
        return None
    r = [float((ea[i0:i1] * eb[i0 + k0 + d:i1 + k0 + d]).mean()) for d in range(-50, 51)]

    good = [p for p in q['points'] if abs(p[1] - q['offset']) < .012]; t0, t1 = q['overlap']
    off = lambda P: round((np.median([p[1] for p in P]) - q['offset']) * 1000, 1) if P else None
    conf = 'certain' if q['agree'] >= 5 and best[0] > 8 else 'likely' if best[0] > least and q['agree'] >= 2 else 'weak'
    return dict(mic=m, offset=round(q['offset'], 4), drift_ppm=q['drift_ppm'], **span(q['offset'], clip, mic),
                start_ms=off([p for p in good if p[0] < t0 + 8]), end_ms=off([p for p in good if p[0] > t1 - 8]),
                env_ms=int(np.argmax(r)) - 50, agree=q['agree'], windows=q['windows'], score=round(best[0], 1),
                clock=round(mic['start'] + q['offset'] - clip['start'], 2), confidence=conf)


def fix(c, L, fixes, C, M, S1):
    """the decisions from work/sync_fixes.json for one clip"""
    for f in fixes:
        m = f['mic']
        if c not in C or m not in M:
            sys.exit(f'work/sync_fixes.json names {c} and {m}, one of them does not exist')
        r = next((r for r in L if r['mic'] == m), None)
        if r is None:
            o = f.get('offset', next((b['offset'] for b in S1.get(c, {}).get('best', []) if b['mic'] == m and 'offset' in b), None))
            if o is None:
                sys.exit(f'work/sync_fixes.json: {m} was not measured for {c}, please give the offset')
            r = dict(mic=m, offset=o, drift_ppm=0., clock=round(M[m]['start'] + o - C[c]['start'], 2)); L.append(r)
        r.update({k: v for k, v in f.items() if k != 'mic'}); r.setdefault('confidence', 'likely')
        r.update(span(r['offset'], C[c], M[m]))
    return sorted(L, key=lambda r: r['from'])


def main():
    C, M, S1 = clips(), mics(), read('work/sync.json', {}); FIX = read('work/sync_fixes.json', {})
    out = {} if '--again' in sys.argv else read('work/sync_final.json', {})

    def late(c):      # sync.py found a match in a recording that came later than the clip
        return any(b['score'] > 8 and b['mic'] not in [r['mic'] for r in out[c]] for b in S1.get(c, {}).get('best', []))
    todo = [c for c in C if c not in out or late(c)]
    med = clock_difference(S1) if todo and M else None; least = 8 if med is None else 4.5
    for c in todo:
        if med is None:
            exp = {b['mic']: b['coarse'] for b in S1.get(c, {}).get('best', []) if b['score'] > 4.5}
        else:
            exp = {m: C[c]['start'] + med - M[m]['start'] for m in M}
        exp = {m: o for m, o in exp.items() if min(C[c]['dur'], M[m]['dur'] - o) - max(0, -o) >= 1.5}
        if exp:
            x = sound(c); a, ea = feat(x), env(x)
        out[c] = [r for m, o in exp.items() if (r := measure(x, a, ea, m, o, C[c], M[m], least))]
    for c in FIX:
        out[c] = fix(c, out.get(c, []), FIX[c], C, M, S1)
    write('work/sync_final.json', out)
    print(f'{len(todo)} clips measured, {len(out) - len(todo)} were done before')
    for c in [c for c in out if c in todo or c in FIX]:
        print(c, f"{C[c]['dur']:6.1f} s ", ' | '.join(
            f"{r['mic']} {r['offset']:.3f} s, clip {r['from']:.1f}-{r['to']:.1f}, {r['confidence']}"
            + (f" (score {r['score']}, windows {r['agree']} of {r['windows']}, envelope {r['env_ms']} ms, clock {r['clock']})"
               if 'score' in r else '')
            + (f", by hand: {r['about']}" if r.get('about') else '') for r in out[c]) or 'no recording at that time')


if __name__ == '__main__':
    main()
