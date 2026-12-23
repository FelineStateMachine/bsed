"""Smoke-test an unpacked bsed on its target host using only Python."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile


exe = Path(sys.argv[1]).resolve()
env = dict(os.environ, LC_ALL='C', BSED_MODE='posix')
env.pop('POSIXLY_CORRECT', None)


def run(*args, data=b'', want=b'', status=0):
    p = subprocess.run([exe, *args], input=data, capture_output=True, env=env, timeout=15)
    if (p.returncode, p.stdout) != (status, want) or (status == 0 and p.stderr):
        raise AssertionError((args, p.returncode, p.stdout, p.stderr))


run('s/abc/x/g', data=b'abc\r\n\xffabc\0abc', want=b'x\r\n\xffx\0x')
run('--mode=gnu', '-z', '2p', data=b'a\0b\0', want=b'a\0b\0b\0')
run('-E', r's/(one|two):([0-9]+)/\2=\1/', data=b'two:42\n', want=b'42=two\n')
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / 'copy with spaces.txt'
    before = b'old\r\nold'
    for flags in [('--mode=gnu', '-i.bak'), ('--mode=bsd', '-i', '.bak')]:
        path.write_bytes(before)
        backup = Path(str(path) + '.bak')
        run(*flags, 's/old/new/', str(path))
        if path.read_bytes() != b'new\r\nnew' or backup.read_bytes() != before:
            raise AssertionError(f'{flags} edited the wrong bytes')
        backup.unlink()
    if os.name == 'nt':
        run('--mode=gnu', '-e', f'w {path}', '-e', '1s/a/b/e', status=1)
        if path.read_bytes() != b'new\r\nnew':
            raise AssertionError('unsupported shell command allowed side effects')
print('portable CLI checks passed')
