#!/usr/bin/env python3
"""Copy files from a camera or phone, check each copy by reading it back from the disk, and set it read-only.
usage: copy_verified.py [--prefix TEXT] DESTDIR MANIFEST.json SRC...
example: copy_verified.py project/originals/camera project/work/copy_camera.json /media/card/CLIP/*

Never writes to the source. Files that are already there are skipped, so it can simply be started again after a loose cable.
It refuses before the first copy if the files don't fit, or if another file of the same name is already there: cameras reuse names after
a new card. --prefix puts a text in front of every name, e.g. --prefix day2_"""
import argparse, hashlib, json, os, shutil, sys, time

BLOCK = 8 << 20
RESERVE = 5 * 10**9      # bytes that must stay free on the disk
BINARY = getattr(os, 'O_BINARY', 0)      # Windows


def open_source(f):
    """read-only, and without touching the time of last access where the system can do that"""
    try:
        return os.open(f, os.O_RDONLY | BINARY | getattr(os, 'O_NOATIME', 0))
    except PermissionError:
        return os.open(f, os.O_RDONLY | BINARY)


def drop_cache(fd, size=0):
    """the copy should not fill the memory, and reading it back should read the disk (Linux only, elsewhere the system decides)"""
    if hasattr(os, 'posix_fadvise'):
        os.posix_fadvise(fd, 0, size, os.POSIX_FADV_DONTNEED)


def read(fd, each=lambda block: None):
    """read a file to its end, block by block -> size, SHA-256"""
    h, size = hashlib.sha256(), 0
    while b := os.read(fd, BLOCK):
        h.update(b); each(b); size += len(b); drop_cache(fd, size)
    os.close(fd)
    return size, h.hexdigest()


def copy(src, dst):
    """src -> dst, checked. Gives size and SHA-256, raises an error if the copy is not the same"""
    st, tmp, done = os.stat(src), dst + '.part', 0
    out = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | BINARY, 0o644)

    def write(b):
        nonlocal done
        view = memoryview(b)
        while view:
            view = view[os.write(out, view):]
        done += len(b)
        if done % (256 << 20) < BLOCK:
            os.fsync(out); drop_cache(out, done)
    try:
        try:
            size, sha = read(open_source(src), write); os.fsync(out); drop_cache(out)
        finally:
            os.close(out)
        if (size, sha) != read(os.open(tmp, os.O_RDONLY | BINARY)) or size != st.st_size:
            raise OSError('the copy is not the same as the source')
        os.utime(tmp, ns=(st.st_mtime_ns, st.st_mtime_ns)); os.rename(tmp, dst); os.chmod(dst, 0o444)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    return size, sha


def save(manifest, M):
    with open(manifest + '.tmp', 'w', encoding='utf-8') as h:
        json.dump(M, h, indent=1, ensure_ascii=False)
    os.replace(manifest + '.tmp', manifest)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--prefix', default=''); ap.add_argument('dest'); ap.add_argument('manifest'); ap.add_argument('src', nargs='+')
    o = ap.parse_args(); M = {}
    os.makedirs(o.dest, exist_ok=True); os.makedirs(os.path.dirname(os.path.abspath(o.manifest)), exist_ok=True)
    if os.path.exists(o.manifest):
        with open(o.manifest, encoding='utf-8') as h:
            M = json.load(h)

    todo, clash = {}, []
    for s in o.src:
        if not os.path.isfile(s):
            sys.exit(f'{s} is not a file. Nothing was copied.')
        n = o.prefix + os.path.basename(s); d = os.path.join(o.dest, n); st = os.stat(s); old = M.get(n, {})
        if n in todo:
            clash.append(f'{s} and {todo[n]} have the same name')
        elif not os.path.exists(d):
            todo[n] = s
        elif os.path.getsize(d) != st.st_size:
            clash.append(f'{d} is already there, but {s} is another file')
        # size alone says little: some cameras write files in fixed steps. The time tells, and if that is different, the content
        elif not (old.get('ok') and abs(old['mtime'] - st.st_mtime) <= 2):
            size, sha = read(open_source(s))
            if sha != read(os.open(d, os.O_RDONLY | BINARY))[1]:
                clash.append(f'{d} is already there, but {s} is another file')
            else:
                M[n] = dict(ok=True, src=s, size=size, mtime=st.st_mtime, sha256=sha, copied=time.time()); save(o.manifest, M)
    if clash:
        sys.exit('\n'.join(clash) + '\nNothing was copied. Use --prefix to give the new files another name.')
    need, free = sum(os.path.getsize(s) for s in todo.values()), shutil.disk_usage(o.dest).free
    if todo and need + RESERVE > free:
        sys.exit(f'Not enough space: {need / 1e9:.1f} GB to copy, {free / 1e9:.1f} GB free, and {RESERVE / 1e9:.0f} GB should stay free. '
                 'Nothing was copied.')

    print(f'{len(todo)} files to copy, {need / 1e9:.2f} GB; {len(o.src) - len(todo)} are already there', flush=True); fails = []
    for i, (n, s) in enumerate(todo.items()):
        t = time.time(); st = os.stat(s)
        try:
            size, sha = copy(s, os.path.join(o.dest, n)); took = max(.01, time.time() - t)
            M[n] = dict(ok=True, src=s, size=size, mtime=st.st_mtime, sha256=sha, copied=time.time())
            say = f'OK {size / 1e9:.2f} GB, {size / 1e6 / took:.0f} MB/s'
        except OSError as e:
            M[n] = dict(ok=False, src=s, err=str(e)); fails.append(n); say = f'FAILED: {e}'
        save(o.manifest, M); print(f'{i + 1}/{len(todo)} {n} {say}', flush=True)
    if fails:
        sys.exit(f'{len(fails)} files failed: {", ".join(fails)}. Start it again to try them once more.')
    print('all files are copied and checked')


if __name__ == '__main__':
    main()
