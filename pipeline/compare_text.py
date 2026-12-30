"""Compare what a take should say with what was heard: tolerant about spelling, numbers, fillers and names. Used by second_listen.py and
second_report.py. The rules for short forms, numbers and spelling are for English; other languages are compared word by word."""
import re, unicodedata
from difflib import SequenceMatcher
import numpy as np
from common import cfg

CFG = cfg()
ENGLISH = CFG['language'] == 'en'
SMALL = set('a an the and so but to of in on at it is was be been are were that this we i you he they our its as for or then with just not now '
            'well okay ok yeah'.split())
FILL = set('um uh uhm uhh umm er erm hmm hm mm mmm ah eh oh'.split())
ONES = ('zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen '
        'nineteen').split()
TENS = 'x x twenty thirty forty fifty sixty seventy eighty ninety'.split()
NUMBERS = {*ONES, *TENS, 'hundred', 'thousand', 'million'}
ORDINALS = dict(zip('first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth'.split(), range(1, 13)))
MONTHS = set('january february march april may june july august september october november december'.split())
SAME = [(r"\bcan't\b", 'can not'), (r'\bcannot\b', 'can not'), (r"\bwon't\b", 'will not'), (r"n't\b", ' not'), (r"'re\b", ' are'),
        (r"'ve\b", ' have'), (r"'ll\b", ' will'), (r"'m\b", ' am'), (r"'d\b", ' would'),
        (r"\b(it|that|what|there|here|he|she|who|where|how)'s\b", r'\1 is'), (r"\blet's\b", 'let us'), (r"'s\b", ''),
        (r'\bgonna\b', 'going to'), (r'\bwanna\b', 'want to'), (r'\bgotta\b', 'got to'), (r"\b'?cause\b", 'because'),
        (r'(\d),(\d{3})\b', r'\1\2'), (r'(\d)\.(\d)', r'\1 point \2'), (r'%', ' percent '), (r'\$', ' dollar '),
        (r'(\d) ?cm\b', r'\1 centimeters'), (r'(\d) ?mm\b', r'\1 millimeters'), (r'(\d) ?kg\b', r'\1 kilograms'), (r'(\d) ?m\b', r'\1 meters'),
        (r'(\d) ?x\b', r'\1 times')]


