#!/usr/bin/env python3
"""takes.json (pipeline) + decisions.json (the person) -> final.json: for every section the ranked takes with exact in/out in the ORIGINAL files.
usage: python3 pipeline/resolve.py   (the app also does this after every change)"""
import json, os, sys, time


def load(root):
    with open(f'{root}/takes.json', encoding='utf-8') as h:
        t = json.load(h)
    p = f'{root}/decisions.json'; d = {}
    if os.path.exists(p):
        with open(p, encoding='utf-8') as h:
            d = json.load(h)
    return t, {k: d.get(k, {}) for k in ('takes', 'sections', 'made')}


def windows(src, sid, a, b):
    """picture and sound windows in seconds of the original files; a, b = in, out on the clock of source sid"""
    s = src[sid]
    f = lambda i, x, y: dict(source=i, file=src[i]['file'], **{'in': round(x, 3), 'out': round(y, 3)})
    if s['kind'] == 'sound':
        return None, f(sid, a, b), None
    pic = f(sid, a, b)
    for y in s.get('sync') or []:      # every mic recording that ran during this clip; the take must lie fully inside one
        if y['from'] - .05 <= a and b <= y['to'] + .05:
            m = src[y['mic']]
            return pic, f(y['mic'], max(0, a + y['offset']), min(m['dur'], b + y['offset'])), y
    return pic, f(sid, a, b), None


def merged(t, d):
    """every take with the person's choices applied"""
    out = {}
    for x in t['takes'] + list(d['made'].values()):
        e = d['takes'].get(x['id'], {}); s = t['sources'][x['source']]
        a, b = e.get('in', x['in']), e.get('out', x['out'])
        pic, snd, sync = windows(t['sources'], x['source'], a, b); m = t['sources'][snd['source']]
        ws = [w for w in s.get('words', []) if a - .05 <= (w[1] + w[2]) / 2 <= b + .05]
        out[x['id']] = dict(
            id=x['id'], section=e.get('section', x['section']), kind=e.get('kind', x.get('kind', 'take')), lines=x.get('lines', []),
            status=e.get('status', 'open'), rank=e.get('rank'), use='voice only' if (e.get('voiceOnly') or not pic) else 'picture and sound',
            adjusted='in' in e or 'out' in e, note=e.get('note', ''), speaker=x.get('speaker'), batch=x.get('batch') or s.get('batch', 1),
            complete=x.get('complete'), flags=x.get('flags', []), remark=x.get('remark', ''), length=round(b - a, 3), picture=pic, sound=snd,
            sound_from=(m.get('mic') or 'mic') if m['kind'] == 'sound' else 'camera', sync=sync, text=' '.join(w[0] for w in ws))
    return out


def write(root):
    t, d = load(root); M = merged(t, d); S = []
    for s in t['sections']:
        here = [m for m in M.values() if m['section'] == s['id'] and m['kind'] == 'take']
        r = sorted([m for m in here if m['status'] == 'open' and m['rank']], key=lambda m: m['rank'])
        u = [m for m in here if m['status'] == 'open' and not m['rank']]; e = d['sections'].get(s['id'], {})
        state = ('retake' if e.get('retake') else 'chosen' if r else 'not ranked yet' if u
                 else 'all in trash' if any(m['status'] == 'trash' for m in here) else 'nothing recorded')
        S.append(dict(id=s['id'], scene=s['scene'], in_script=not s.get('extra'), lines=[l['id'] for l in s['lines']], state=state,
                      retake=bool(e.get('retake')), note=e.get('note', ''), best=r[0]['id'] if r else None, ranked=r, not_ranked=u,
                      trash=[m['id'] for m in here if m['status'] == 'trash']))
    top = {s['best']: M[s['best']] for s in S if s['best']}
    for s in S:      # the best take of another section may already hold all lines of this one
        c = next((i for i, m in top.items() if m['section'] != s['id'] and s['lines'] and set(s['lines']) <= set(m['lines'])
                  and set(m['lines']) & set(next((q['lines'] for q in S if q['id'] == m['section']), []))), None)
        s['covered_by'] = c
        if c and s['state'] != 'retake':
            s['state'] = 'covered'
    out = dict(made=time.strftime('%Y-%m-%dT%H:%M:%S%z'), about='Made from takes.json and decisions.json, never edit by hand. in/out are seconds in the original files.',
               sections=S, other=[m for m in M.values() if m['kind'] != 'take' or m['section'] in ('misc', 'broll')])
    with open(f'{root}/final.json.tmp', 'w', encoding='utf-8') as h:
        json.dump(out, h, indent=1, ensure_ascii=False)
    os.replace(f'{root}/final.json.tmp', f'{root}/final.json')
    return out


if __name__ == '__main__':
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from common import PROJECT
    for s in write(PROJECT)['sections']:
        print(f"{s['id']:8} {s['state']:16} best={s['best']} ranked={len(s['ranked'])} open={len(s['not_ranked'])} trash={len(s['trash'])}")
