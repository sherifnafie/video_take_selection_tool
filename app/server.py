#!/usr/bin/env python3
"""The local server of the app. Standard library only, and it only answers on 127.0.0.1.

reads   project.json, takes.json (made by the pipeline)
writes  decisions.json, decisions.json.bak, final.json, work/decisions.log.jsonl
        and copies of the choices in the backup folder, see backup.py

There is no way to delete or change a recording from here: the files above are the only ones it writes.
Usually start.py starts it. By hand: python3 app/server.py   (TAKES_PROJECT names the project folder, TAKES_PORT another port)
"""
import json
import os
import re
import shutil
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.dirname(HERE)
sys.path[:0] = [TOOL, os.path.join(TOOL, 'pipeline')]
import backup  # noqa: E402
import common  # noqa: E402
import resolve  # noqa: E402

PROJECT = common.PROJECT
PROJECT_ID = backup.project_id()
TAKES = common.path('takes.json')
DECISIONS = common.path('decisions.json')
LOG = common.path('work', 'decisions.log.jsonl')
PARTS = ('takes', 'sections', 'made')
HOSTS = ('127.0.0.1', 'localhost')
MAX_BODY = 20_000_000
LOCK = threading.Lock()  # one reads or writes decisions.json at a time

# the types are fixed here because the lists of some systems (Windows) get .js and .m4a wrong
TYPES = {
    '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8',
    '.mp4': 'video/mp4', '.m4a': 'audio/mp4', '.peaks': 'application/octet-stream',
}


# ---------- project and choices ----------

def project_info():
    """which project this is. start.py and the page compare the id, so that two projects are never mixed up"""
    try:
        c = common.cfg()
    except ValueError:  # somebody is editing project.json right now
        c = common.DEFAULTS
    return dict(app='takes', id=PROJECT_ID, project=PROJECT, title=c['title'], speakers=c['speakers'], port=PORT, pid=os.getpid())


def takes_stamp():
    """changes whenever the pipeline writes a new takes.json, None as long as there is none"""
    return os.path.getmtime(TAKES) if os.path.exists(TAKES) else None


def read_json(name):
    try:
        return common.read(name)
    except ValueError as e:
        raise RuntimeError(f'{name} cannot be read: {e}')


def read_decisions():
    d = read_json('decisions.json') or {}
    return {'version': 1, 'rev': 0, **{p: {} for p in PARTS}, **d}


def check(change):
    """a change is {"takes": {id: entry or null}, "sections": {...}, "made": {...}}. Raises ValueError if it is something else"""
    if not isinstance(change, dict):
        raise ValueError('not an object')
    for part in PARTS:
        entries = change.get(part) or {}
        if not isinstance(entries, dict) or not all(v is None or isinstance(v, dict) for v in entries.values()):
            raise ValueError(f'"{part}" has the wrong form')


def save(change):
    """Write one change to disk. Every entry it names is replaced as a whole, null removes it."""
    with LOCK:
        d = read_decisions()
        for part in PARTS:
            for key, entry in (change.get(part) or {}).items():
                if entry is None:
                    d[part].pop(key, None)
                else:
                    d[part][key] = entry
        d['rev'] += 1
        d['saved'] = time.strftime('%Y-%m-%dT%H:%M:%S%z')
        if os.path.exists(DECISIONS):
            shutil.copy2(DECISIONS, DECISIONS + '.bak')
        write_safely(DECISIONS, d)

        line = dict(t=d['saved'], rev=d['rev'], **{p: change[p] for p in PARTS if change.get(p)})
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, 'a', encoding='utf-8') as f:
            f.write(json.dumps(line, ensure_ascii=False) + '\n')

        backed_up = copy_choices()
        try:
            resolve.write(PROJECT)
        except Exception as e:  # the choice itself is saved, so go on
            print('final.json not written:', repr(e), flush=True)
    return dict(ok=True, rev=d['rev'], backup=backed_up)


