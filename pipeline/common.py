"""Where the project folder is, its settings, and small helpers that every step uses.

One film = one project folder. It holds the recordings, everything made from them and all choices.
Default: <repo>/project. Another one: set the environment variable TAKES_PROJECT to its path."""
import json, os

TOOL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT = os.path.abspath(os.path.expanduser(os.environ.get('TAKES_PROJECT') or os.path.join(TOOL, 'project')))
SR = 16000

DEFAULTS = dict(title='My film', language='en', speakers=['Speaker'], terms=[], spelling={}, models=dict(first='small', second='distil-large-v3'),
                threads=4, lut=None, preview=dict(height=720, fps=30), backup_dir='~/Backups/takes', port=8140)


def path(*p):
    """a path inside the project folder"""
    return os.path.join(PROJECT, *p)


def read(f, default=None):
    """a json file of the project, or default if it is not there"""
    f = path(f)
    if not os.path.exists(f):
        return default
    with open(f, encoding='utf-8') as h:
        return json.load(h)


def write(f, obj, indent=1):
    """write a json file of the project in one go, so that it is never half written"""
    f = path(f)
    os.makedirs(os.path.dirname(f), exist_ok=True)
    with open(f + '.tmp', 'w', encoding='utf-8') as h:
        json.dump(obj, h, indent=indent, ensure_ascii=False)
    os.replace(f + '.tmp', f)


def cfg():
    """project.json, with the defaults for everything it leaves out"""
    c = read('project.json', {})
    out = {**DEFAULTS, **c}
    for k in ('models', 'preview'):
        out[k] = {**DEFAULTS[k], **(c.get(k) or {})}
    return out


def is_mic(sid):
    """A01, A02 ... are sound recordings, C01, C02 ... are camera clips"""
    return sid[:1] == 'A'


def wav16(sid):
    """the 16 kHz mono sound that all measuring and transcribing works on"""
    return path('work', 'audio16', sid + '.wav')
