"""Offline exact-byte tests for mode-specific help, version and option guidance."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

sed = Path(sys.argv[1]).resolve()
count = 0

VERSIONS = {
    'posix': b'bsed 0.1.0 (POSIX mode)\n',
    'gnu': b'bsed 0.1.0 (GNU compatibility mode)\n',
    'bsd': b'bsed 0.1.0 (BSD compatibility mode)\n',
}
HELP_MARKERS = {
    'posix': b'bsed POSIX mode',
    'gnu': b'bsed, not GNU sed',
    'bsd': b'bsed BSD compatibility mode',
}


def run(args, env_mode=None, data=b'', status=0):
    global count
    env = {'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'}
    if env_mode is not None:
        env['BSED_MODE'] = env_mode
    p = subprocess.run([sed, *args], input=data, capture_output=True, timeout=5, env=env)
    if p.returncode != status:
        raise AssertionError((args, env_mode, p.returncode, p.stderr[:300]))
    count += 1
    return p


def expect(args, stderr_has=(), env_mode=None, status=0):
    p = run(args, env_mode=env_mode, status=status)
    if p.stdout:
        raise AssertionError((args, 'unexpected stdout', p.stdout[:200]))
    for piece in stderr_has:
        if piece not in p.stderr:
            raise AssertionError((args, 'missing', piece, p.stderr[:300]))
    return p


for mode in ('posix', 'gnu', 'bsd'):
    # Versions identify bsed and the selected mode, including env selection
    # and a leading --mode override of BSED_MODE.
    p = run([f'--mode={mode}', '--version'])
    assert p.stdout == VERSIONS[mode] and p.stderr == b''
    p = run(['--version'], env_mode=mode)
    assert p.stdout == VERSIONS[mode] and p.stderr == b''
    other = 'posix' if mode != 'posix' else 'gnu'
    p = run([f'--mode={mode}', '--version'], env_mode=other)
    assert p.stdout == VERSIONS[mode] and p.stderr == b''
    p = run([f'--mode={mode}', '-n', '--version'])
    assert p.stdout == VERSIONS[mode] and p.stderr == b''

    # Help is concise, mode-specific, warning and example bearing, and plain.
    p = run([f'--mode={mode}', '--help'])
    help_text = p.stdout
    assert p.stderr == b'' and help_text.startswith(b'Usage: bsed ')
    for piece in (HELP_MARKERS[mode], b'BSED_MODE', b'--help',
                  b'--version', b'--check', b'--explain', b'Examples:', b'Safety:',
                  b'--mode=posix|gnu|bsd'):
        if piece not in help_text:
            raise AssertionError((mode, 'help missing', piece))
    assert b'\x1b' not in help_text and b'\r' not in help_text
    assert b'echo ' not in help_text and b'sh -c' not in help_text
    p = run([f'--mode={mode}', '-n', '--help'])
    assert p.stdout == help_text and p.stderr == b''

    # Exact standalone informational tokens only.
    for bad in ('--help=x', '--version=x'):
        p = expect([f'--mode={mode}', bad], [b'bsed: invalid option: ' + bad.encode()], status=1)
        assert b'Usage: bsed' not in p.stdout
    expect([f'--mode={mode}', '-h', 'p'], [b'invalid option: -h', b'use --help'], status=1)
    expect([f'--mode={mode}', '-V', 'p'], [b'invalid option: -V', b'use --version'], status=1)
    p = run([f'--mode={mode}', '--', '--help'], data=b'x\n', status=1)
    assert b'Usage: bsed' not in p.stdout

    # Preserve GNU's full usage on stderr; the other modes give a short hint.
    for args, env_mode in (([], mode), ([f'--mode={mode}'], None), ([f'--mode={mode}', '-n'], None)):
        p = expect(args, [b'--help'], env_mode=env_mode, status=1)
        if mode == 'gnu':
            assert p.stderr == help_text
            continue
        assert b'usage: bsed' in p.stderr
        assert b'Examples:' not in p.stderr
        assert p.stderr.endswith(f"Try 'bsed --mode={mode} --help' for more information.\n".encode())


# GNU wording and compatibility details stay intact.
gnu_help = run(['--mode=gnu', '--help']).stdout
for piece in (b'not GNU sed', b'--follow-symlinks', b'--sandbox', b'--posix', b's///e',
              b'--debug', b'--line-length=N', b'--in-place', b'Use trusted scripts and input.'):
    assert piece in gnu_help, piece
assert b'gnu.org' not in gnu_help
assert b'--follow-symlinks' not in run(['--mode=posix', '--help']).stdout
assert b'--follow-symlinks' not in run(['--mode=bsd', '--help']).stdout
posix_help = run(['--mode=posix', '--help']).stdout
for piece in (b'-i requires --mode=gnu or --mode=bsd as the first argument',
              b'-z', b'--mode=gnu', b'POSIX mode does not execute shell'):
    assert piece in posix_help, piece
bsd_help = run(['--mode=bsd', '--help']).stdout
for piece in (b"-i ''", b'-z', b'--mode=gnu', b'BSD mode does not execute shell'):
    assert piece in bsd_help, piece


# --mode is accepted only as the first argument, with a value.
expect(['-n', '--mode=gnu', 'p'], [b'bsed: --mode must be the first argument\n'], status=1)
expect(['--mode=gnu', '--mode=bsd', 'p'], [b'bsed: --mode must be the first argument\n'], status=1)
expect(['--mode=gnu', 'input', '--mode=bsd'], [b'bsed: --mode must be the first argument\n'], status=1)
expect(['--mode'], [b'bsed: --mode requires a value'], status=1)
expect(['--mode=unknown', 'p'], [b'bsed: expected mode posix, gnu or bsd\n'], status=1)


# Unsupported options point at the mode that provides them, without scripts
# or files being run or touched.
with tempfile.TemporaryDirectory(prefix='bsed help ') as directory:
    os.chdir(directory)
    cases = [
        (['-i', 's/a/b/', 'file'], b'invalid option: -i',
         b'-i requires --mode=gnu or --mode=bsd as the first argument'),
        (['-z', 'p'], b'invalid option: -z', b'-z requires --mode=gnu as the first argument'),
        (['-r', 'p'], b'invalid option: -r', b'-r requires --mode=gnu or --mode=bsd'),
        (['-u', 'p'], b'invalid option: -u', b'-u requires --mode=gnu or --mode=bsd'),
        (['-s', 'p'], b'invalid option: -s', b'-s requires --mode=gnu'),
        (['-b', 'p'], b'invalid option: -b', b'-b requires --mode=gnu'),
        (['-l', '4', 'p'], b'invalid option: -l', b'-l requires --mode=gnu (width)'),
        (['-a', 'p'], b'invalid option: -a', b'-a requires --mode=bsd'),
        (['--sandbox', 'p'], b'invalid option: --sandbox',
         b'--sandbox requires --mode=gnu as the first argument'),
        (['--in-place', 'p'], b'invalid option: --in-place',
         b'--in-place requires --mode=gnu as the first argument'),
        (['--zero-terminated', 'p'], b'invalid option: --zero-terminated',
         b'--zero-terminated requires --mode=gnu as the first argument'),
    ]
    for args, prefix, hint in cases:
        p = expect(['--mode=posix', *args], [prefix, hint], status=1)
        assert b'bsed: invalid option:' in p.stderr
    for args, prefix, hint in [
        (['--mode=bsd', '-z', 'p'], b'invalid option: -z', b'-z requires --mode=gnu'),
        (['--mode=bsd', '-s', 'p'], b'invalid option: -s', b'-s requires --mode=gnu'),
        (['--mode=bsd', '--debug', 'p'], b'invalid option: --debug',
         b'--debug requires --mode=gnu as the first argument'),
        (['--mode=bsd', '--follow-symlinks', 'p'], b'invalid option: --follow-symlinks',
         b'--follow-symlinks requires --mode=gnu as the first argument'),
        (['--mode=bsd', '--in-place=.bak', 'p'], b'invalid option: --in-place=.bak',
         b'--in-place requires --mode=gnu as the first argument'),
        (['--mode=gnu', '-a', 'p'], b'invalid option: -a',
         b'-a requires --mode=bsd as the first argument'),
        (['--mode=gnu', '-F', 'p'], b'invalid option: -F', b'--follow-symlinks is long-only'),
        (['--mode=gnu', '-S', 'p'], b'invalid option: -S', b'--sandbox is long-only'),
        (['--mode=gnu', '-D', 'p'], b'invalid option: -D', b'--debug is long-only'),
    ]:
        expect(args, [prefix, hint], status=1)
    assert list(Path(directory).iterdir()) == []

print(f'passed {count} help, version and option guidance cases')
