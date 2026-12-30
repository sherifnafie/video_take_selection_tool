#!/usr/bin/env python3
"""Run the steps that need no judgement, one after the other, with low priority. Stops at the first step that fails.
usage: run.py check                    is everything there: programs, packages, project.json, script.json?
       run.py prepare [--batch N]      new recordings -> ids, sound, matching, transcripts, previews. Then sort (docs/sorting_brief.md)
       run.py finish                   sorted recordings -> takes.json, final.json, and two checks
       run.py listen                   second listen of all takes with a larger model, and the report
Everything that is done already is skipped, so it can be stopped and started again at any time."""
import argparse, importlib.util, json, os, re, shutil, subprocess, sys, time
from common import DEFAULTS, PROJECT, cfg, path

STEPS = dict(
    prepare=['ids.py', 'audio.py', 'sync.py', 'sync2.py', 'transcribe.py', 'dump.py', 'previews.py'],
    finish=['merge_find.py', 'build.py', 'check_coverage.py', 'check_cuts.py'],
    listen=['second_listen.py', 'second_report.py'])
PACKAGES = 'numpy', 'scipy', 'faster_whisper', 'pyloudnorm'


def load(name, bad):
    try:
        with open(path(name), encoding='utf-8') as h:
            d = json.load(h)
        if isinstance(d, dict):
            return d
        bad.append(f'{name} must be one object in curly brackets')
    except FileNotFoundError:
        bad.append(f'{name} is not in {PROJECT}, start from examples/{name.replace(".json", ".example.json")}')
    except ValueError as e:
        bad.append(f'{name} is not valid json: {e}')


def check_script(S, bad):
    seen, lines = set(), set()
    for n, s in enumerate(S):
        i, L = s.get('id'), s.get('lines') or []; name = f'script.json, section {i or n + 1}'
        if not isinstance(i, str) or not re.fullmatch('[A-Za-z0-9]+', i):
            bad.append(f'{name}: the id must be letters and digits'); continue
        if i in ('misc', 'broll'):
            bad.append(f'{name}: this id is taken by the tool')
        if i in seen:
            bad.append(f'{name}: there are two of them')
        if not L or L[0].get('id') != i:
            bad.append(f'{name}: its first line must have the same id')
        if twice := [l['id'] for l in L if l.get('id') in lines]:
            bad.append(f"{name}: line {', '.join(twice)} is also in another section")
        if any(not l.get('id') or not l.get('t') for l in L):
            bad.append(f'{name}: every line needs "id" and "t"')
        seen.add(i); lines |= {l.get('id') for l in L}


def check():
    bad = [f'{p} is not installed' for p in ('ffmpeg', 'ffprobe') if not shutil.which(p)]
    if missing := [p for p in PACKAGES if not importlib.util.find_spec(p)]:
        bad.append(f"Python packages missing: {', '.join(missing)} (pip install -r requirements.txt)")
    P, S = load('project.json', bad), load('script.json', bad)
    if P is not None:
        for k, v in P.items():
            if DEFAULTS.get(k) is not None and not isinstance(v, type(DEFAULTS[k])):
                bad.append(f'project.json: "{k}" must be like {json.dumps(DEFAULTS[k])}')
        if P.get('speakers') == []:
            bad.append('project.json: "speakers" is empty')
        if P.get('lut') and not os.path.exists(path(os.path.expanduser(P['lut']))):
            bad.append(f"project.json: the colour table {P['lut']} is not there")
    if S is not None:
        check_script(S.get('sections') or [], bad)
        if not S.get('sections'):
            bad.append('script.json has no sections')
    print('\n'.join(bad) if bad else f"OK: {PROJECT}, {len(S['sections'])} sections, language {cfg()['language']}", flush=True)
    return not bad


def run(steps, extra):
    env = dict(os.environ, PYTHONUNBUFFERED='1', PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1', TAKES_PROJECT=PROJECT)
    nice = ['nice', '-n', '15'] if shutil.which('nice') else []; low = getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0)      # Windows
    for n, s in enumerate(steps):
        print(f'\n== {n + 1}/{len(steps)} {s}', flush=True); t = time.time()
        step = [*nice, sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), s), *extra.get(s, [])]
        if code := subprocess.run(step, env=env, creationflags=low).returncode:
            sys.exit(f'\n{s} stopped with an error (code {code}). What is done stays done: fix it and run the same command again.')
        print(f'   {time.time() - t:.0f} s', flush=True)
    print('\nall steps done')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('what', choices=['check', *STEPS]); ap.add_argument('--batch', type=int); o = ap.parse_args()
    if not check():
        sys.exit(1)
    if o.what != 'check':
        run(STEPS[o.what], {'ids.py': ['--batch', str(o.batch)] if o.batch else []})


if __name__ == '__main__':
    main()
