#!/usr/bin/env python3
"""Does each take start and end in a pause? Measured on the sound of the preview that the app plays, or on the 16 kHz copy if there is none yet.
usage: check_cuts.py"""
import os
from functools import lru_cache
import numpy as np
from common import SR, path, read
from media import decode, floats, sound


def db(x):
    return 10 * np.log10((x**2).mean() + 1e-14)


def main():
    T = read('takes.json'); S = T['sources']; bad = []

    @lru_cache(1)
    def aud(s):
        p = path(S[s]['preview'])
        return floats(decode(p, SR, 's16le')) if os.path.exists(p) else sound(s)
    takes = [t for t in T['takes'] if t['kind'] != 'broll']
    for t in takes:
        y = aud(t['source'])[int(t['in'] * SR):int(t['out'] * SR)]
        if len(y) < SR // 5:
            bad.append(f"{t['id']} shorter than 0.2 s"); continue
        e = np.array([db(y[i:i + 320]) for i in range(0, len(y) - 320, 160)]); speech = np.percentile(e, 85)
        a, b = e[:3].mean() - speech, e[-3:].mean() - speech
        if a > -13 or b > -13:
            flags = ' '.join(f for f in t['flags'] if 'tight' in f)
            bad.append(f"{t['id']} {t['kind']}: start {a:.0f} dB, end {b:.0f} dB against the speech; {t['text'][:70]} {flags}")
    without = sum(not os.path.exists(path(S[s]['preview'])) for s in {t['source'] for t in takes})
    print(f'{len(takes)} takes checked, {len(bad)} to look at' + (f'; {without} recordings have no preview yet' if without else ''))
    for b in bad:
        print('  ' + b)


if __name__ == '__main__':
    main()
