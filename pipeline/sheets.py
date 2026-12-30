#!/usr/bin/env python3
"""Contact sheets: 20 small pictures of every clip with the time on them, work/sheets/<id>.jpg. Made from the previews, so run previews.py first.
usage: sheets.py [id...]     (default: every clip that has a preview and no sheet yet)"""
import os, subprocess, sys
from common import path
from ids import clips
from media import ffmpeg


def main():
    C = clips(); wanted = sys.argv[1:]; os.makedirs(path('work', 'sheets'), exist_ok=True)
    text = ' drawtext ' in subprocess.run(['ffmpeg', '-v', 'error', '-filters'], capture_output=True, text=True).stdout
    for c in wanted or C:
        video, out = path('previews', c + '.mp4'), path('work', 'sheets', c + '.jpg'); step = max(1., round(C[c]['dur'] / 20, 2))
        if not os.path.exists(video) or (os.path.exists(out) and not wanted):
            continue
        label = rf"drawtext=text='{c} %{{pts\:hms}}':x=6:y=6:fontsize=17:fontcolor=white:box=1:boxcolor=black@0.6," if text else ''
        ffmpeg('-threads', 2, '-skip_frame', 'nokey', '-i', video, '-an', '-frames:v', 1, '-q:v', 4, '-update', 1, '-f', 'image2', '-vf',
               f'fps=1/{step}:round=up,scale=384:216:force_original_aspect_ratio=decrease:force_divisible_by=2,{label}tile=5x4:padding=3', out)
        print(c, f'one picture every {step} s', '' if text else '(this ffmpeg cannot write the times into the pictures)', flush=True)
    print(sum(os.path.exists(path('work', 'sheets', c + '.jpg')) for c in C), 'of', len(C), 'clips have a sheet')


if __name__ == '__main__':
    main()
