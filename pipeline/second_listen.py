#!/usr/bin/env python3
"""A second, independent listen of every take with a larger speech model, to find wrong cuts and wrong words. Writes work/second_listen.json.
usage: second_listen.py [--threads N] [--blocks N] [--no-alone] [take id...]      (default: everything that is not done yet)
       second_listen.py --control      (24 takes with a deliberately wrong cut: how many does this method notice?)
The sound of each take is read exactly from in to out. The model costs the same for 2 s as for 28 s, so several takes share one block of at
most 28 s with 1.2 s of silence between them, and the words are split again by time. Takes of the same section never share a block: whisper
drops or loops repeated sentences. A take that disagrees with its text is heard again alone.
It saves after every block and can be stopped and started again at any time. Only takes that are new or whose cut changed are heard again.
second_report.py shows what disagrees."""
import argparse, os, re, sys, time
import numpy as np
from common import SR, cfg, path, read, write
from compare_text import compare
from media import sound
from transcribe import level, prompt

OUT, CONTROL = 'work/second_listen.json', 'work/second_listen_control.json'
LEAD, GAP, MAX = .3, 1.2, 28.
CFG = cfg()


def key(t):
    return f"{t['id']} {t['source']} {t['in']:.3f} {t['out']:.3f}"


def window(t):
    s = t.get('sound') or t
    return [s['source'], round(s['in'], 3), round(s['out'], 3)]


def heard(S, t):
    """the entry of a take, if it was made for the cut it has now"""
    r = S['takes'].get(key(t))
    return r if r and r['sound'] == window(t) else None