def spell(n):
    """a number in words"""
    if n < 20:
        return [ONES[n]]
    if n < 100:
        return [TENS[n // 10]] + ([ONES[n % 10]] if n % 10 else [])
    if n < 1000:
        return [ONES[n // 100], 'hundred'] + (spell(n % 100) if n % 100 else [])
    if n < 10**6:
        return spell(n // 1000) + ['thousand'] + (spell(n % 1000) if n % 1000 else [])
    return list(str(n))


def english(t):
    """words in one spelling: short forms written out, numbers in words, no fillers"""
    t = re.sub(r'(?<=\w) -(?=\w)', '-', unicodedata.normalize('NFKD', t)); o = []
    for a, b in SAME:
        t = re.sub(a, b, t)
    for w in re.findall(r"[a-z]+|\d+(?:st|nd|rd|th)?", re.sub("['\u0300-\u036f]", '', t)):
        m = re.match(r'\d+', w)
        if w in FILL:
            continue
        if m:
            o += spell(int(m[0]))
        elif w in ORDINALS and o and o[-1] in MONTHS:
            o.append(ONES[ORDINALS[w]])
        else:
            o.append(w.replace('metre', 'meter').replace('isation', 'ization').replace('ise', 'ize') if len(w) > 5 else w)
    inside = lambda i: 0 < i < len(o) - 1 and o[i - 1] in ('hundred', 'thousand') and o[i + 1] in NUMBERS
    return [w for i, w in enumerate(o) if not (w == 'and' and inside(i))]


def plain(text):
    t = text.lower().replace('’', "'")
    return english(t) if ENGLISH else re.findall(r'[^\W\d_]+|\d+', t)


def alike(a, b):
    return SequenceMatcher(None, a, b, False).ratio()


def by_sound(w):
    """a rough sound of a word: vowels and similar consonants are the same. Unusual names are often written down by their sound"""
    w = re.sub('ch|sh|[ckqgj]', 'k', w.replace('ph', 'f')); return re.sub(r'(.)\1+', r'\1', re.sub('[aeiouyw]+', 'a', w))


NAMES = sorted({(''.join(p), len(p)) for t in [*CFG['terms'], *CFG['speakers']] if (p := plain(t))}, key=lambda n: -len(n[0]))


def fit(ws, name, size):
    """how well the words ws, spoken in one go, fit to a name that is written in size words. 0 = not at all"""
    w = ''.join(ws); same = w == name or (len(by_sound(name)) > 3 and by_sound(w) == by_sound(name)); r = 1 if same else alike(w, name)
    return r - .05 * max(0, len(ws) - size) if r >= (.75 if len(name) > 4 else 1) else 0      # words around it must not be swallowed


def names(ws):
    """names and technical words from project.json in one piece and one spelling, also if they were heard as several words or a little wrong"""
    for name, size in NAMES:
        i = 0
        while i < len(ws):
            best = [max((fit(ws[k:k + n], name, size), -n) for n in range(1, size + 4)) for k in (i, i + 1)]
            if best[0][0] and best[0][0] >= best[1][0]:      # if it fits better one word further on, wait for that
                ws[i:i - best[0][1]] = [name]
            i += 1
    return ws


def norm(text):
    for wrong, right in CFG['spelling'].items():
        text = re.sub(rf'\b{re.escape(wrong)}\b', lambda m: right, text, flags=re.I)
    return names(plain(text))


def cost(a, b):
    """0 for the same word, a little for nearly the same, more than leaving both out for different ones"""
    return 0 if a == b else .3 if len(a) > 3 and len(b) > 3 and a[0] == b[0] and alike(a, b) >= .8 else 1.6


def small(w):
    return w in SMALL if ENGLISH else len(w) <= 3


def compare(want, got):
    """expected text against heard text. differ = [(where, expected words, heard words, size)]
    where: start, end, middle; size: big, small, spelling"""
    A, B = norm(want), norm(got); n, m = len(A), len(B); C = np.array([[cost(a, b) for b in B] for a in A]).reshape(n, m)
    D = np.zeros((n + 1, m + 1)); D[:, 0] = np.arange(n + 1); D[0] = np.arange(m + 1)
    for i in range(n):
        for j in range(m):
            D[i + 1, j + 1] = min(D[i, j] + C[i, j], D[i, j + 1] + 1, D[i + 1, j] + 1)
    i, j, pairs = n, m, []
    while i and j:
        if abs(D[i, j] - D[i - 1, j - 1] - C[i - 1, j - 1]) < 1e-9:
            i -= 1; j -= 1
            if C[i, j] < 1:
                pairs.insert(0, (i, j))
        elif abs(D[i, j] - D[i - 1, j] - 1) < 1e-9:
            i -= 1
        else:
            j -= 1
    hit = len(pairs); out = []
    for (i0, j0), (i1, j1) in zip([(-1, -1)] + pairs, pairs + [(n, m)]):
        a, b = A[i0 + 1:i1], B[j0 + 1:j1]
        if not a and not b:
            continue
        before, after = i0 + 1, n - i1      # expected words around the place that differs
        where = 'start' if before < 2 and before <= after else 'end' if after < 2 else 'middle'
        # two small words count at the start or end, inside three
        size = 'big' if any(not small(w) for w in a + b) or max(len(a), len(b)) > (2 if where == 'middle' else 1) else 'small'
        x, y = ''.join(a), ''.join(b)
        if x and y and alike(x, y) >= .8:
            size = 'spelling'; hit += max(len(a), len(b))
        out.append((where, ' '.join(a), ' '.join(b), size))
    for i, j in pairs:
        if A[i] != B[j]:
            out.append(('start' if i < 2 and i <= n - 1 - i else 'end' if n - 1 - i < 2 else 'middle', A[i], B[j], 'spelling'))
    return dict(similarity=round(min(1, 2 * hit / max(1, n + m)), 2), differ=out, big=any(d[3] == 'big' for d in out))
