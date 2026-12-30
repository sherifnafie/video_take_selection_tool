#!/usr/bin/env python3
"""Give short ids to new recordings: A01, A02 ... for originals/audio, C01, C02 ... for originals/camera, in the order they were recorded.
usage: ids.py [--batch N]
An id never changes. New files get the next numbers and the next batch number (or the one given with --batch).

"start" in work/audio_ids.json and work/camera_ids.json is the clock of the device in seconds. A clock that is wrong by hours is no problem as long
as it is wrong by the same amount for all recordings. Recorders don't agree on what they write down, so if the start times of one device are
odd, correct "start" there by hand. sync2.py says when the clocks don't fit together."""
import argparse, os, re, subprocess, sys
from datetime import datetime
from common import is_mic, path, read, write
from media import probe, stream

KINDS = {      # letter: (folder, id file, stream, file types)
    'A': ('originals/audio', 'work/audio_ids.json', 'audio',
          '.wav .m4a .mp3 .aac .flac .ogg .oga .opus .aif .aiff .caf .wma .amr .3gp .mka'.split()),
    'C': ('originals/camera', 'work/camera_ids.json', 'video',
          '.mp4 .mov .m4v .mxf .mkv .avi .mts .m2ts .mpg .mpeg .webm .wmv .3gp'.split())}


def mics():
    """all sound recordings: {"A01": {file, dur, start, batch, mic}}"""
    return read(KINDS['A'][1], {})


def clips():
    """all camera clips: {"C01": {file, dur, start, batch}}"""
    return read(KINDS['C'][1], {})


def original(sid):
    """full path of the original file of a recording"""
    return path(KINDS[sid[0]][0], (mics() if is_mic(sid) else clips())[sid]['file'])


def matches():
    """what sync2.py found: {"C01": [the mic recordings that ran during this clip]}. Weak matches don't count"""
    return {c: [s for s in L if s['confidence'] != 'weak'] for c, L in read('work/sync_final.json', {}).items()}


def seconds(time, day=''):
    """a time tag as seconds since 1970, or None. Wav recorders write only the time of day there, and the date apart"""
    for t in (time, re.sub(r'[:/]', '-', day) + 'T' + time) if time else ():
        try:
            s = datetime.fromisoformat(t.replace('Z', '+00:00')).timestamp()
            return s if s > 0 else None
        except (ValueError, OverflowError, OSError):
            pass


def start(f, info, dur, sound):
    """when the recording began, on the clock of the device"""
    end = os.stat(f).st_mtime      # a file is written to the end when the recording stops
    tags = {k.lower(): v for s in [*info['streams'], info['format']] for k, v in s.get('tags', {}).items()}
    t = seconds(tags.get('creation_time', ''), tags.get('date', ''))
    if t is not None:      # most devices write the start here, but Android phones the end
        return t - dur if 'com.android.version' in tags or (sound and abs(end - t) <= 3) else t
    xml = os.path.splitext(f)[0] + 'M01.XML'      # Sony cameras
    if os.path.exists(xml):
        with open(xml, encoding='utf-8', errors='replace') as h:
            m = re.search(r'CreationDate value="([^"]+)"', h.read())
        if m and (t := seconds(m[1])) is not None:
            return t
    return end - dur


def describe(folder, name, kind):
    f = path(folder, name)
    try:
        info = probe(f); s = stream(info, kind); dur = float(s.get('duration') or info['format']['duration'])
    except (subprocess.CalledProcessError, KeyError, AttributeError):
        sys.exit(f'{folder}/{name} cannot be read or has no {kind}. Move it out of this folder, then run this again.')
    return dict(file=name, dur=round(dur, 6), start=round(start(f, info, dur, kind == 'audio'), 3))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--batch', type=int); o = ap.parse_args()
    batch = o.batch or 1 + max([r.get('batch', 1) for r in [*mics().values(), *clips().values()]], default=0)
    for letter, (folder, idfile, kind, types) in KINDS.items():
        D = read(idfile, {}); known = {r['file'] for r in D.values()}
        names = [n for n in sorted(os.listdir(path(folder))) if not n.startswith('.')] if os.path.isdir(path(folder)) else []
        new = [describe(folder, n, kind) for n in names if os.path.splitext(n)[1].lower() in types and n not in known]
        other = [n for n in names if os.path.splitext(n)[1].lower() not in [*types, '.xml']]
        at = max([int(i[1:]) for i in D], default=0)
        for i, r in enumerate(sorted(new, key=lambda r: r['start'])):
            D[f'{letter}{at + 1 + i:02d}'] = dict(r, batch=batch)
        if new:
            write(idfile, D)
        print(f'{folder}: {len(D)} recordings, {sum(r["dur"] for r in D.values()) / 60:.1f} min, {len(new)} new'
              + (f' (batch {batch})' if new else ''))
        for i, r in list(D.items())[len(D) - len(new):]:
            print(f'  {i}  {datetime.fromtimestamp(r["start"]):%Y-%m-%d %H:%M:%S}  {r["dur"]:7.1f} s  {r["file"]}')
        if other:
            print('  not used, unknown file type:', ', '.join(other))


if __name__ == '__main__':
    main()
