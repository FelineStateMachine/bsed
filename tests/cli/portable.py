"""Smoke-test an unpacked bsed on its target host using only Python."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile


exe = Path(sys.argv[1]).resolve()
env = dict(os.environ, LC_ALL='C', BSED_MODE='posix')
env.pop('POSIXLY_CORRECT', None)
env.pop('BSED_SHELL', None)


def run(*args, data=b'', want=b'', status=0):
    p = subprocess.run([exe, *args], input=data, capture_output=True, env=env, timeout=15)
    if (p.returncode, p.stdout) != (status, want) or (status == 0 and p.stderr):
        raise AssertionError((args, p.returncode, p.stdout, p.stderr))


run('s/abc/x/g', data=b'abc\r\n\xffabc\0abc', want=b'x\r\n\xffx\0x')
run('--mode=gnu', '-z', '2p', data=b'a\0b\0', want=b'a\0b\0b\0')
run('-E', r's/(one|two):([0-9]+)/\2=\1/', data=b'two:42\n', want=b'42=two\n')
run('--mode=gnu', '-n', '1~2p', data=b'1\n2\n3', want=b'1\n3')
run('-n', 'N;s/\\n/:/;p', data=b'foo\nbar\n', want=b'foo:bar\n')
run('--mode=gnu', '--sandbox', 'e printf nope', data=b'x\n', status=1)
run('--mode=gnu', '--sandbox', 's/x/printf nope/e', data=b'x\n', status=1)
run('s/ab/x/g', data=b'ab' * 65537 + b'\n', want=b'x' * 65537 + b'\n')
env['LC_ALL'] = 'C.UTF-8'
run('s/é/λ/g', data='café\n'.encode(), want='cafλ\n'.encode())
env['LC_ALL'] = 'C'
with tempfile.TemporaryDirectory() as tmp:
    script = Path(tmp) / 'raw-é.sed'
    script.write_bytes(b's/\xff/x/g\n')
    run('-f', str(script), data=b'\xff\0\xff', want=b'x\0x')
    script.unlink()
    path = Path(tmp) / 'copy with spaces.txt'
    before = b'old\r\nold'
    backup = Path(str(path) + '.bak')
    for flags in [('--mode=gnu', '-i.bak'), ('--mode=bsd', '-i', '.bak')]:
        path.write_bytes(before)
        if flags[0] == '--mode=bsd':
            backup.write_bytes(b'old backup')
        run(*flags, 's/old/new/', str(path))
        if path.read_bytes() != b'new\r\nnew' or backup.read_bytes() != before:
            raise AssertionError(f'{flags} edited the wrong bytes')
        backup.unlink()
    backup.mkdir()
    run('--mode=gnu', '-i.bak', 's/new/bad/', str(path), status=2)
    backup.rmdir()
    run('--mode=gnu', '-i', 's/new/last/', str(path))
    if path.read_bytes() != b'last\r\nlast' or list(Path(tmp).iterdir()) != [path]:
        raise AssertionError('unwanted backup or temporary file')
    if os.name == 'nt':
        run('--mode=gnu', '-e', f'w {path}', '-e', '1s/a/b/e', status=1)
        for bad in ('sh.exe', r'C:\Windows\System32\cmd.exe', str(Path(tmp) / 'sh.exe')):
            env['BSED_SHELL'] = bad
            run('--mode=gnu', '-e', f'w {path}', '-e', 'e printf unsafe', status=1)
        if path.read_bytes() != b'last\r\nlast':
            raise AssertionError('unsupported shell command allowed side effects')
if os.name != 'nt' or len(sys.argv) > 2:
    if os.name == 'nt':
        env['BSED_SHELL'] = sys.argv[2]
    run('--mode=gnu', '-n', 'e printf "a b"', data=b'x\n', want=b'a b')
    run('--mode=gnu', 'e', data=b'printf from-input\n', want=b'from-input\n')
    run('--mode=gnu', 's/x/printf hello/e', data=b'x\n', want=b'hello\n')
    run('--mode=gnu', '--sandbox', 's/x/printf nope/e', data=b'x\n', status=1)
print('portable CLI checks passed')
