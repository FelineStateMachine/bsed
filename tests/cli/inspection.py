"""Inspection compiles the real program but cannot reach its execution effects."""
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile

sed = Path(sys.argv[1]).resolve()
count = 0


def inspect(mode, flag, *args, bad=False, data=b'INPUT-NOT-PRINTED\n', hold=False):
    global count
    cmd = [sed, flag, *args]
    env = dict(PATH='/usr/bin:/bin', LC_ALL='C', BSED_MODE=mode, HOME=os.getcwd())
    if hold:  # Keep stdin open: waiting for a record would hang.
        with sp.Popen(cmd, env=env, stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.PIPE) as p:
            try:
                p.wait(timeout=3)
            finally:
                if p.poll() is None:
                    p.kill()
            out, err = p.communicate()
    else:
        p = sp.run(cmd, env=env, input=data, capture_output=True, timeout=3)
        out, err = p.stdout, p.stderr
    details = (mode, cmd, p.returncode, out[:200], err[:200])
    assert (p.returncode > 0 if bad else p.returncode == 0), details
    assert bool(err) == bad, details
    assert bool(out) == (flag == '--explain' and not bad), details
    assert b'INPUT-NOT-PRINTED' not in out and b'\x1b' not in out + err, details
    count += 1
    return out


with tempfile.TemporaryDirectory(prefix='bsed inspection ') as directory:
    os.chdir(directory)
    os.mkfifo('pipe')
    Path('.bsedrc').write_text('s/no/closing\n')  # No implicit script or rc loading.
    Path('middle.sed').write_text(':middle\np\n')
    Path('side').write_bytes(b'original')
    Path('source').write_bytes(b'original')
    Path('unsafe.sed').write_text('2{w new\n}\n')
    for mode in ('posix', 'bsd', 'gnu'):
        for flag in ('--check', '--explain'):
            other = '--explain' if flag == '--check' else '--check'
            for args in ([], [other, 'p'], ['--debug', 'p'], ['--mode=gnu', 'p'],
                         ['-f', 'missing'], ['s/[/x/'], ['-E', 's/(a/x/'],
                         [r's/a/\1/'], ['-e', 'w new', '-e', 's/bad']):
                inspect(mode, flag, *args, bad=True)
            inspect(mode, flag, 's/(a/x/', hold=True)
            inspect(mode, flag, '-f', 'middle.sed', hold=True)
            inspect(mode, flag, '-f', '-', 'missing', data=b'p\n')
            inspect(mode, flag, '--', 'p', other, 'pipe')
            inspect(mode, flag, 'r pipe\nw side\ns/a/b/w new', 'pipe')
            inspect(mode, flag, '-nE', 's/(a|b)+/x/g;p')
            if mode != 'posix':
                inspect(mode, flag, '-i.bak', 'p', bad=True)
                inspect(mode, flag, '-i.bak', 's/old/new/', 'source')
                inspect(mode, flag, '-i.bak', 'p', 'missing')
            if mode == 'gnu':
                inspect(mode, flag, 'p', other, bad=True)  # GNU option permutation
                inspect(mode, flag, '--follow-symlinks', '-i', 'p', 'missing')
                inspect(mode, flag, 'e touch marker\ns/.*/touch marker/e\nq42')
                inspect(mode, flag, 'R pipe\nW new')
                inspect(mode, flag, '--sandbox', '-f', 'unsafe.sed', bad=True)
                for script in ('e', 's/a/b/e', 'r pipe', 'R pipe', 'w new', 'W new', 's/a/b/w new'):
                    inspect(mode, flag, '--sandbox', script, bad=True)
                inspect(mode, flag, '--sandbox', 'p')
            assert Path('side').read_bytes() == Path('source').read_bytes() == b'original'
            assert not any(Path(f).exists() for f in ('new', 'marker', 'source.bak', 'missing'))
            assert not list(Path('.').glob('.bsed-*'))
        out = inspect(mode, '--explain', '-e', ':first', '-f', 'middle.sed', '-e', ':last')
        assert out.index(b':first') < out.index(b':middle') < out.index(b':last')
        out = inspect(mode, '--explain', '-n', '2,4{\np\ny/ab/cd/\n:loop\nb loop\n}')
        assert out.splitlines()[1:] == [b'  2,4 {', b'    p', b'    y/ab/cd/',
                                        b'    :loop', b'    b loop', b'  }']
    out = inspect('posix', '--explain', '-En', '1,2{/a/{s#a#b/c#gp;d;};};$p')
    assert out == (b'Program (posix, ERE, LF, quiet):\n  1,2 {\n    /a/ {\n'
                   b'      s/a/b\\/c/gp\n      d\n    }\n  }\n  $ p\n')
    out = inspect('gnu', '--explain', '-z', '-f', '-', data=b'0r before\ns/a/\x1b[2J\xff/g\nw log\n')
    assert b'NUL' in out and b'0 r before' in out and b'w log' in out and b'\xff' not in out
    assert not Path('log').exists()
    out = inspect('posix', '--explain', '-f', '-', data=':é\nb é\nr a/b\nw é\n'.encode() + b's/a/b/w \xff\n')
    assert out.splitlines()[1:] == [b'  :' + 'é'.encode(), '  b é'.encode(), b'  r a/b',
                                    '  w é'.encode(), b'  s/a/b/w \\xff']
    out = inspect('gnu', '--explain', '#n\n1!{\ns//abc/g\ni hi\n}')
    assert b'quiet' in out and b'1! {' in out and b's//abc/g' in out and b'i\\hi' in out
    out = inspect('gnu', '--explain', '--posix', '')
    assert out == b'Program (gnu --posix, BRE, LF, auto-print):\n'
    out = inspect('bsd', '--explain', '-i', '', 'p', 'missing')
    assert b'separate files, in-place' in out
print(f'passed {count} inspection cases')
