#!/usr/bin/env python3
"""Make a small made-up project to try the app with. Needs only Python and ffmpeg, takes less than a minute.

usage: python3 demo/make_demo.py [FOLDER] [--again]        (default folder: demo/project)
then:  python3 start.py --project demo/project

Alex and Sam built a small wind turbine and film how it went. The pictures are drawn here, and the voices are beeps, one
for every syllable. All files have the form that docs/formats.md describes, so this is also an example of a finished
project. In a real project the pipeline makes takes.json, and only the app writes decisions.json.
"""
import argparse
import array
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
import wave

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'pipeline'))
import resolve  # noqa: E402

# ---------- the film ----------

SETTINGS = dict(title='The small wind turbine', demo=True, language='en', speakers=['Alex', 'Sam'], backup_dir=None, port=8141)


def line(id, t, cam, **more):
    return dict(id=id, t=t, cam=cam, **more)


def section(id, scene, cam, place, *lines, **more):
    return dict(id=id, scene=scene, cam=cam, place=place, optional=False, lines=list(lines), **more)


SECTIONS = [
    section('a1', 'Opening', True, 'On the roof',
            line('a1', 'This is a wind turbine that we built in a garage.', True, note='Look at the turbine first, then into the lens.',
                 old='This is a wind turbine that we built all by ourselves.'),
            line('a2', 'It is as tall as a door, and it runs our lights.', True)),
    section('b1', 'The blades', False, None, line('b1', 'We carved the blades out of an old fence post.', False)),
    section('b2', 'The blades', 'both', 'On the roof',
            line('b2', 'The first ones broke after nine minutes.', True, note='Hold up the broken blade.')),
    section('c1', 'The generator', True, 'At the workbench',
            line('c1', 'The magnets sit on this plate, and the coils stay still.', True)),
    section('c2', 'The generator', False, None, line('c2', 'That was the easy part.', False)),
    section('d1', 'The first windy night', False, None, line('d1', 'At two in the morning the lamp came on.', False)),
    section('x1', 'Not in the script', True, 'On the roof', line('x1', 'It sounds like a very calm bee.', True), extra=True),
]
SHOTS = [
    dict(id='s1', name='Blades from below', what='Stand under the turbine, sky behind it', state='some', label='filmed'),
    dict(id='s2', name='Lamp in the window', what='From outside, when it is dark', state='none', label='not filmed yet'),
]


def says(section, text, lines=None, kind='take', who='Alex', **more):
    """something that is said in a recording. kind 'ignored': left out, with a reason"""
    return dict(section=section, text=text, lines=[section] if lines is None else lines, kind=kind, speaker=who, **more)


