"""Offline exact-byte regressions for dialect selection, streaming and -i."""
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile

sed = Path(sys.argv[1]).resolve()
count = 0


def run(mode, args, data=b'', expected=b'', error=False, status=None):
    global count
    p = subprocess.run([sed, *args], input=data, capture_output=True, timeout=5,
                       env={'LC_ALL': 'C', 'BSED_MODE': mode})
    bad_exit = (p.returncode != 0) != error if status is None else p.returncode != status
    if bad_exit or p.returncode < 0 or p.stdout != expected:
        raise AssertionError((mode, args, p.returncode, p.stderr, p.stdout, expected))
    count += 1


for mode in ('posix', 'bsd', 'gnu'):
    for script in ('p', 'p;N', 'p;n', 'p;$d'):
        p = subprocess.Popen([sed, '-n', script], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             env={'LC_ALL': 'C', 'BSED_MODE': mode})
        try:
            p.stdin.write(b'first\nsec')
            p.stdin.flush()
            if not select.select([p.stdout], [], [], 3)[0] or os.read(p.stdout.fileno(), 6) != b'first\n':
                raise AssertionError(f'{mode} stalled on partial next line: {script}')
            count += 1
        finally:
            p.kill()
            p.communicate()
    run(mode, ['a\\\nX\nq'], b'a\n', b'X\na\n' if mode == 'posix' else b'a\nX\n')
    run(mode, ['N'], b'a\n', b'a\n' if mode == 'gnu' else b'')
    run(mode, ['q'], b'a', b'a' if mode == 'bsd' else b'a\n')
    run(mode, ['2,5c\\\nX'], b'a\nb\nc\n', b'a\nX\n' if mode == 'bsd' else b'a\n')
    run(mode, ['-n', '/foo/p; s//FOO/i; //p'], b'FOO\n', error=mode == 'gnu')

run('bsd', ['2,3!c\\\nX'], b'a\nb\nc\nd\ne\n', b'b\nc\nX\n')
run('gnu', ['q42'], b'a\nb\n', b'a\n', status=42)
run('gnu', ['Q42'], b'a\nb\n', status=42)
run('gnu', ['-n', 'l4'], b'abcdef\n', b'abc\\\ndef$\n')
run('gnu', ['N;W /dev/stdout'], b'a\nb\n', b'a\na\nb\n')
run('posix', ['--mode=gnu', '-n', '0,/a/p'], b'a\nb\n', b'a\n')
run('gnu', ['-n', '1~2p'], b'a\nb\nc\n', b'a\nc\n')
run('gnu', ['-n', '2,+1p'], b'a\nb\nc\n', b'b\nc\n')
run('gnu', ['-z', 'N;s/./X/'], b'a\0b\0', b'X\0b\0')
run('gnu', ['-zn', 'N;l'], b'a\0b\0', b'a\\000b$\0')
run('gnu', ['-n', 'N;l'], b'a\nb\n', b'a\\nb$\n')
run('gnu', ['-n', 's/a/b/;T done;p;:done'], b'a\nb\n', b'b\n')
run('gnu', ['--silent', '--expression', 'z;p'], b'a\n', b'\n')
run('gnu', [r's/ab/\U&/'], b'ab\n', b'AB\n')
run('posix', ['2s//bad/'], b'good\nbad\n', b'good\n', error=True)
long = b'good\n' + b'a' * 8192 + b'\n'
run('posix', [r's/\(a*\)\1b/X/'], long, long)

with tempfile.TemporaryDirectory(prefix='bsed tests ') as directory:
    os.chdir(directory)
    Path('side').write_bytes(b'1\n2\n')
    run('gnu', ['1Rside\n2Rside'], b'a\nb\n', b'a\n1\nb\n2\n')
    run('gnu', ['0r side'], b'a\n', b'1\n2\na\n')
    run('gnu', ['-i', '1q7', 'side'], status=7)
    assert Path('side').read_bytes() == b'1\n'
    for name in ('first', 'second'):
        Path(name).write_bytes(b'one\n')
    run('gnu', ['-i', '1s/^/X/', 'first', 'second'])
    assert Path('first').read_bytes() == b'Xone\n'
    assert Path('second').read_bytes() == b'Xone\n'
    assert not list(Path('.').glob('.bsed-*'))
    for mode, flags in [('gnu', ['-i']), ('bsd', ['-i', ''])]:
        src = Path('source file')
        backup = Path('source file.bak')
        src.write_bytes(b'first\nsecond')
        src.chmod(0o640)
        run(mode, ['-i.bak', '1s/first/foo/', src])
        assert backup.read_bytes() == b'first\nsecond' and src.read_bytes() == b'foo\nsecond'
        assert src.stat().st_mode & 0o777 == 0o640
        run(mode, [*flags, 's/foo/bar/', src])
        assert src.read_bytes() == b'bar\nsecond'
        run(mode, [*flags, '2s//X/', src], error=True)
        run(mode, [*flags, '[', src], error=True)
        run(mode, [*flags, 'p'], error=True)
        assert src.read_bytes() == b'bar\nsecond' and not list(Path('.').glob('.bsed-*'))
        link = Path('link')
        link.symlink_to(src)
        run(mode, [*flags, 'd', link], error=True)
        assert link.is_symlink() and src.read_bytes() == b'bar\nsecond'
        link.unlink()
        backup.unlink()
    run('gnu', ['-sn', '1p', src, src], expected=b'bar\nbar\n')
    run('bsd', ['-a', '2w lazy'], b'a\n', b'a\n')
    assert not Path('lazy').exists()
print(f'passed {count} mode and streaming cases')
