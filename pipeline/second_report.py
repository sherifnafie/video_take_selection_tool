#!/usr/bin/env python3
"""Where do the text of a take and the second listen (second_listen.py) really disagree? Changes nothing.
usage: second_report.py [take id...]      (with ids: both texts of these takes in any case)
A take is listed only if no hearing agrees with its text. "surely": heard the same way twice, in a block and alone."""
import sys
from common import read
from compare_text import compare
from second_listen import CONTROL, OUT, heard


def say(d):
    where, a, b = 'inside' if d[0] == 'middle' else d[0], d[1], d[2]
    return f'{where}: "{a}" heard as "{b}"' if a and b else f'{where}: "{a}" not heard' if a else f'{where}: "{b}" heard, not in the text'


def row(t, texts, differ, note=''):
    kind = '' if t['kind'] == 'take' else t['kind'] + '  '
    return '\n'.join([f"{t['id']:8}{t['source']:6}{t['in']:.2f}-{t['out']:.2f}  {kind}{'; '.join(map(say, differ))}{note}",
                      f"        text:  {t['text']}", *[f"        heard: {x or '(nothing)'}" for x in dict.fromkeys(texts)]])


def report(T, S):
    edge, word, unsure, small, once, wait = [], [], [], [], [], []
    for t in T:
        r = heard(S, t)
        if not r:
            wait.append(t['id']); continue
        texts = [h['text'] for h in r['heard']]; found = [compare(t['text'], x) for x in texts]; best = max(found, key=lambda c: c['similarity'])
        big = [[d for d in c['differ'] if d[3] == 'big'] for c in found]
        if all(big):
            same = [d for d in big[0] if len(big) > 1 and all(d[:3] in [e[:3] for e in b] for b in big[1:])]
            ds = same or [d for d in best['differ'] if d[3] == 'big'] or big[0]
            note = '  (surely)' if same else '  (heard differently each time)' if len(big) > 1 else '  (heard once so far)'
            L = unsure if len(big) > 1 and not same else edge if any(d[0] != 'middle' for d in ds) else word
            L.append(row(t, texts, ds, note))
        else:
            for L, ds in ((once, [d for b in big for d in b]), (small, best['differ'])):
                if ds := [d for d in ds if d[0] != 'middle']:
                    L.append(f"{t['id']} ({say(ds[0])})")
    for name, rows in (('START OR END DIFFERS', edge), ('ANOTHER WORD INSIDE', word), ('UNCLEAR SOUND', unsure)):
        print(f'== {name}: {len(rows)}', *rows, '', sep='\n')
    print(f'== Only a small word or a spelling at the start or end: {len(small)}', ', '.join(small), '', sep='\n')
    print(f'== Start or end differed in one hearing, right in the other: {len(once)}', ', '.join(once), '', sep='\n')
    print(f'{len(T) - len(wait)} of {len(T)} takes heard, {len(edge) + len(word) + len(unsure)} disagree'
          + (f"; {len(wait)} not heard yet: {' '.join(wait[:12])}{' ...' if len(wait) > 12 else ''}" if wait else ''))


def main():
    S, T = read(OUT, dict(takes={})), [t for t in read('takes.json')['takes'] if t['kind'] != 'broll']
    if sys.argv[1:]:
        for t in [t for t in T if t['id'] in sys.argv[1:]]:
            texts = [h['text'] for h in (heard(S, t) or dict(heard=[]))['heard']]
            print(row(t, texts, compare(t['text'], texts[-1])['differ'] if texts else [], '' if texts else 'not heard yet'))
        return
    report(T, S); C = read(CONTROL, [])
    for how in dict.fromkeys(r['how'] for r in C):
        n = [r['noticed'] for r in C if r['how'] == how]
        print(f"control, {how}: {n.count('yes')} of {len(n)} noticed, {n.count('as a small difference')} more as a small difference")


if __name__ == '__main__':
    main()
