#!/usr/bin/env python3
"""First step of the matching: compare every camera clip with every sound recording by the sound itself, the clocks are not used.
usage: sync.py [--again]     (default: only pairs that were not compared yet)
coarse: energy changes in 10 bands, 100 per second, correlated over all shifts. fine: GCC-PHAT on the waveform in 4 s windows -> offset and drift.
Offset: time in the sound recording = time in the camera clip + offset (seconds).
Writes work/sync.json: {"C01": {"mics": [compared with], "best": [the four best matches]}}. sync2.py decides what is a match."""
import sys
import numpy as np
from scipy.signal import fftconvolve, stft
from common import SR, read, write
from ids import clips, mics
from media import sound


def feat(x):
    hop, n = SR // 100, 512
    x = np.pad(x, n // 2); x = np.pad(x, (0, -(len(x) - n) % hop)); frames = (len(x) - n) // hop + 1
    ed = np.geomspace(180, 6500, 11); B = []
    for i in range(0, frames, 6000):      # one minute at a time, or a long recording fills the memory
        j = min(i + 6000, frames)
        f, _, Z = stft(x[i * hop:(j - 1) * hop + n], SR, nperseg=n, noverlap=n - hop, boundary=None, padded=False)
        P = np.abs(Z)**2; B.append(np.stack([P[(f >= a) & (f < b)].sum(0) for a, b in zip(ed[:-1], ed[1:])]))
    B = np.concatenate(B, axis=1)
    L = np.log(B + np.percentile(B, 20, axis=1, keepdims=True) + 1e-12)
    D = np.diff(L, axis=1, prepend=L[:, :1]); D = D - D.mean(1, keepdims=True)
    return D / (D.std(1, keepdims=True) + 1e-9)


def coarse(a, b):
    """a: camera, b: mic, at least 2.5 s of overlap -> offset, score, score of the second best place, correlation, overlap"""
    n, m = a.shape[1], b.shape[1]; c = sum(fftconvolve(b[i], a[i][::-1]) for i in range(a.shape[0])) / a.shape[0]
    lag = np.arange(-(n - 1), m); ov = np.minimum(m, lag + n) - np.maximum(0, lag); ok = ov > 250
    s = np.where(ok, c / np.sqrt(np.maximum(ov, 1)), -9); k = int(np.argmax(s))
    s2 = s.copy(); s2[max(0, k - 100):k + 101] = -9
    return lag[k] / 100, float(s[k]), float(s2.max()), float(c[k] / ov[k]), ov[k] / 100


def phat(a, b, maxlag):
    """shift between two pieces of sound in seconds, and how clear the peak is"""
    n = 1 << int(np.ceil(np.log2(len(a) + len(b)))); X = np.fft.rfft(b, n) * np.conj(np.fft.rfft(a, n))
    fr = np.fft.rfftfreq(n, 1 / SR); W = ((fr > 150) & (fr < 6000)) / (np.abs(X)**.8 + 1e-9)
    r = np.fft.irfft(X * W, n); k = int(maxlag * SR); r = np.concatenate([r[-k:], r[:k + 1]]); i = int(np.argmax(np.abs(r)))
    return (i - k) / SR, float(abs(r[i]) / (np.sqrt((r**2).mean()) + 1e-12))


def fine(x, y, o):
    """x: camera, y: mic, o: coarse offset -> exact offset, or None"""
    pts = []; t0, t1 = max(0, -o), min(len(x) / SR, len(y) / SR - o); W = 4.; t = t0
    while t < t1 - 1.5:
        e = min(t + W, t1); a = x[int(t * SR):int(e * SR)]; s = int((t + o) * SR); b = y[max(0, s):s + len(a)]
        if len(b) > SR:
            d, pk = phat(a[:len(b)], b, .12); pts.append([round((t + e) / 2, 2), round(o + d, 5), round(pk, 1)])
        t += W / 2
    g = [p for p in pts if p[2] > 9]
    if len(g) < 2:
        g = sorted(pts, key=lambda p: -p[2])[:3]
    med = float(np.median([p[1] for p in g])) if g else 0; h = [p for p in g if abs(p[1] - med) < .012]
    if not h:
        return None
    T, O = np.array([p[0] for p in h]), np.array([p[1] for p in h]); drift = 0.
    if len(h) >= 5 and T.max() - T.min() > 15:
        drift = float(np.polyfit(T, O, 1)[0])
    return dict(offset=float(np.median(O)), drift_ppm=round(drift * 1e6, 1), agree=len(h), windows=len(pts),
                spread_ms=round(float(O.std()) * 1000, 2), points=pts, overlap=[round(t0, 2), round(t1, 2)])


def compare(c, todo, C, M, F):
    """the four best matches of clip c among the recordings todo; F keeps the features of the recordings"""
    x = sound(c); g = feat(x); r = []
    for m in todo:
        if m not in F:
            F[m] = feat(sound(m)).astype(np.float32)
        r.append((m, *coarse(g, F[m])))
    L = []
    for m, o, s, s2, corr, _ in sorted(r, key=lambda q: -q[2])[:4]:
        if s > 0:      # else the clip is too short, or silent
            L.append(dict(mic=m, coarse=o, score=round(s, 2), second=round(s2, 2), corr=round(corr, 3),
                          clock=round(M[m]['start'] + o - C[c]['start'], 1), **(fine(x, sound(m), o) or {})))
    return L


def main():
    C, M = clips(), {m: r for m, r in mics().items() if r['dur'] >= 3}; F = {}; n = 0
    out = {} if '--again' in sys.argv else read('work/sync.json', {})
    if not M:
        print('no separate sound recordings, the sound of the camera is used')
    for c in C:
        old = out.get(c, dict(mics=[], best=[])); todo = [m for m in M if m not in old['mics']]
        if not todo:
            continue
        n += 1; best = sorted(old['best'] + compare(c, todo, C, M, F), key=lambda q: -q['score'])[:4]
        out[c] = dict(mics=old['mics'] + todo, best=best); write('work/sync.json', out, None)
        print(c, f"{C[c]['dur']:6.1f} s ", ' || '.join(
            f"{b['mic']} {b['coarse']:.2f} s, score {b['score']} (next best place {b['second']}), "
            f"windows that agree {b.get('agree', 0)} of {b.get('windows', 0)}, clock {b['clock']}" for b in best[:2]) or 'nothing to compare', flush=True)
    print(f'{n} of {len(C)} clips compared, the others were done before')


if __name__ == '__main__':
    main()
