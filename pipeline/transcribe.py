#!/usr/bin/env python3
"""Local transcription that accounts for every stretch of speech, writes work/tx_first/<id>.json.
usage: transcribe.py [--second] [id...]     (default: everything that is not done yet)
Sound recordings are transcribed completely, camera clips only where no mic ran. Language, model and threads come from project.json. The model
is downloaded once on first use, everything runs on this computer.
--second: once more with the larger model into work/tx_second. dump.py then shows both, which helps the sorting but takes much longer.

Speech detection cuts the sound at pauses. Every piece is transcribed on its own, so whisper cannot smooth over a restart. Speech that no word
covers is transcribed again on its own and, if there are still no words, listed under "unexplained"."""
import glob, os, sys, time
import numpy as np
from common import SR, cfg, is_mic, path, read, write
from ids import clips, matches, mics
from media import rms, sound


def prompt(c, restarts=True):
    """Whisper writes in the style of this text. With fillers and restarts in it, it doesn't smooth over the false starts we are looking for, and
    it learns how names are written. For another language write your own as "prompt" in project.json: a typical stumble, with the names in it"""
    names = [s for s in c['speakers'] if s != 'Speaker']; terms = c['terms']
    if c.get('prompt'):
        return c['prompt']
    if c['language'] != 'en':
        return ', '.join(names + terms) or None
    # whole sentences: with a plain list of the words the model smooths over more
    x = terms[0] if terms else 'it'; t = f'Um, so, uh, this is {x}. '
    if restarts:
        t += f'This is, this is {x}. '
    if names:
        t += f"Me, {names[0]}, and my friend {' and '.join(names[1:])} made it. " if names[1:] else f'I am {names[0]}. '
    if terms[1:]:
        t += f"We talk about the {', the '.join(terms[1:])}. "
    return t + ('Sorry, again. But, but the...' if restarts else '')


def level(x):
    """the same loudness for every recording"""
    if len(x) < SR // 5:
        return x
    return np.clip(x * min(300, .12 / (np.percentile(rms(x, SR // 20), 97) + 1e-6)), -1, 1)


def listen(M, c, x, a, b, text):
    """words between a and b seconds: [[word, from, to, probability]]"""
    pad = .15; y = x[max(0, int((a - pad) * SR)):min(len(x), int((b + pad) * SR))]; base = max(0, int((a - pad) * SR)) / SR - .2
    y = np.concatenate([np.zeros(int(.2 * SR), np.float32), y, np.zeros(int(.3 * SR), np.float32)])
    segs, _ = M.transcribe(y, language=c['language'], beam_size=5, word_timestamps=True, condition_on_previous_text=False, vad_filter=False,
                           initial_prompt=text, no_speech_threshold=.9, log_prob_threshold=-2.5, compression_ratio_threshold=3.2,
                           temperature=[0, .2, .4], without_timestamps=False)
    at = lambda t: round(float(min(max(t + base, a - pad), b + pad)), 3)
    return [[w.word.strip(), at(w.start), at(w.end), round(float(w.probability), 2)] for s in segs for w in s.words or [] if w.word.strip()]


def junk(ws, a, b, text):
    """the prompt read back, or a loop"""
    end = ' '.join((text or '').lower().split()[-5:-2]).rstrip('.,')
    return len(ws) / max(.3, b - a) > 9 or bool(end and end in ' '.join(w[0] for w in ws).lower())


def transcribe(M, c, x):
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    x = level(x); text = prompt(c); words, bad, pieces = [], [], []
    opt = VadOptions(threshold=.35, neg_threshold=.2, min_speech_duration_ms=100, min_silence_duration_ms=160, speech_pad_ms=40)
    speech = [(s['start'] / SR, s['end'] / SR) for s in get_speech_timestamps(x, opt)]
    for a, b in speech:
        if pieces and a - pieces[-1][1] < .55 and b - pieces[-1][0] < 22:
            pieces[-1][1] = b; pieces[-1][2].append((a, b))
        else:
            pieces.append([a, b, [(a, b)]])
    for a, b, parts in pieces:
        ws = listen(M, c, x, a, b, text)
        if junk(ws, a, b, text):
            ws = listen(M, c, x, a, b, None)
        for pa, pb in parts:      # is every bit of speech covered by words?
            cov = sum(max(0, min(pb, w[2]) - max(pa, w[1])) for w in ws)
            if pb - pa > .35 and cov < .45 * (pb - pa):
                more = [w for w in listen(M, c, x, pa, pb, None) if not any(min(w[2], v[2]) - max(w[1], v[1]) > .1 for v in ws)]
                if more and not junk(more, pa, pb, text):
                    ws += [w + ['added'] for w in more]
                else:
                    bad.append([round(pa, 2), round(pb, 2)])
        words += sorted(ws, key=lambda w: w[1])
    two = lambda L: [[round(p[0], 2), round(p[1], 2)] for p in L]
    return dict(dur=round(len(x) / SR, 3), speech=two(speech), chunks=two(pieces), words=words, unexplained=bad)


def main():
    c = cfg(); second = '--second' in sys.argv; wanted = [a for a in sys.argv[1:] if a[:2] != '--']
    model, folder = (c['models']['second'], 'work/tx_second') if second else (c['models']['first'], 'work/tx_first')
    SY, C, M = matches(), clips(), None
    for i in wanted or [*mics(), *C]:
        out = f'{folder}/{i}.json'; old = read(out); mic = [] if is_mic(i) else [[s['from'], s['to']] for s in SY.get(i, [])]
        if old and not wanted:
            if old.get('mic_ran', []) == mic:
                continue
            if glob.glob(path('work', 'find', 'out', i + '[._]*')):      # word numbers are used there
                print(f'{i}: its match with the mic changed after it was sorted. If other parts need the camera sound now, delete {out} and '
                      f'{i}.json in work/find/out, check and final, then transcribe and sort it again')
                continue
        if mic and C[i]['dur'] - sum(b - a for a, b in mic) < .5:
            for f in (path(out), path('work', 'find', 'in', i + '.txt')):      # from before the match was known
                if os.path.exists(f):
                    os.remove(f)
            continue
        if M is None:
            from faster_whisper import WhisperModel
            M = WhisperModel(model, device='cpu', compute_type='int8', cpu_threads=c['threads'], num_workers=1)
        t0 = time.time(); x = sound(i)
        for a, b in mic:      # this part is heard in the mic recording
            x[int(a * SR):int(b * SR)] = 0
        d = transcribe(M, c, x); write(out, dict(file=i, model=model, mic_ran=mic, **d), None)
        print(f"{i} {d['dur']:.0f} s, speech {sum(b - a for a, b in d['speech']):.0f} s, {len(d['words'])} words, "
              f"{len(d['unexplained'])} unexplained, took {time.time() - t0:.0f} s", flush=True)
    print('all recordings are transcribed')


if __name__ == '__main__':
    main()
