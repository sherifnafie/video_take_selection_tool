#!/usr/bin/env python3
"""Is every word of a sorted recording in exactly one item, and are the sections and lines known?
usage: check_find.py OUT ID [FROM TO]     e.g. check_find.py out A03, reads work/find/out/A03.json
With FROM and TO only this range of words is checked, in work/find/OUT/ID_FROM.json: long recordings can be split between agents."""
import sys
from common import read
from dump import load


def main():
    if len(sys.argv) not in (3, 5):
        sys.exit(__doc__)
    out, sid = sys.argv[1:3]; a, b = map(int, sys.argv[3:]) if sys.argv[3:] else (0, len(load(sid)['words']) - 1)
    f = f'work/find/{out}/{sid}_{a}.json' if sys.argv[3:] else f'work/find/{out}/{sid}.json'; I = read(f)
    if I is None:
        sys.exit(f'{f} is not there')
    S = {s['id']: {l['id'] for l in s['lines']} for s in read('script.json')['sections']}; at = a; bad = []
    for k, i in enumerate(I['items']):
        x, y = i['words']; sec = i.get('section')
        if x != at:
            bad.append(f'item {k}: starts at word {x}, expected {at}')
        if y < x:
            bad.append(f'item {k}: ends before it starts')
        at = y + 1
        if i['kind'] not in ('take', 'falsestart', 'ignored'):
            bad.append(f"item {k}: kind {i['kind']}")
        elif i['kind'] == 'ignored':
            if not i.get('reason'):
                bad.append(f'item {k}: ignored without a reason')
        elif sec not in S and sec != 'misc':
            bad.append(f'item {k}: unknown section {sec}')
        elif sec in S and not set(i.get('lines', [])) <= S[sec]:
            bad.append(f"item {k}: lines {i['lines']} are not in section {sec}")
        if i['kind'] == 'take' and i.get('complete') not in ('yes', 'maybe'):
            bad.append(f'item {k}: complete must be yes or maybe')
    if at != b + 1:
        bad.append(f'last item ends at {at - 1}, expected {b}')
    print('\n'.join(bad) or 'OK'); sys.exit(bool(bad))


if __name__ == '__main__':
    main()
