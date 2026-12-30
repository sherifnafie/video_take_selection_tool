#!/usr/bin/env python3
"""First round of sorting + the decisions where the blind round differed (work/find/decided.json) -> work/find/final/<id>.json
usage: merge_find.py
A decided list replaces all items between its first and its last word, so its borders must be borders of the first round too."""
import glob, os, sys
from common import path, read, write
from dump import items


def main():
    D = read('work/find/decided.json', {}); A = items('out')
    for s, I in A.items():
        for d in D.get(s, []):
            a, b = d[0]['words'][0], d[-1]['words'][1]; hit = [k for k, i in enumerate(I) if i['words'][0] <= b and i['words'][1] >= a]
            if not hit or I[hit[0]]['words'][0] != a or I[hit[-1]]['words'][1] != b:
                sys.exit(f'decided.json, {s}: words {a}-{b} do not begin and end where items of the first round begin and end. Extend the list')
            I[hit[0]:hit[-1] + 1] = d
        write(f'work/find/final/{s}.json', dict(items=I), 0)
    print(len(A), 'recordings merged')
    if missing := sorted({os.path.basename(f)[:-4] for f in glob.glob(path('work', 'find', 'in', '*.txt'))} - set(A)):
        print('NOT SORTED YET:', ' '.join(missing))


if __name__ == '__main__':
    main()
