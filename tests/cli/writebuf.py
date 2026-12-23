"""Buffered regular-file output must keep bytes, order and observability."""
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import threading
import time

sed = Path(sys.argv[1]).resolve()
count = 0


def check(args, data=b'', want=b'', files=None, status=0, mode='gnu', stdout=subprocess.PIPE):
    global count
    with tempfile.TemporaryDirectory(prefix='bsed writebuf ') as directory:
        p = subprocess.run([sed, *args], input=data, timeout=5, cwd=directory,
                           env={'LC_ALL': 'C', 'BSED_MODE': mode, 'PATH': os.environ['PATH']},
                           stdout=stdout, stderr=subprocess.PIPE)
        assert p.returncode == status and p.stdout == want, (args, p.returncode, p.stdout, p.stderr)
        for name, expected in (files or {}).items():
            got = (Path(directory) / name).read_bytes()
            assert got == expected, (args, name, got, expected)
        count += 1


# Raw bytes, missing final line feeds, NUL delimiters, pending W separators.
check(['-n', 'w out'], b'a\nb', files={'out': b'a\nb'})
check(['-n', 'w out'], b'a', files={'out': b'a'})
check(['-n', '-e', 'W out', '-e', 'N', '-e', 'W out'], b'a\nb\nc\nd\n', files={'out': b'a\na\nc\nc\n'})
check(['-z', '-n', 'w out'], b'a\0b', files={'out': b'a\0b'})
check(['-n', '-e', 'N', '-e', 'W wsplit'], b'a\nb', files={'wsplit': b'a\n'})
check(['-n', '-e', 'N', '-e', 'w joined'], b'a\nb\n', files={'joined': b'a\nb\n'})

# Shared path and distinct path aliases to one inode preserve write order.
check(['-n', 'w shared\ns/a/A/w shared\n2w shared'], b'a\nb\n',
      files={'shared': b'a\nA\nb\nb\n'})
check(['-n', '1w alias\n2w ./alias'], b'a\nb\n', files={'alias': b'a\nb\n'})
with tempfile.TemporaryDirectory(prefix='bsed writebuf alias ') as directory:
    d = Path(directory)
    (d / 'a').write_bytes(b'')
    os.link(d / 'a', d / 'b')
    p = subprocess.run([sed, '-n', '-e', '1w a\n1w b\n2w a\n2w b'], input=b'X\nY\n',
                       capture_output=True, timeout=5, cwd=d,
                       env={'LC_ALL': 'C', 'BSED_MODE': 'gnu'})
    assert p.returncode == 0 and p.stdout == b'', p.stderr
    assert (d / 'a').read_bytes() == b'X\nX\nY\nY\n'
    count += 1

# BSD lazy opens truncate even when two paths alias the same inode.
check(['-an', '1w out\n2w ./out'], b'a\nb\n', mode='bsd', files={'out': b'b\n'})

# More than one buffer's worth of output is flushed without loss.
big = b''.join(b'line %05d with payload\n' % i for i in range(8000))
check(['-n', 'w big'], big, files={'big': big})

# Side reads see prior w writes (r, R) and shell commands observe them too.
check(['-n', '-e', '1w out\n1r out'], b'a\nb\n', want=b'a\n', files={'out': b'a\n'})
check(['-n', '-e', '1w out\n1R out\n2p'], b'a\nb\n', want=b'a\nb\n', files={'out': b'a\n'})
check(['-n', '-e', '1w out', '-e', 'e cat out', '-e', 'd'], b'a\n',
      want=b'a\n', files={'out': b'a\n'})

# Errors after buffered writes keep those writes; -i aborts its own edit.
check(['-n', '-e', '1w out', '-e', '2s//x/'], b'a\nb\n', status=1, files={'out': b'a\n'})
with tempfile.TemporaryDirectory(prefix='bsed writebuf inplace ') as directory:
    d = Path(directory)
    (d / 'file').write_bytes(b'a\nb\n')
    p = subprocess.run([sed, '-i', '-n', '-e', '1w side', '-e', '2s//x/', 'file'],
                       capture_output=True, timeout=5, cwd=d,
                       env={'LC_ALL': 'C', 'BSED_MODE': 'gnu'})
    assert p.returncode == 1 and p.stderr, (p.returncode, p.stderr)
    assert (d / 'file').read_bytes() == b'a\nb\n'
    assert (d / 'side').read_bytes() == b'a\n'
    assert not list(d.glob('.bsed-*'))
    count += 1

# A regular w destination is flushed before a blocking input read, including -u.
with tempfile.TemporaryDirectory(prefix='bsed writebuf stream ') as directory:
    d = Path(directory)
    for flags in (['-u'], []):
        (d / 'out').unlink(missing_ok=True)
        p = subprocess.Popen([sed, *flags, '-n', 'w out'], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=d,
                             env={'LC_ALL': 'C', 'BSED_MODE': 'gnu'})
        try:
            p.stdin.write(b'a\nb')
            p.stdin.flush()
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline and (not (d / 'out').exists() or
                                              (d / 'out').read_bytes() != b'a\n'):
                time.sleep(0.01)
            assert (d / 'out').read_bytes() == b'a\n', (flags, (d / 'out').read_bytes())
            p.stdin.write(b'\n')
            p.stdin.flush()
            p.stdin.close()
            assert p.wait(timeout=3) == 0
            assert (d / 'out').read_bytes() == b'a\nb\n'
            count += 1
        finally:
            if p.poll() is None:
                p.kill()
            p.wait()

# A FIFO destination is not a regular file: each write is visible immediately.
with tempfile.TemporaryDirectory(prefix='bsed writebuf fifo ') as directory:
    d = Path(directory)
    fifo = d / 'fifo'
    os.mkfifo(fifo)
    seen = []
    ready = threading.Event()
    stop = threading.Event()

    def reader():
        with open(fifo, 'rb', buffering=0) as f:
            ready.set()
            while not stop.is_set():
                if select.select([f], [], [], 0.1)[0]:
                    chunk = os.read(f.fileno(), 64)
                    if not chunk:
                        break
                    seen.append(chunk)

    t = threading.Thread(target=reader, daemon=True)
    t.start()
    p = subprocess.Popen([sed, '-n', 'w fifo'], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=d,
                         env={'LC_ALL': 'C', 'BSED_MODE': 'gnu'})
    try:
        ready.wait(3)
        p.stdin.write(b'a\n')
        p.stdin.flush()
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and b''.join(seen) != b'a\n':
            time.sleep(0.01)
        assert b''.join(seen) == b'a\n', b''.join(seen)
        p.stdin.write(b'b\n')
        p.stdin.flush()
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and b''.join(seen) != b'a\nb\n':
            time.sleep(0.01)
        assert b''.join(seen) == b'a\nb\n', b''.join(seen)
        p.stdin.close()
        assert p.wait(timeout=3) == 0
        count += 1
    finally:
        stop.set()
        if p.poll() is None:
            p.kill()
        p.wait()
        t.join(timeout=2)

print(f'passed {count} write-buffer cases')
