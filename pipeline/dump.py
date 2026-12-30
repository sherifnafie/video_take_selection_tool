#!/usr/bin/env python3
"""Numbered transcripts for the sorting agents: work/find/in/<id>.txt, and the script for them: work/find/SECTIONS.md.
usage: dump.py [id...]     (default: every recording that has a transcript)
Every word has a number, ? = the model was unsure, <0.4s> = short pause. A second transcript stands below where there is one (tx_second)."""
import glob, os, re, sys
from common import path, read
from ids import clips, mics


def load(sid, which='tx_first'):
    return read(f'work/{which}/{sid}.json')


def clean(ws):
    """without loops like ____ or vvvv"""
    return [['[unclear]' if len(w[0]) > 24 and len(set(w[0].lower())) <= 3 else w[0], *w[1:]] for w in ws]


def items(folder):
    """what the agents found in work/find/<folder>: {id: [item, ...]}. A long recording can be split: A01_0.json, A01_250.json"""
    out = {}
    for f in sorted(glob.glob(path('work', 'find', folder, '*.json')), key=lambda f: [int(n) for n in re.findall(r'\d+', os.path.basename(f))]):
        out.setdefault(re.split(r'[._]', os.path.basename(f))[0], []).extend(read(f)['items'])
    return out


def text(sid, file):
    d, other = load(sid), load(sid, 'tx_second'); chunks = d['chunks']; groups = [[] for _ in chunks]; last = 0
    s = [f"### {sid}  {file}  {d['dur']:.1f} s"]
    for i, w in enumerate(clean(d['words'])):
        m = (w[1] + w[2]) / 2
        near = min(range(len(chunks)), key=lambda j: max(0, chunks[j][0] - m, m - chunks[j][1])); groups[near].append((i, w))
    for (a, b), g in zip(chunks, groups):
        if a - last > .05:
            s.append(f'   (pause {a - last:.1f} s)')
        last = b; line = []; prev = None
        for i, w in g:
            if prev is not None and w[1] - prev > .25:
                line.append(f'<{w[1] - prev:.1f}s>')
            line.append(f"{i}:{w[0]}" + ('?' if w[3] < .35 else '')); prev = w[2]
        s.append(f'[{a:.1f}-{b:.1f}] ' + (' '.join(line) or '(speech or noise without words)'))
        if other:
            s.append('      other: ' + ' '.join(w[0] for w in clean(other['words']) if a - .1 <= (w[1] + w[2]) / 2 <= b + .1))
    s.append(f"   (pause {d['dur'] - last:.1f} s to the end)   words 0 to {len(d['words']) - 1}")
    return '\n'.join(s) + '\n'


def sections(S):
    out = ['# Sections in film order']; scene = None
    for s in S:
        if s.get('scene') != scene:
            scene = s.get('scene'); out += ['', f'## {scene}']
        old = ' '.join(l['old'] for l in s['lines'] if l.get('old'))
        out.append(f"**{s['id']}** (lines {', '.join(l['id'] for l in s['lines'])}): {' '.join(l['t'] for l in s['lines'])}")
        if old:
            out.append(f'   older wording: {old}')
    return '\n'.join(out + ['', '**misc**: sounds like a finished line, fits nowhere', ''])


def main():
    os.makedirs(path('work', 'find', 'in'), exist_ok=True); D = {**mics(), **clips()}; done, empty = [], []
    for i in sys.argv[1:] or [i for i in D if load(i)]:
        if not load(i)['words']:
            empty.append(i); continue
        with open(path('work', 'find', 'in', i + '.txt'), 'w', encoding='utf-8') as h:
            h.write(text(i, D[i]['file']))
        done.append(i)
    with open(path('work', 'find', 'SECTIONS.md'), 'w', encoding='utf-8') as h:
        h.write(sections(read('script.json')['sections']))
    print(f'{len(done)} transcripts in work/find/in:', ' '.join(done))
    if empty:
        print('no words, nothing to sort:', ' '.join(empty))


if __name__ == '__main__':
    main()
