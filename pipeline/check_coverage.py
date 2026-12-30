#!/usr/bin/env python3
"""Is every second of speech in every recording inside a take, a false start or an ignored stretch with a reason?
usage: check_coverage.py     Speech is found by a separate detector (silero), not by the transcript."""
import os
import numpy as np
from common import SR, is_mic, read, wav16, write
from media import sound


def speech(sid):
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    x = sound(sid); x = np.clip(x * min(40, .5 / max(np.percentile(np.abs(x), 99.5), 1e-4)), -1, 1)
    opt = VadOptions(threshold=.5, min_silence_duration_ms=200, speech_pad_ms=0)
    return [[r['start'] / SR, r['end'] / SR] for r in get_speech_timestamps(x, opt)]


def left(spans, covered):
    """what remains of the spans outside of everything covered, pieces longer than 0.3 s"""
    out = []
    for q in ([s] for s in spans):
        for c, d in covered:
            q = [z for x, y in q for z in ((x, min(y, c)), (max(x, d), y)) if z[1] - z[0] > 1e-6]
        out += [z for z in q if z[1] - z[0] > .3]
    return out


def main():
    T, V = read('takes.json'), read('work/vad.json', {}); total = lost = 0; miss = []
    known = [*T['takes'], *T['ignored'], *[t['found_in'] for t in T['takes'] if 'found_in' in t]]
    for s, r in sorted(T['sources'].items(), key=lambda k: k[1]['order']):
        if s not in V:
            if not os.path.exists(wav16(s)):
                print('no sound file for', s); continue
            V[s] = speech(s)
        covered = [(t['in'], t['out']) for t in known if t['source'] == s]
        if not is_mic(s):
            covered += [(g['from'], g['to']) for g in r['sync']]      # this part is judged on the mic recording
        rest = left(V[s], covered); n, k = [sum(b - a for a, b in L) for L in (V[s], rest)]; total += n; lost += k
        if rest:
            miss.append(s); print(f'{s}: {k:.1f} of {n:.1f} s speech not accounted for:', ' '.join(f'{a:.1f}-{b:.1f}' for a, b in rest))
    write('work/vad.json', V, None)
    print(f"{len(T['sources'])} recordings, {total / 60:.1f} min of speech, {lost:.1f} s not accounted for, in {len(miss)} recordings")


if __name__ == '__main__':
    main()