# Sound recordings. clips: camera clips that ran at the same time, with the first and last thing that is said in them
MICS = {
    'A01': dict(batch=1, clock='10:04', mic='lavalier', clips={'C01': (0, 3, 'roof'), 'C02': (4, 5, 'bench')}, says=[
        says('a1', 'This is a wind', kind='falsestart', remark='starts again'),
        says('a1', 'This is a wind turbine that we built in a garage. It is as tall as a door, and it runs our lights.', ['a1', 'a2']),
        says('a1', 'This is a wind turbine that we built all by ourselves. It is as tall as a door and it runs our lights.', ['a1', 'a2'],
             flags=['wording']),
        says('misc', 'Is it still recording?', kind='ignored', who='Sam', reason='talk between takes'),
        says('c1', 'The magnets sit on this plate and the coils stay still.'),
        says('c1', 'The magnets sit on this plate, and the coils stay still. That was the easy part.', ['c1', 'c2'], flags=['both-lines']),
    ]),
    'A02': dict(batch=1, clock='11:20', mic='lavalier', says=[
        says('b1', 'We carved the blades out of an old fence post.'),
        says('b1', 'We carved, we carved the blades out of an old fence post.', flags=['stumble']),
        says('b1', 'We carved the', kind='falsestart', remark='laughs'),
        says('b1', 'We carved both blades out of one old fence post.', flags=['wording']),
        says('b1', 'We carved the blades out of an old', complete='maybe', flags=['maybe-incomplete'], remark='the last words are missing'),
        says('b2', 'The first ones broke after nine minutes.'),
        says('c2', 'That was the easy part.'),
        says('misc', 'If you want to build one, start with the tower.', [], remark='sounds like a finished line'),
    ]),
    'A03': dict(batch=1, clock='11:41', mic='phone', says=[
        says('b2', 'The first ones broke after nine minutes.', flags=['other-mic']),
        says('x1', 'It sounds like a very calm bee.', who='Sam', flags=['other-mic']),
    ]),
    'A04': dict(batch=2, clock='17:32', mic='lavalier', clips={'C05': (0, 2, 'roof')}, says=[
        says('a1', 'This is a wind turbine that we built in a garage. It is as tall as a door, and it runs our lights.', ['a1', 'a2']),
        says('a1', 'This is the wind turbine that we built in a garage. It is as tall as a door, and it runs all our lights.', ['a1', 'a2']),
        says('b2', 'The first ones broke after nine minutes.'),
    ]),
    'A05': dict(batch=2, clock='17:50', mic='lavalier', silent=True, says=[]),
    'A06': dict(batch=2, clock='17:58', mic='lavalier', says=[
        says('b1', 'We carved the blades out of an old fence post.'),
        says('b1', 'We carved the blades from an old fence post.', flags=['wording']),
    ]),
}
# Clips without a mic. shows: b-roll, (from, to, title, planned shot)
CLIPS_ALONE = {
    'C03': dict(batch=1, clock='10:31', scene='sky', dur=14, says=[],
                shows=[(.5, 6, 'Blades from below', 's1'), (7.5, 13.5, 'Turbine, slow', None)]),
    'C04': dict(batch=1, clock='10:47', scene='roof', says=[
        says('b2', 'The first ones broke after nine minutes.', flags=['camera-sound']),
        says('x1', 'It sounds like a very calm bee.', who='Sam', flags=['camera-sound']),
    ], shows=[]),
}
ORDER = ['A01', 'C01', 'C02', 'C03', 'C04', 'A02', 'A03', 'A04', 'C05', 'A05', 'A06']

# What the person did so far
DECISIONS = dict(
    takes={
        'a1-02': dict(rank=1), 'a1-03': dict(rank=2, note='the end is good'),
        'b1-01': dict(rank=1), 'b1-04': dict(rank=2), 'b1-02': dict(status='trash'),
        'c1-02': dict(rank=1), 'c1-01': dict(rank=2),
    },
    sections={'a1': dict(retake=True, note='A bit slower, and look at the turbine first')},
    made={},
)

# ---------- sound ----------

RATE = 24000
VOICES = {'Alex': 118, 'Sam': 186}  # pitch in Hz


def syllables(word):
    return max(1, len(re.findall(r'[aeiouy]+', re.sub(r'e$', '', word.lower()))))


def lay_out(lines, first=1.2, pause=1.9):
    """say one thing after the other -> all words [word, from, to, probability], where each thing begins and ends, the length"""
    words, spans, t = [], [], first
    luck = random.Random(4)
    for x in lines:
        begin = len(words)
        for w in x['text'].split():
            length = .07 + .15 * syllables(w)
            words.append([w, round(t, 2), round(t + length, 2), round(luck.uniform(.8, 1) if luck.random() > .05 else .3, 2)])
            t += length + (.34 if w[-1] in '.?' else .2 if w[-1] == ',' else .05)
        spans.append((begin, len(words) - 1))
        t += pause
    return words, spans, round(t - pause + 1.6, 2)


def one_wave(vowel):
    """one swing of the voice, a bit different for every vowel"""
    tones = {'a': (1, .7, .5, .3), 'e': (1, .3, .5, .4), 'i': (1, .1, .1, .5), 'o': (1, .8, .2, .05), 'u': (1, .3, .05, .02)}[vowel]
    y = [sum(a * math.sin(2 * math.pi * (k + 1) * i / 512) for k, a in enumerate(tones)) for i in range(512)]
    top = max(map(abs, y))
    return [v / top for v in y]


