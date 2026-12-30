#!/usr/bin/env python3
"""Pull the sound out of every recording: 16 kHz mono wav, work/audio16/<id>.wav. All measuring and transcribing works on these.
usage: audio.py [id...]     (default: everything that is not done yet)"""
import os, sys
from common import SR, wav16
from ids import clips, mics, original
from media import decode, ffmpeg, probe, stream


def main():
    D = {**mics(), **clips()}; n = 0
    for i in sys.argv[1:] or D:
        o = wav16(i)
        if os.path.exists(o) and not sys.argv[1:]:
            continue
        os.makedirs(os.path.dirname(o), exist_ok=True); f = original(i)
        if stream(probe(f), 'audio'):
            decode(f, SR, 'wav', o + '.tmp')
        else:      # slow motion clips and drones often have no sound
            print(f'{i} has no sound, silence is used')
            ffmpeg('-f', 'lavfi', '-i', f'anullsrc=r={SR}:cl=mono', '-t', D[i]['dur'], '-f', 'wav', o + '.tmp')
        os.replace(o + '.tmp', o); n += 1; print(i, end=' ', flush=True)
    print(f'{n} new, {len(D)} recordings in work/audio16')


if __name__ == '__main__':
    main()
