"""Reading recordings: small helpers around ffmpeg that several steps share."""
import json, subprocess, wave
import numpy as np
from common import PROJECT, SR, wav16


def ffmpeg(*args):
    """run ffmpeg quietly in the project folder, stop with an error if it fails, give back what it writes to '-'"""
    return subprocess.run(['ffmpeg', '-v', 'error', '-y', *map(str, args)], cwd=PROJECT, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          check=True).stdout


def probe(f):
    """format and streams of a file as ffprobe sees them"""
    return json.loads(subprocess.check_output(['ffprobe', '-v', 'error', '-show_format', '-show_streams', '-of', 'json', f]))


def stream(info, kind):
    """the first 'video' or 'audio' stream of probe(), or None. A cover picture is no video"""
    return next((s for s in info['streams'] if s.get('codec_type') == kind and not s.get('disposition', {}).get('attached_pic')), None)


def decode(f, rate, fmt, out='-'):
    """the first sound track as mono. The result begins at time 0 of the file, even if the sound itself starts a little later than the picture:
    only then an offset that is measured on it is also right in an editing program"""
    return ffmpeg('-threads', 2, '-i', f, '-map', '0:a:0', '-af', 'aresample=async=1:first_pts=0', '-ac', 1, '-ar', rate, '-f', fmt, out)


def floats(b):
    """16 bit samples (bytes or an array) as numbers from -1 to 1"""
    return (np.frombuffer(b, '<i2') if isinstance(b, bytes) else b).astype(np.float32) / 32768


def read_wav(f, a=0., b=None):
    """samples and sample rate of a mono 16 bit wav, all of it or only from a to b seconds"""
    with wave.open(f) as w:
        sr, n = w.getframerate(), w.getnframes()
        i = min(n, max(0, round(a * sr))); j = n if b is None else min(n, max(i, round(b * sr)))
        w.setpos(i)
        return floats(w.readframes(j - i)), sr


def sound(sid, a=0., b=None):
    """the 16 kHz sound of a recording, all of it or only from a to b seconds"""
    x, sr = read_wav(wav16(sid), a, b)
    assert sr == SR, f'{wav16(sid)} has {sr} samples per second instead of {SR}, delete it and run audio.py'
    return x


def rms(x, n):
    """loudness of every n samples"""
    k = len(x) // n
    return np.sqrt((x[:k * n].reshape(k, n)**2).mean(1) + 1e-14)