def speak(words, spans, lines, dur):
    """the voice of a recording: one beep per syllable, exactly where the words are"""
    waves = {v: one_wave(v) for v in 'aeiou'}
    y = array.array('f', bytes(4 * int(dur * RATE)))
    for (first, last), x in zip(spans, lines):
        pitch = VOICES[x['speaker']]
        for n, (word, begin, end, _) in enumerate(words[first:last + 1]):
            count = syllables(word)
            step = (end - begin) / count
            vowels = re.findall(r'[aeiou]', word.lower()) or ['e']
            for k in range(count):
                sound = waves[vowels[min(k, len(vowels) - 1)]]
                f = pitch * (1.12 - .25 * n / (last - first + 1) + (.1 if k == 0 else 0))  # goes down towards the end
                a, length = int((begin + k * step) * RATE), int(step * RATE * .92)
                for i in range(length):
                    y[a + i] = .5 * sound[int(i * f * 512 / RATE) & 511] * math.sin(math.pi * i / length) ** .6
    return y


def with_noise(y, voice, noise):
    """quieter, with wind in it: what a camera hears"""
    wind = random.Random(1)
    table = [wind.uniform(-noise, noise) for _ in range(RATE * 2 + 77)]
    return array.array('f', (voice * v + table[i % len(table)] for i, v in enumerate(y)))


def write_wav(y, file):
    with wave.open(file, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        data = array.array('h', (int(max(-1, min(1, v)) * 32767) for v in y))
        if sys.byteorder == 'big':
            data.byteswap()
        w.writeframes(data.tobytes())


def write_peaks(y, file):
    """the waveform of the app: one byte for every 1/100 s"""
    n = RATE // 100
    top = [max(map(abs, y[i:i + n])) for i in range(0, len(y), n)]
    full = sorted(top)[int(len(top) * .995)] or 1
    with open(file, 'wb') as f:
        f.write(bytes(int(min(1, v / full) ** .7 * 255) for v in top))


# ---------- pictures ----------

WIDTH, HEIGHT, FPS = 960, 540, 15
# 5 x 7 letters, one hex pair per row
LETTERS = {
    'A': '0E11111F111111', 'B': '1E11111E11111E', 'C': '0E11101010110E', 'D': '1E11111111111E', 'E': '1F10101E10101F', 'F': '1F10101E101010',
    'G': '0E11101713110F', 'H': '1111111F111111', 'I': '0E04040404040E', 'J': '0702020202120C', 'K': '11121418141211', 'L': '1010101010101F',
    'M': '111B1515111111', 'N': '11191513111111', 'O': '0E11111111110E', 'P': '1E11111E101010', 'Q': '0E11111115120D', 'R': '1E11111E141211',
    'S': '0F10100E01011E', 'T': '1F040404040404', 'U': '1111111111110E', 'V': '11111111110A04', 'W': '11111115151B11', 'X': '11110A040A1111',
    'Y': '11110A04040404', 'Z': '1F01020408101F', '0': '0E11131519110E', '1': '040C040404040E', '2': '0E11010204081F', '3': '1F02040201110E',
    '4': '02060A121F0202', '5': '1F101E0101110E', '6': '0608101E11110E', '7': '1F010204080808', '8': '0E11110E11110E', '9': '0E11110F01020C',
    '.': '00000000000C0C', ',': '000000000C0408', '?': '0E110102040004', ':': '000C0C000C0C00', '-': '0000001F000000', ' ': '00000000000000',
}


class Picture:
    def __init__(self, colour=(0, 0, 0), copy=None):
        self.data = bytearray(copy.data) if copy else bytearray(bytes(colour) * (WIDTH * HEIGHT))

    def row(self, y, x0, x1, colour):
        x0, x1 = max(0, int(x0)), min(WIDTH, int(x1))
        if 0 <= y < HEIGHT and x1 > x0:
            self.data[(y * WIDTH + x0) * 3:(y * WIDTH + x1) * 3] = bytes(colour) * (x1 - x0)

    def box(self, x, y, w, h, colour):
        for i in range(int(y), int(y + h)):
            self.row(i, x, x + w, colour)

    def disc(self, x, y, r, colour, squash=1.):
        for i in range(-int(r * squash), int(r * squash) + 1):
            half = math.sqrt(max(0, r * r - (i / squash) ** 2))
            self.row(int(y) + i, x - half, x + half, colour)

    def shape(self, points, colour):
        """filled, without dents"""
        for y in range(int(min(p[1] for p in points)), int(max(p[1] for p in points)) + 1):
            xs = [a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1])
                  for a, b in zip(points, points[1:] + points[:1]) if min(a[1], b[1]) <= y < max(a[1], b[1])]
            if xs:
                self.row(y, min(xs), max(xs) + 1, colour)

    def text(self, x, y, string, size, colour):
        for letter in string.upper():
            rows = bytes.fromhex(LETTERS.get(letter, LETTERS['-']))
            for r, bits in enumerate(rows):
                for c in range(5):
                    if bits >> (4 - c) & 1:
                        self.box(x + c * size, y + r * size, size, size, colour)
            x += 6 * size


