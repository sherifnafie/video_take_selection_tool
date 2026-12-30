#!/usr/bin/env python3
"""Small versions of all recordings for the app, in previews/.
usage: previews.py [id...]     (default: everything that is not done yet)
Camera clips: size, frame rate and colour table (lut) from project.json, a key frame every 0.5 s, the sound of the mic where one ran, else of
the camera. If the match of a finished clip has changed, it only gets new sound. Sound recordings: AAC is only wrapped again, all else becomes AAC.
Also writes <id>.peaks (loudness for the app, 100 values per second) and work/audio48/<id>.wav (the mixed sound, build.py measures on it)."""
import glob, os, shutil, subprocess, sys, time, wave
from fractions import Fraction
import numpy as np
from common import cfg, is_mic, path, read, write
from ids import clips, matches, mics, original
from media import decode, ffmpeg, floats, probe, rms, stream

SR = 48000
MINUTE = 60 * SR
AAC = ['-c:a', 'aac', '-b:a', '160k']
MP4 = ['-movflags', '+faststart', '-f', 'mp4']
works = {}      # kind of video: options for hardware decoding if that works on this computer


def samples(sid):
    """48 kHz mono sound of the original. It stays on the disk and is read in pieces, an hour of it would fill the memory"""
    f, tmp = original(sid), path('work', 'audio48', sid + '.tmp'); info = probe(f)
    if not stream(info, 'audio'):
        return np.zeros(round(float(info['format']['duration']) * SR), '<i2')
    decode(f, SR, 's16le', tmp)
    return np.memmap(tmp, '<i2', 'r')