def write_safely(path, obj):
    """all or nothing, also when the computer goes off in the middle of it"""
    with open(path + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(obj, f, indent=1, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(path + '.tmp', path)


def copy_choices():
    """Copy the choices to the backup folder: decisions_latest.json, and one dated file for every minute with a change.
    Nothing in there is ever deleted. A problem here never stops a save. Gives 'ok', 'failed' or 'off'."""
    try:
        folder = backup.folder()
        if not folder:
            return 'off'
        folder = os.path.join(folder, 'choices')
        os.makedirs(folder, exist_ok=True)
        for name in (time.strftime('decisions_%Y-%m-%d_%H%M.json'), 'decisions_latest.json'):
            part = os.path.join(folder, name + '.tmp')
            shutil.copy2(DECISIONS, part)
            os.replace(part, os.path.join(folder, name))
        if os.path.exists(LOG):
            shutil.copy2(LOG, os.path.join(folder, 'decisions.log.jsonl'))
        return 'ok'
    except Exception as e:
        print('backup not written:', repr(e), flush=True)
        return 'failed'


# ---------- requests ----------

class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *args):
        pass

    def is_local(self):
        """only pages of this app may ask: other websites, open in the same browser, are kept out"""
        host = self.headers.get('Host') or ''
        origin = self.headers.get('Origin')
        return host.split(':')[0] in HOSTS and (not origin or urlparse(origin).netloc == host)

    def do_GET(self):
        self.guarded(self.get)

    do_HEAD = do_GET

    def do_POST(self):
        self.guarded(self.post)

    def guarded(self, work):
        self.answered = False
        if not self.is_local():
            return self.refuse(403, 'not allowed')
        try:
            work()
        except (BrokenPipeError, ConnectionError):  # the browser has gone on to something else
            self.close_connection = True
        except Exception as e:
            print(self.command, self.path, 'failed:', repr(e), flush=True)
            if self.answered:  # half of a file is already out, all that is left is to hang up
                self.close_connection = True
            else:
                self.refuse(500, str(e))

    def get(self):
        path = unquote(urlparse(self.path).path)
        if path == '/':
            return self.send_file(os.path.join(HERE, 'index.html'))
        if path == '/api/project':
            return self.send_json(project_info())
        if path == '/api/stamp':
            with LOCK:
                return self.send_json(dict(project=PROJECT_ID, stamp=takes_stamp(), rev=read_decisions()['rev']))
        if path == '/api/state':
            with LOCK:
                stamp = takes_stamp()
                takes = read_json('takes.json')
                if takes:
                    takes['stamp'] = stamp
                return self.send_json(dict(project=project_info(), takes=takes, decisions=read_decisions()))
        for prefix, folder in (('/app/', HERE), ('/previews/', common.path('previews'))):
            if path.startswith(prefix):
                file = inside(folder, path[len(prefix):])
                if file:
                    return self.send_file(file, keep='private, max-age=60' if prefix == '/previews/' else 'no-cache')
        self.send(404)

    def post(self):
        if 'application/json' not in (self.headers.get('Content-Type') or ''):
            return self.refuse(403, 'only JSON')
        size = int(self.headers.get('Content-Length') or 0)
        if not 0 < size <= MAX_BODY:
            return self.refuse(413, 'too big or empty')
        try:
            body = json.loads(self.rfile.read(size))
            check(body)
        except ValueError as e:
            return self.refuse(400, str(e))

        path = urlparse(self.path).path
        if path == '/api/decisions':
            if body.get('project') != PROJECT_ID:  # a page that is still open from another project
                return self.refuse(409, 'this server shows another project')
            return self.send_json(save(body))
        if path == '/api/stop':
            token = os.environ.get('TAKES_STOP')  # start.py gives it, so only start.py can stop the server
            if not token or body.get('token') != token:
                return self.refuse(403, 'not allowed')
            self.send_json(dict(ok=True))
            return threading.Thread(target=self.server.shutdown).start()
        self.refuse(404, 'unknown address')

    # ---------- answers ----------

    def refuse(self, code, why):
        """close the connection too, so that a body nobody has read is never taken for the next request"""
        self.close_connection = True
        self.send_json(dict(error=why), code)

    def send_json(self, obj, code=200):
        self.send(code, json.dumps(obj, ensure_ascii=False).encode())

    def send(self, code, body=b'', headers=()):
        self.answered = True
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        if self.close_connection:
            self.send_header('Connection', 'close')
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def send_file(self, file, keep='no-cache'):
        """a whole file, or the part the player asks for (Range), so that it can jump"""
        size = os.path.getsize(file)
        first, last, code = 0, size - 1, 200
        m = re.match(r'bytes=(\d*)-(\d*)$', self.headers.get('Range') or '')
        if m and (m[1] or m[2]):
            if m[1]:
                first = int(m[1])
                last = min(size - 1, int(m[2])) if m[2] else size - 1
            else:
                first = max(0, size - int(m[2]))
            if first >= size:
                return self.send(416, headers=[('Content-Range', f'bytes */{size}')])
            code = 206
        left = max(0, last - first + 1)

        self.answered = True
        self.send_response(code)
        self.send_header('Content-Type', TYPES.get(os.path.splitext(file)[1].lower(), 'application/octet-stream'))
        self.send_header('Content-Length', str(left))
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Cache-Control', keep)
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
        self.send_header('Content-Security-Policy', "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:")
        if code == 206:
            self.send_header('Content-Range', f'bytes {first}-{last}/{size}')
        self.end_headers()
        if self.command == 'HEAD':
            return
        with open(file, 'rb') as f:
            f.seek(first)
            while left > 0:
                block = f.read(min(262144, left))
                if not block:
                    break
                self.wfile.write(block)
                left -= len(block)


def inside(folder, name):
    """the full path of a file in this folder, or None if there is no such file or it lies outside"""
    folder = os.path.realpath(folder)
    try:
        file = os.path.realpath(os.path.join(folder, name))
    except ValueError:  # e.g. a zero byte in the name
        return None
    return file if file.startswith(folder + os.sep) and os.path.isfile(file) else None


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # on Windows this setting would let two servers share one port
    allow_reuse_address = os.name != 'nt'


def main():
    if os.path.exists(DECISIONS):
        copy_choices()
    try:
        server = Server(('127.0.0.1', PORT), Handler)
    except OSError as e:
        sys.exit(f'Port {PORT} cannot be used: {e.strerror}. Set another one in project.json or with TAKES_PORT.')
    print(time.strftime('%Y-%m-%d %H:%M:%S'), f'http://127.0.0.1:{PORT}/', PROJECT, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    with LOCK:  # wait for a save that is still running
        server.server_close()


if __name__ == '__main__':
    try:
        PORT = int(os.environ.get('TAKES_PORT') or common.cfg()['port'])
    except ValueError as e:
        sys.exit(f'project.json cannot be read: {e}')
    main()