def turbine(p, x, y, size, angle, bottom):
    p.shape([(x - size * .05, y), (x + size * .05, y), (x + size * .09, bottom), (x - size * .09, bottom)], (196, 202, 210))
    for k in range(3):
        a = angle + k * 2 * math.pi / 3
        dx, dy = math.cos(a), math.sin(a)
        p.shape([(x - dy * 4, y + dx * 4), (x + dx * size * .3 - dy * size * .09, y + dy * size * .3 + dx * size * .09),
                 (x + dx * size, y + dy * size), (x + dy * 4, y - dx * 4)], (240, 240, 236))
    p.disc(x, y, size * .08, (222, 112, 70))


def person(p, x, who, mouth):
    shirt, hair = {'Alex': ((52, 116, 124), (70, 48, 36)), 'Sam': ((196, 120, 52), (34, 32, 38))}[who]
    p.shape([(x - 74, 300), (x + 74, 300), (x + 104, HEIGHT), (x - 104, HEIGHT)], shirt)
    p.box(x - 20, 262, 40, 44, (206, 160, 130))
    p.disc(x, 200, 66, hair)
    p.disc(x, 214, 58, (226, 180, 148))
    for side in (-22, 22):
        p.disc(x + side, 206, 6, (40, 34, 34))
    p.disc(x, 244, 15, (120, 48, 48), .15 + .75 * mouth)


def background(scene):
    if scene == 'bench':
        p = Picture((74, 66, 60))
        for x in range(60, WIDTH, 150):
            p.box(x, 60, 90, 8, (52, 46, 42))
        p.box(0, 420, WIDTH, 26, (150, 108, 70))
        p.box(0, 446, WIDTH, 94, (112, 80, 52))
        return p
    p = Picture((122, 168, 204))
    if scene == 'roof':
        p.box(0, 430, WIDTH, 110, (134, 82, 70))
        for y in range(430, HEIGHT, 22):
            p.box(0, y, WIDTH, 3, (110, 64, 56))
    return p


def generator(p, x, y, angle):
    p.disc(x, y, 100, (120, 126, 134))
    for k in range(8):
        a = angle + k * math.pi / 4
        p.disc(x + 70 * math.cos(a), y + 70 * math.sin(a), 17, (222, 112, 70) if k % 2 else (90, 140, 210))
    p.disc(x, y, 22, (50, 52, 56))


def wrap(text, width):
    rows = ['']
    for w in text.split():
        if len(rows[-1]) + len(w) >= width:
            rows.append('')
        rows[-1] = (rows[-1] + ' ' + w).strip()
    return rows