def level(x):
    r = np.concatenate([rms(floats(x[i:i + MINUTE]), SR // 20) for i in range(0, len(x), MINUTE)])
    return (float(np.percentile(r, 95)) if len(r) else 0.) + 1e-7


def peaks(x, sid):
    n = SR // 100; y = []
    for i in range(0, len(x), MINUTE):
        p = np.abs(floats(x[i:i + MINUTE])); y.append(np.pad(p, (0, -len(p) % n)).reshape(-1, n).max(1))
    y = np.concatenate(y); y = y / (np.percentile(y, 99.5) + 1e-6)
    with open(path('previews', sid + '.peaks'), 'wb') as h:
        h.write((np.clip(y, 0, 1)**.7 * 255).astype(np.uint8).tobytes())


def mixed(c, sync, wav):
    """camera sound and mic sound at the same loudness -> wav: the mic where one ran, with 10 ms of fade between them"""
    x = samples(c); loud = min(60, .1 / level(x)); fade = SR // 100; tracks = []
    for s in sync:
        p = samples(s['mic']); o = int(round(s['offset'] * SR))
        tracks.append((p, o, min(20, .1 / level(p)), max(0, -o), min(len(x), len(p) - o)))
    with wave.open(wav + '.part', 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        for i in range(0, len(x), MINUTE):
            j = min(len(x), i + MINUTE); use, mic = np.zeros((2, j - i + 2 * fade), np.float32)
            for p, o, g, a, b in tracks:
                a, b = max(a, i - fade), min(b, j + fade)
                if a < b:
                    q = slice(a - i + fade, b - i + fade); mic[q] = floats(p[a + o:b + o]) * g; use[q] = 1
            use, mic = np.convolve(use, np.ones(fade, np.float32) / fade, 'same')[fade:-fade], mic[fade:-fade]
            y = np.clip(floats(x[i:j]) * loud * (1 - use) + mic * use, -1, 1); w.writeframes((y * 32767).astype('<i2').tobytes())
    os.replace(wav + '.part', wav)


def look(v, conf):
    """ffmpeg filter from the original picture to the preview, and the frames per second"""
    n, d = map(int, v.get('avg_frame_rate', '0/0').split('/')); fps = Fraction(conf['preview']['fps']).limit_denominator(1001)
    fps = min(fps, Fraction(n, d)) if n and d else fps
    f = f"fps={fps},scale=-2:'min({conf['preview']['height']},ih)'"
    if not conf['lut']:
        return f + ':out_range=tv,format=yuv420p', fps
    matrix = {'bt2020nc': 'bt2020', 'bt2020c': 'bt2020', 'smpte170m': 'bt601', 'bt470bg': 'bt601'}.get(v.get('color_space'), 'bt709')
    full = 'full' if v.get('color_range') == 'pc' else 'tv'; rgb = 'gbrp10le' if '10' in v.get('pix_fmt', '') else 'gbrp'
    return (f"{f}:in_color_matrix={matrix}:in_range={full}:out_range=full,format={rgb},lut3d=file={conf['lut']}:interp=trilinear,"
            "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"), fps


def hardware(f, v):
    """options for hardware decoding, tried once for every kind of video. Nothing if it doesn't work here"""
    kind = v['codec_name'], v.get('profile'), v.get('pix_fmt')
    if kind not in works:
        works[kind] = []; there = subprocess.run(['ffmpeg', '-v', 'error', '-hwaccels'], capture_output=True, text=True).stdout.split()
        for name in ('videotoolbox', 'vaapi', 'd3d11va', 'cuda'):
            if name in there and not subprocess.run(['ffmpeg', '-v', 'quiet', '-xerror', '-hwaccel', name, '-i', f, '-map', '0:v:0', '-t', '0.5',
                                                     '-f', 'null', '-'], stdin=subprocess.DEVNULL).returncode:
                works[kind] = ['-hwaccel', name]; break
        print(f"{' '.join(map(str, kind))}: {works[kind][1] if works[kind] else 'software'} decoding", flush=True)
    return works[kind]


def camera(c, sync, conf, sound_only):
    out, wav, f = path('previews', c + '.mp4'), path('work', 'audio48', c + '.wav'), original(c)
    mixed(c, sync, wav); peaks(np.memmap(wav, '<i2', 'r', offset=44), c)
    if sound_only:
        ffmpeg('-i', out, '-i', wav, '-map', '0:v:0', '-map', '1:a', '-c:v', 'copy', *AAC, *MP4, out + '.tmp')
    else:
        v = stream(probe(f), 'video'); vf, fps = look(v, conf); fast = hardware(f, v)
        colour = [a for k in ('colorspace', 'color_primaries', 'color_trc') for a in ('-' + k, 'bt709')] if conf['lut'] else []
        rest = ['-i', f, '-i', wav, '-map', '0:v:0', '-map', '1:a', '-vf', vf, '-c:v', 'libx264', '-preset', 'veryfast', '-threads', conf['threads'],
                '-crf', 23, '-g', max(1, round(fps / 2)), '-bf', 0, *colour, *AAC, *MP4, out + '.tmp']
        try:
            ffmpeg('-threads', conf['threads'], *fast, *rest)
        except subprocess.CalledProcessError:
            if not fast:
                raise
            print(f'{c}: hardware decoding failed, once more without it', flush=True); ffmpeg('-threads', conf['threads'], *rest)
    os.replace(out + '.tmp', out)


def recording(m):
    f, out = original(m), path('previews', m + '.m4a'); aac = stream(probe(f), 'audio')['codec_name'] == 'aac'
    ffmpeg('-i', f, '-map', '0:a:0', *(['-c', 'copy'] if aac else AAC), *MP4, out + '.tmp'); os.replace(out + '.tmp', out)
    peaks(samples(m), m)


def main():
    conf, SY, wanted = cfg(), matches(), sys.argv[1:]
    os.makedirs(path('previews'), exist_ok=True); os.makedirs(path('work', 'audio48'), exist_ok=True)
    if conf['lut']:      # a copy with a simple name, because ffmpeg filters stumble over many characters in a path
        lut = path(os.path.expanduser(conf['lut'])); conf['lut'] = 'work/lut' + os.path.splitext(lut)[1].lower()
        if not os.path.exists(lut):
            sys.exit(f'the colour table {lut} from project.json is not there')
        shutil.copyfile(lut, path(conf['lut']))
    used = read('work/audio48/sync.json', {})      # which matches are in the sound of the previews
    for i in wanted or [*mics(), *clips()]:
        t = time.time(); there = os.path.exists(path('previews', i + ('.m4a' if is_mic(i) else '.mp4')))
        if is_mic(i):
            if there and not wanted:
                continue
            recording(i)
        else:
            sync = [dict(mic=s['mic'], offset=s['offset']) for s in SY.get(i, [])]
            if there and not wanted and used.get(i) == sync:
                continue
            camera(i, sync, conf, there and not wanted); used[i] = sync; write('work/audio48/sync.json', used)
        for f in glob.glob(path('work', 'audio48', '*.tmp')):
            os.remove(f)
        print(f'{i} took {time.time() - t:.0f} s', flush=True)
    print('all previews are there')


if __name__ == '__main__':
    main()
