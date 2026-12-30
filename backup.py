#!/usr/bin/env python3
"""Full backup of the work on one film. Never deletes or replaces an older backup.

usage: python3 backup.py [--project FOLDER] [--to FOLDER]

Goes to <backup_dir>/<name of the project folder>/ (backup_dir is in project.json, null switches backups off):
  full/takes_<date>_<time>.zip   choices, takes, texts, corrections, settings: everything except recordings, previews and other big files
  voice/                         the sound recordings, each copied once
  choices/                       not from here: the app copies the choices there with every click
Camera clips are not in the backup, they are too big. Keep the card or copy originals/camera yourself.

To restore: stop the app, unpack the newest zip into the project folder, put choices/decisions_latest.json there as decisions.json,
copy voice/ to originals/audio/, start the app.
"""
import argparse
import hashlib
import os
import shutil
import sys
import time
import zipfile

sys.dont_write_bytecode = True
TOOL = os.path.dirname(os.path.abspath(__file__))
if os.path.join(TOOL, 'pipeline') not in sys.path:
    sys.path.insert(0, os.path.join(TOOL, 'pipeline'))

LEAVE_OUT = {'originals', 'previews', os.path.join('work', 'audio16'), os.path.join('work', 'audio48'), os.path.join('work', 'sheets')}
MEDIA = ('.mp4', '.mov', '.mxf', '.mkv', '.wav', '.m4a', '.mp3', '.flac', '.aac', '.jpg', '.png', '.tmp', '.part', '.pyc')


def project_id():
    """a short id made from the path of the project folder"""
    import common
    return hashlib.sha256(os.path.normcase(os.path.realpath(common.PROJECT)).encode()).hexdigest()[:10]


def folder(base=None):
    """The backup folder of this project, or None if backups are switched off.
    project.txt in it says which project it belongs to. If another project of the same name is already there,
    this one gets its own folder with its id at the end, so that they never overwrite each other."""
    import common
    base = base or common.cfg()['backup_dir']
    if not base:
        return None
    out = os.path.join(common.PROJECT, os.path.expanduser(base), os.path.basename(common.PROJECT))
    owner = os.path.join(out, 'project.txt')
    if os.path.exists(owner):
        with open(owner, encoding='utf-8') as f:
            other = f.read().strip()
        if other != common.PROJECT and os.path.isdir(other):
            out += '-' + project_id()
            owner = os.path.join(out, 'project.txt')
    if not os.path.exists(owner):
        os.makedirs(out, exist_ok=True)
        with open(owner, 'w', encoding='utf-8') as f:
            f.write(common.PROJECT + '\n')
    return out


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def files_of(project, skip):
    """everything that was worked on, as paths inside the project folder. skip: the backup folder, it may be in there too"""
    for here, dirs, files in os.walk(project):
        rel = os.path.relpath(here, project)
        rel = '' if rel == '.' else rel
        dirs[:] = sorted(d for d in dirs if os.path.join(rel, d) not in LEAVE_OUT and d != '__pycache__'
                         and os.path.realpath(os.path.join(here, d)) != os.path.realpath(skip))
        for name in sorted(files):
            if not name.lower().endswith(MEDIA):
                yield os.path.join(rel, name)


def pack(project, target, skip):
    """write the zip, read all of it again, and only then give it its name"""
    names = list(files_of(project, skip))
    part = target + '.part'
    with zipfile.ZipFile(part, 'w', zipfile.ZIP_DEFLATED, strict_timestamps=False) as z:
        for name in names:
            z.write(os.path.join(project, name), name)
    with zipfile.ZipFile(part) as z:
        bad = z.testzip()
        if bad or len(z.namelist()) != len(names):
            sys.exit(f'The backup could not be read back ({bad or "files are missing"}). It is still there as {part}')
    os.replace(part, target)
    return len(names)


def copy_voice(source, target):
    """copy every sound recording that is not in the backup yet, and compare it with the original"""
    new = there = 0
    for here, _, files in os.walk(source):
        for name in sorted(files):
            a = os.path.join(here, name)
            b = os.path.join(target, os.path.relpath(a, source))
            if os.path.exists(b) and os.path.getsize(b) != os.path.getsize(a):
                # another recording with the same name: keep both
                stem, end = os.path.splitext(b)
                b = f'{stem}_{sha(a)[:8]}{end}'
            if os.path.exists(b):
                there += 1
                continue
            os.makedirs(os.path.dirname(b), exist_ok=True)
            shutil.copy2(a, b + '.part')
            if sha(a) != sha(b + '.part'):
                sys.exit(f'{name} was not copied correctly. Is the backup drive all right?')
            os.replace(b + '.part', b)
            new += 1
    return new, there


def main():
    p = argparse.ArgumentParser(description='Full backup of the work on one film.')
    p.add_argument('--project', help='the project folder (default: project/ in this repo)')
    p.add_argument('--to', help='another backup folder than the one in project.json')
    args = p.parse_args()
    if args.project:
        os.environ['TAKES_PROJECT'] = args.project
    import common

    if not os.path.isdir(common.PROJECT):
        sys.exit(f'There is no project folder at {common.PROJECT}')
    try:
        out = folder(args.to and os.path.abspath(os.path.expanduser(args.to)))
    except ValueError as e:
        sys.exit(f'project.json cannot be read: {e}')
    if not out:
        sys.exit('Backups are switched off for this project ("backup_dir" is null in project.json). --to FOLDER makes one anyway.')

    os.makedirs(os.path.join(out, 'full'), exist_ok=True)
    stamp = time.strftime('%Y-%m-%d_%H%M%S')
    target = os.path.join(out, 'full', f'takes_{stamp}.zip')
    count = pack(common.PROJECT, target, out)
    new, there = copy_voice(common.path('originals', 'audio'), os.path.join(out, 'voice'))
    print(f'{target}: {count} files, {os.path.getsize(target) / 1e6:.1f} MB, read back and fine')
    print(f'{os.path.join(out, "voice")}: {new} sound recordings copied, {there} were already there')


if __name__ == '__main__':
    main()