def frames(clip, name):
    """all pictures of a clip: who speaks, what they say, and something that moves"""
    empty = background(clip['scene'])
    ready = {}  # the parts that stay the same while somebody says something
    for n in range(int(clip['dur'] * FPS)):
        t = n / FPS
        now = next((x for x in clip['takes'] if x['in'] <= t <= x['out']), None)
        key = now and now['in']
        if key not in ready:
            p = ready[key] = Picture(copy=empty)
            if now:
                rows = wrap(now['caption'], 50)
                p.box(0, HEIGHT - 26 - 30 * len(rows), WIDTH, 26 + 30 * len(rows), (24, 24, 26))
                for i, row in enumerate(rows):
                    p.text((WIDTH - 18 * len(row)) // 2, HEIGHT - 12 - 30 * (len(rows) - i), row, 3, (244, 244, 240))
        p = Picture(copy=empty)
        if clip['scene'] != 'bench':
            for i, y in enumerate((70, 120, 40)):
                p.disc((i * 370 + t * 14) % (WIDTH + 200) - 100, y, 60, (200, 220, 234), .35)
        if clip['scene'] == 'sky':
            turbine(p, 480 + 60 * math.sin(t / 3), 230, 210, t * 2.2, HEIGHT)
        elif clip['scene'] == 'roof':
            turbine(p, 690, 160, 130, t * 3, 430)
        else:
            generator(p, 690, 300, t * 1.2)
        if clip['scene'] != 'sky':
            i = int(t * RATE)
            loud = max(map(abs, clip['voice'][i:i + RATE // FPS]), default=0)
            speaker = next((x['speaker'] for x in clip['takes'] if t <= x['out'] + .8), 'Alex')
            person(p, 300 + 5 * math.sin(t * 1.3), speaker, min(1, loud * 2))
        if now:  # the caption lies on top
            top = (HEIGHT - 26 - 30 * len(wrap(now['caption'], 50))) * WIDTH * 3
            p.data[top:] = ready[key].data[top:]
        p.box(WIDTH - 216, 0, 216, 42, (24, 24, 26))
        p.text(WIDTH - 202, 11, f'{name} {int(t // 60)}:{t % 60:04.1f}', 3, (244, 244, 240))
        yield p.data


def ffmpeg(*args, **more):
    return subprocess.run(['ffmpeg', '-v', 'error', '-y', *map(str, args)], check=True, **more)


def video_encoder():
    """H.264, because every browser plays it"""
    have = subprocess.run(['ffmpeg', '-v', 'error', '-encoders'], stdout=subprocess.PIPE, check=True).stdout.decode()
    for name, options in (('libx264', ['-preset', 'veryfast', '-crf', 26]), ('libopenh264', []), ('h264_videotoolbox', []), ('h264_mf', [])):
        if f' {name} ' in have:
            return ['-c:v', name, *options]
    sys.exit('This ffmpeg cannot make H.264 video. Install the full version of ffmpeg.')


# ---------- the project ----------

def build(root):
    """make all files"""
    for d in ('originals/camera', 'originals/audio', 'previews', 'work', 'logs'):
        os.makedirs(os.path.join(root, d))

    def out(*p):
        return os.path.join(root, *p)

    def write_json(name, obj):
        with open(out(name), 'w', encoding='utf-8') as f:
            json.dump(obj, f, indent=1, ensure_ascii=False)

    write_json('project.json', SETTINGS)  # first, so that --again also works after a demo that was only made halfway
    encoder = video_encoder()
    sources, clips, takes, ignored = {}, {}, [], []

    def source(id, kind, r, dur, words, **more):
        folder, end = ('camera', 'mp4') if kind == 'camera' else ('audio', 'm4a')
        sources[id] = dict(kind=kind, file=f'originals/{folder}/{"clip" if kind == "camera" else "voice"}_{int(id[1:]):04d}.{end}', dur=round(dur, 3),
                           order=ORDER.index(id) + 1, clock=r['clock'], preview=f'previews/{id}.{end}', batch=r['batch'], words=words, **more)

    def add(x, id, begin, end, found_in):
        """put something that was said on the list of takes, or of what was left out"""
        a, b = round(max(0, begin - .25), 3), round(end + .35, 3)
        if x['kind'] == 'ignored':
            ignored.append({'source': id, 'in': a, 'out': b, 'text': x['text'], 'reason': x['reason']})
        else:
            takes.append({'section': x['section'], 'kind': x['kind'], 'lines': x['lines'], 'complete': x.get('complete', 'yes'), 'speaker': x['speaker'],
                          'source': id, 'in': a, 'out': b, 'flags': x.get('flags', []), 'remark': x.get('remark', ''), 'gain_db': 0, 'found_in': found_in})
        return {'in': a, 'out': b, 'caption': x['text'], 'speaker': x['speaker']}

    for id, r in MICS.items():
        words, spans, dur = lay_out(r['says']) if r['says'] else ([], [], 6.)
        voice = speak(words, spans, r['says'], dur)
        source(id, 'sound', r, dur, words, mic=r['mic'], clips=list(r.get('clips', {})), **({'silent': True} if r.get('silent') else {}))
        filmed = {}
        for c, (first, last, scene) in r.get('clips', {}).items():
            offset = round(words[spans[first][0]][1] - .9, 3)  # time in the sound recording = time in the clip + offset
            length = words[spans[last][1]][2] + 1 - offset
            here = [[w, round(a - offset, 3), round(b - offset, 3), sure] for w, a, b, sure in words if offset <= a < offset + length]
            sync = {'mic': id, 'offset': offset, 'drift_ppm': 0.0, 'from': 0, 'to': round(length, 3), 'confidence': 'certain', 'start_ms': 0, 'end_ms': 0}
            source(c, 'camera', r, length, here, sync=[sync])
            clips[c] = dict(scene=scene, dur=length, voice=voice[int(offset * RATE):int((offset + length) * RATE)], takes=[], mic=True)
            filmed.update({n: (c, offset) for n in range(first, last + 1)})
        for n, x in enumerate(r['says']):
            begin, end = words[spans[n][0]][1], words[spans[n][1]][2]
            c, offset = filmed.get(n, (id, 0))
            found = {'source': id, 'words': list(spans[n]), 'in': round(begin - .25, 3), 'out': round(end + .35, 3)}
            caption = add(x, c, begin - offset, end - offset, found)
            if c != id:
                clips[c]['takes'].append(caption)
        sound_file(with_noise(voice, 1, 0 if r.get('silent') else .004), out('previews', id + '.m4a'), out('previews', id + '.peaks'))
        shutil.copyfile(out('previews', id + '.m4a'), out(sources[id]['file']))

    for id, r in CLIPS_ALONE.items():
        words, spans, dur = lay_out(r['says']) if r['says'] else ([], [], r['dur'])
        source(id, 'camera', r, dur, words, sync=[])
        clips[id] = dict(scene=r['scene'], dur=dur, voice=speak(words, spans, r['says'], dur), takes=[], mic=False)
        for n, x in enumerate(r['says']):
            begin, end = words[spans[n][0]][1], words[spans[n][1]][2]
            clips[id]['takes'].append(add(x, id, begin, end, {'source': id, 'words': list(spans[n]), 'in': begin, 'out': end}))
        for a, b, title, shot in r['shows']:
            takes.append({'section': 'broll', 'kind': 'broll', 'lines': [], 'complete': 'yes', 'speaker': None, 'source': id, 'in': a, 'out': b,
                          'title': title, 'shot': shot, 'flags': [], 'remark': '', 'gain_db': 0})

    for id, clip in sorted(clips.items()):
        print(f'  {id}, {clip["dur"]:.0f} s', flush=True)
        make_clip(id, clip, encoder, out('previews', id + '.mp4'), out('previews', id + '.peaks'), out(sources[id]['file']))

    finish_takes(takes, sources)
    write_json('script.json', dict(sections=SECTIONS))
    for name, kind in (('audio_ids', 'sound'), ('camera_ids', 'camera')):
        write_json(f'work/{name}.json', {id: {'file': os.path.basename(s['file']), 'dur': s['dur'], 'batch': s['batch'],
                                             **({'mic': s['mic']} if 'mic' in s else {})} for id, s in sorted(sources.items()) if s['kind'] == kind})
    write_json('takes.json', dict(version=1, made=time.strftime('%Y-%m-%dT%H:%M:%S%z'), about='Made by demo/make_demo.py', sections=SECTIONS,
                                  shots=SHOTS, takes=takes, replaced={}, ignored=ignored, sources=sources))
    write_json('decisions.json', dict(version=1, rev=1, saved=time.strftime('%Y-%m-%dT%H:%M:%S%z'), **DECISIONS))
    resolve.write(root)
    return takes, sources


def sound_file(y, file, peaks):
    with tempfile.TemporaryDirectory() as tmp:
        write_wav(y, os.path.join(tmp, 'a.wav'))
        ffmpeg('-i', os.path.join(tmp, 'a.wav'), '-c:a', 'aac', '-b:a', '64k', '-movflags', '+faststart', file)
    write_peaks(y, peaks)


def make_clip(name, clip, encoder, preview, peaks, original):
    """the preview has the sound of the mic if there is one, the original has what the camera heard"""
    heard = with_noise(clip['voice'], .22, .03)
    sound = with_noise(clip['voice'], 1, .004) if clip['mic'] else with_noise(clip['voice'], .8, .09)
    with tempfile.TemporaryDirectory() as tmp:
        files = [os.path.join(tmp, f) for f in ('sound.wav', 'heard.wav')]
        write_wav(sound, files[0])
        write_wav(heard, files[1])
        p = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{WIDTH}x{HEIGHT}', '-r', str(FPS), '-i', '-',
                              '-i', files[0], *map(str, encoder), '-pix_fmt', 'yuv420p', '-g', '8', '-threads', '2', '-c:a', 'aac', '-b:a', '64k',
                              '-movflags', '+faststart', preview], stdin=subprocess.PIPE)
        for data in frames(clip, name):
            p.stdin.write(data)
        p.stdin.close()
        if p.wait():
            sys.exit('ffmpeg could not make the video')
        ffmpeg('-i', preview, '-i', files[1], '-map', '0:v', '-map', '1:a', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '64k', original)
    write_peaks(sound, peaks)


def finish_takes(takes, sources):
    """ids in the order of recording, and everything that follows from in and out"""
    takes.sort(key=lambda t: (sources[t['source']]['order'], t['in']))
    count = {}
    for t in takes:
        n = count[t['section']] = count.get(t['section'], 0) + 1
        s, a, b = sources[t['source']], t['in'], t['out']
        picture, sound, sync = resolve.windows(sources, t['source'], a, b)
        t.update(id=f'{t["section"]}-{n:02d}', batch=s['batch'], picture=picture, sound=sound,
                 type='sound only' if not picture else 'camera and mic' if sync else 'camera sound',
                 sync=sync and {k: sync[k] for k in ('mic', 'offset', 'drift_ppm', 'confidence')},
                 words=[[w[0], round(w[1] - a, 3), round(w[2] - a, 3)] for w in s['words'] if a - .05 <= (w[1] + w[2]) / 2 <= b + .05])
        t['text'] = ' '.join(w[0] for w in t['words'])


def is_demo(folder):
    try:
        with open(os.path.join(folder, 'project.json'), encoding='utf-8') as f:
            return json.load(f).get('demo') is True
    except (OSError, ValueError):
        return False


def main():
    p = argparse.ArgumentParser(description='Make a small made-up project to try the app with.')
    p.add_argument('folder', nargs='?', default=os.path.join(HERE, 'project'), help='where to put it (default: demo/project)')
    p.add_argument('--again', action='store_true', help='throw the old demo away and make a new one')
    args = p.parse_args()
    root = os.path.abspath(os.path.expanduser(args.folder))
    start = f'python3 start.py --project "{os.path.relpath(root)}"'
    if not shutil.which('ffmpeg'):
        sys.exit('ffmpeg is missing. Install it first, see https://ffmpeg.org')
    if os.path.isdir(root) and os.listdir(root):
        if not args.again:
            sys.exit(f'The demo is already there. Open it with: {start}\n--again makes a new one.')
        if not is_demo(root):  # never throw away a real project
            sys.exit(f'{root} is not a demo project, so it stays as it is.')
        shutil.rmtree(root)

    print('Making the demo project, this takes less than a minute.')
    begin = time.time()
    takes, sources = build(root)
    size = sum(os.path.getsize(os.path.join(d, f)) for d, _, files in os.walk(root) for f in files)
    print(f'{len(takes)} takes from {len(sources)} recordings, {size / 1e6:.1f} MB, {time.time() - begin:.0f} s\nNow run: {start}')


if __name__ == '__main__':
    main()
