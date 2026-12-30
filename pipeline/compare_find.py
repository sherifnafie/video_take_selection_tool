#!/usr/bin/env python3
"""Where do the first round of sorting (work/find/out) and the blind second round (work/find/check) differ?
usage: compare_find.py [id...]     Decide these cases and write them into work/find/decided.json, then run merge_find.py."""
import sys
from dump import items, load


def key(i):
    """what counts when two items are compared"""
    return i['words'], i['kind'], i.get('section') if i['kind'] != 'ignored' else None, i.get('complete') if i['kind'] == 'take' else None


def show(L, other):
    """the items of L that the other round does not have"""
    out = []
    for i in L:
        if key(i) not in map(key, other):
            why = i.get('remark') or i.get('reason')
            out.append(f"{i['words'][0]}-{i['words'][1]} {i['kind']} {i.get('section') or ''}{'?' if i.get('complete') == 'maybe' else ''}"
                       + (f' ({why})' if why else ''))
    return '; '.join(out)


def main():
    A, B = items('out'), items('check'); same = n = 0
    for s in A:
        if s not in B or (sys.argv[1:] and s not in sys.argv[1:]):
            continue
        W = load(s)['words']; a, b = [sorted(X[s], key=lambda i: i['words']) for X in (A, B)]
        n += len(a); same += sum(key(i) in map(key, b) for i in a)
        cuts = sorted({i['words'][0] for i in a if i['words'] in [j['words'] for j in b]} | {0})
        for c, d in zip(cuts, cuts[1:] + [len(W)]):      # stretches between borders that both have
            x, y = [[i for i in X if c <= i['words'][0] < d] for X in (a, b)]
            if list(map(key, x)) != list(map(key, y)):
                print(f'\n{s} words {c}-{d - 1} at {W[c][1]:.1f} s:', ' '.join(w[0] for w in W[c:d])[:420])
                print('   first:', show(x, y)); print('   blind:', show(y, x))
    print(f'\n{same} of {n} items identical')
    if one := sorted(set(A) ^ set(B)):
        print('sorted only once:', ' '.join(one))


if __name__ == '__main__':
    main()
