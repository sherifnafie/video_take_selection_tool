#!/usr/bin/env python3
"""Start the app and open it in the browser.

usage: python3 start.py [--project FOLDER] [--port N] [--no-open]
       python3 start.py --stop [--project FOLDER]

The server runs in the background until the computer is switched off or --stop is used. If it already runs for this
project, the page is only opened. What the server has to say is in <project>/logs/app.log.
"""
import argparse
import json
import os
import secrets
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser

sys.dont_write_bytecode = True
TOOL = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(TOOL, 'pipeline'))
# never ask a proxy for an address on this computer
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def ask(port, path='/api/project', body=None):
    """the answer of our server on this port, or None if something else or nothing is there"""
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(f'http://127.0.0.1:{port}{path}', data, {'Content-Type': 'application/json'})
    try:
        with OPENER.open(request, timeout=5) as reply:
            answer = json.load(reply)
        return answer if isinstance(answer, dict) else None
    except (OSError, ValueError, urllib.error.URLError):
        return None


def in_use(port):
    try:
        socket.create_connection(('127.0.0.1', port), 1).close()
        return True
    except OSError:
        return False


def same(a, b):
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def server_on(port, project):
    """True if our server for this project answers on this port"""
    answer = ask(port) if port else None
    return bool(answer) and answer.get('app') == 'takes' and same(answer.get('project', ''), project)


def read_note(note):
    """what logs/app.json says about the server that start.py started: port, pid, token"""
    try:
        with open(note, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def tail(file, lines=8):
    try:
        with open(file, encoding='utf-8', errors='replace') as f:
            return ''.join(f.readlines()[-lines:]).strip()
    except OSError:
        return ''


def launch(project, port, note):
    """start the server so that it goes on when this window is closed"""
    token = secrets.token_hex(16)
    env = dict(os.environ, TAKES_PROJECT=project, TAKES_PORT=str(port), TAKES_STOP=token, PYTHONUTF8='1')
    if os.name == 'nt':
        apart = dict(creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP)
    else:
        apart = dict(start_new_session=True)
    log = os.path.join(project, 'logs', 'app.log')
    with open(log, 'a', encoding='utf-8') as out:
        process = subprocess.Popen([sys.executable, os.path.join(TOOL, 'app', 'server.py')], cwd=TOOL, env=env,
                                   stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, **apart)
    for _ in range(150):
        if server_on(port, project):
            with open(note, 'w', encoding='utf-8') as f:
                json.dump(dict(port=port, pid=process.pid, token=token), f)
            return
        if process.poll() is not None:
            break
        time.sleep(.1)
    if process.poll() is None:
        process.terminate()
    sys.exit(f'The app did not start. The end of {log}:\n{tail(log)}')


def stop(project, note, running):
    run = read_note(note)
    if not run:
        sys.exit('It runs, but start.py did not start it. Stop it where it was started (Ctrl+C).' if running
                 else 'It is not running.')
    if not server_on(run['port'], project):
        os.remove(note)
        sys.exit('It is not running any more.')
    if not ask(run['port'], '/api/stop', dict(token=run['token'])):
        sys.exit(f'The app on port {run["port"]} could not be stopped. Its process number is {run["pid"]}.')
    for _ in range(100):
        if not in_use(run['port']):
            break
        time.sleep(.1)
    os.remove(note)
    print('Stopped.')


def main():
    p = argparse.ArgumentParser(description='Start the app and open it in the browser.')
    p.add_argument('--project', help='the project folder (default: project/ in this repo)')
    p.add_argument('--port', type=int, help='another port than the one in project.json')
    p.add_argument('--no-open', action='store_true', help='do not open the browser')
    p.add_argument('--stop', action='store_true', help='stop the server that start.py started for this project')
    args = p.parse_args()
    if args.project:
        os.environ['TAKES_PROJECT'] = args.project
    import common

    project = common.PROJECT
    if not os.path.isdir(project):
        if args.project or os.environ.get('TAKES_PROJECT') or args.stop:
            sys.exit(f'There is no project folder at {project}')
        print('There is no project yet. The page will tell you what to do.')
    try:
        port = args.port or int(os.environ.get('TAKES_PORT') or common.cfg()['port'])
    except ValueError as e:
        sys.exit(f'{common.path("project.json")} cannot be read: {e}')

    # the server that start.py started may run on another port than the one asked for now
    note = common.path('logs', 'app.json')
    running = next((n for n in (read_note(note).get('port'), port) if server_on(n, project)), None)
    if args.stop:
        return stop(project, note, running)

    if not running:
        if in_use(port):
            other = ask(port) or {}
            if other.get('app') == 'takes':
                sys.exit(f'Port {port} is used by the app for another project: {other["project"]}\n'
                         f'Stop that one:        python3 start.py --stop --project "{other["project"]}"\n'
                         f'or use another port:  add --port {port + 1}, or change "port" in project.json')
            sys.exit(f'Port {port} is used by another program. Add --port {port + 1}, or change "port" in project.json.')
        os.makedirs(os.path.dirname(note), exist_ok=True)
        launch(project, port, note)
        running = port
    elif running != port:
        print(f'It already runs for this project, on port {running}.')

    url = f'http://127.0.0.1:{running}/'
    print(url)
    if not args.no_open:
        webbrowser.open(url)


if __name__ == '__main__':
    main()