def take_sound(t):
    x = level(sound(*window(t))).copy(); f = min(80, len(x) // 2)      # 5 ms of fade, so that the cut itself makes no click
    if f:
        x[:f] *= np.linspace(0, 1, f); x[-f:] *= np.linspace(1, 0, f)
    return x


def pack(todo):
    """the first take that is not done, then the longest that still fit, every one from another section"""
    B = [todo[0]]; full = 2 * LEAD + todo[0]['out'] - todo[0]['in']
    for t in sorted(todo[1:], key=lambda t: t['in'] - t['out']):
        n = GAP + t['out'] - t['in']
        if full + n <= MAX and t['section'] not in {b['section'] for b in B}:
            B.append(t); full += n
    return B


def listen(M, B):
    """one pass of the model over the takes in B -> words of each take on its own clock, and words that belong to none"""
    x = [np.zeros(int(LEAD * SR), np.float32)]; at = LEAD; slot = []
    for t in B:
        y = take_sound(t); slot.append((at, at + len(y) / SR)); x += [y, np.zeros(int(GAP * SR), np.float32)]; at += len(y) / SR + int(GAP * SR) / SR
    x = np.concatenate(x)[:int((slot[-1][1] + LEAD) * SR)]
    segs, _ = M.transcribe(x, language=CFG['language'], beam_size=5, word_timestamps=True, vad_filter=False, batch_size=1, without_timestamps=False,
                           clip_timestamps=[dict(start=0, end=len(x) / SR)], initial_prompt=prompt(CFG, restarts=False))
    out, stray = [[] for _ in B], []
    for w in [w for s in segs for w in s.words or [] if w.word.strip()]:
        ov = [min(w.end, b) - max(w.start, a) for a, b in slot]; k = int(np.argmax(ov))
        q = [w.word.strip(), round(float(w.start - slot[k][0]), 2), round(float(w.end - slot[k][0]), 2), round(float(w.probability), 2)]
        (out[k] if ov[k] > -GAP / 2 else stray).append(q)      # a word stretched into the silence belongs to the take it touches
    return out, stray


def model(threads):
    while os.path.exists('/proc/meminfo'):      # Linux: don't push other programs out of the memory
        with open('/proc/meminfo') as h:
            free = int(re.search(r'MemAvailable:\s+(\d+)', h.read())[1]) // 1024
        if free >= 1900:
            break
        print(f'only {free} MB of memory free, waiting', flush=True); time.sleep(20)
    from faster_whisper import BatchedInferencePipeline, WhisperModel
    return BatchedInferencePipeline(WhisperModel(CFG['models']['second'], device='cpu', compute_type='int8', cpu_threads=threads, num_workers=1))


def spoil(t, words, how):
    """a take with a wrong cut. words: all words of its recording"""
    W = t['words']; s, a, b = window(t); end = t['out']; foreign = None
    after = next((w for w in words if end + .05 < (w[1] + w[2]) / 2 and w[2] < end + 6), None)
    if how == 'a foreign word at the end' and not after:
        how = 'last word gone'
    if how == 'half of the last word gone':
        b = a + (W[-1][1] + W[-1][2]) / 2
    elif how == 'half of the first word gone':
        a += (W[0][1] + W[0][2]) / 2
    elif how == 'last word gone':
        b = a + W[-2][2]
    else:
        b += after[2] - end; foreign = after[0]
    return dict(t, sound=dict(source=s, **{'in': a, 'out': b}), out=t['in'] + b - a, how=how, foreign=foreign)


def control(M):
    """how much does this method notice? The same listen on takes with a deliberately wrong cut"""
    J = read('takes.json'); T = [t for t in J['takes'] if t['kind'] == 'take' and len(t['words']) > 4 and 'camera-sound' not in t['flags']]
    ways = 'half of the last word gone', 'half of the first word gone', 'last word gone', 'a foreign word at the end'; res = []
    todo = [spoil(t, J['sources'][t['source']]['words'], ways[i % 4]) for i, t in enumerate(T[::max(1, len(T) // 24)][:24])]
    todo = [t for t in todo if t['out'] - t['in'] < 20]
    while todo:
        B = pack(todo); todo = [t for t in todo if t['id'] not in {b['id'] for b in B}]
        for t, ws in zip(B, listen(M, B)[0]):
            text = ' '.join(w[0] for w in ws); side = 'start' if 'first' in t['how'] else 'end'
            sizes = [d[3] for d in compare(t['text'], text)['differ'] if d[0] == side]
            res.append(dict(id=t['id'], how=t['how'], foreign=t['foreign'], text=t['text'], heard=text,
                            noticed='yes' if 'big' in sizes else 'as a small difference' if sizes else 'no'))
    write(CONTROL, res); n = [r['noticed'] for r in res]
    print(f"control: {n.count('yes')} of {len(n)} deliberately wrong cuts noticed, {n.count('as a small difference')} more as a small difference")


def lock():
    """two of these at once would overwrite each other's results. Windows has no such lock, there it is up to you"""
    try:
        import fcntl
    except ImportError:
        return None
    h = open(path('work', 'second_listen.lock'), 'w')
    try:
        fcntl.flock(h, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        sys.exit('second_listen.py is already running')
    return h


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); ap.add_argument('ids', nargs='*')
    ap.add_argument('--threads', type=int, default=CFG['threads']); ap.add_argument('--blocks', type=int, default=10**6)
    ap.add_argument('--no-alone', action='store_true'); ap.add_argument('--control', action='store_true')
    o = ap.parse_args(); held = lock(); M = None; n = 0      # held: the lock lasts as long as the open file
    if o.control:
        return control(model(o.threads))
    S = read(OUT, dict(about='second listen of the takes, see pipeline/second_listen.py', takes={}))
    while n < o.blocks:
        # takes.json is read again before every block, because it may be built again in the meantime
        T = [t for t in read('takes.json')['takes'] if t['kind'] != 'broll' and (not o.ids or t['id'] in o.ids)]
        todo = sorted([t for t in T if not heard(S, t)], key=lambda t: t['kind'] != 'take'); how = 'block'
        if not todo and not o.no_alone:
            todo = [t for t in T if len(heard(S, t)['heard']) < 2 and compare(t['text'], heard(S, t)['heard'][0]['text'])['big']]; how = 'alone'
        if not todo:
            break
        B = pack(todo) if how == 'block' else todo[:1]; M = M or model(o.threads)
        t0 = time.time(); H, stray = listen(M, B); took = time.time() - t0; n += 1; bad = []
        for t, ws in zip(B, H):
            text = ' '.join(w[0] for w in ws); c = compare(t['text'], text)
            r = heard(S, t) or dict(id=t['id'], source=t['source'], **{'in': t['in'], 'out': t['out']}, sound=window(t), heard=[])
            r['heard'].append(dict(how=how, text=text, words=ws, similarity=c['similarity'], agrees=not c['big'])); S['takes'][key(t)] = r
            if c['big']:
                bad.append(t['id'])
        write(OUT, S)
        print(f"{how} {n}: {len(B)} takes, {sum(t['out'] - t['in'] for t in B):.0f} s, took {took:.0f} s; disagree: {' '.join(bad) or 'none'}"
              + (f"; words outside: {' '.join(w[0] for w in stray)}" if stray else '') + f'; {len(todo) - len(B)} left in this round', flush=True)
    print('second listen done' if n < o.blocks else 'stopped after the given number of blocks')


if __name__ == '__main__':
    main()
