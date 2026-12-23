"""Exact-byte regressions for POSIX/BSD diagnostics and GNU preservation."""
import os
import pty
from pathlib import Path
import subprocess
import sys
import tempfile

sed = Path(sys.argv[1]).resolve()
count = 0


def run(args, mode, data=b'', env_extra=None):
    global count
    env = {'PATH': '/usr/bin:/bin', 'LC_ALL': 'C', 'BSED_MODE': mode}
    if env_extra:
        env.update(env_extra)
    p = subprocess.run([sed, *args], input=data, capture_output=True, timeout=5, env=env)
    count += 1
    return p


def diagnostic(args, mode, reason, location, line, source, caret_col, env_extra=None):
    p = run(args, mode, env_extra=env_extra)
    assert p.returncode == 1 and p.stdout == b'', (args, p.returncode, p.stdout, p.stderr)
    assert b'\x00' not in p.stderr and b'\x1b' not in p.stderr, p.stderr
    lines = p.stderr.decode('utf-8').splitlines()
    assert len(lines) == 3, lines
    assert lines[0].startswith('bsed: ') and reason in lines[0] and location in lines[0], lines[0]
    assert lines[1] == f'  {line} | {source}', lines[1]
    assert lines[2].endswith(' | ' + ' ' * caret_col + '^'), lines[2]
    assert len(lines[1].split(' | ', 1)[0]) == len(lines[2].split(' | ', 1)[0]), (lines[1], lines[2])
    return p.stderr


def check_no_controls(raw):
    assert b'\x1b' not in raw and b'\t' not in raw and b'\r' not in raw, raw
    for b in raw:
        if b < 0x20:
            assert b == 0x0a, raw
    assert 0x7f not in raw, raw


# Parser reasons, -e numbering, lines and columns in both non-GNU modes.
diagnostic(['-e', 's/./x/pp'], 'posix', "multiple 'p' options to 's' command",
           '-e expression #1, line 1, column 8', 1, 's/./x/pp', 7)
for mode in ('posix', 'bsd'):
    diagnostic(['-e', 'p', '-e', '1Q'], mode, "unknown command: 'Q'",
               '-e expression #2, line 1, column 2', 1, '1Q', 1)
    diagnostic(['-e', 'p\n1y'], mode, "unterminated 'y' command",
               '-e expression #1, line 2, column 3', 2, '1y', 2)
    diagnostic(['-e', '1,2q'], mode, 'command only uses one address',
               '-e expression #1, line 1, column 4', 1, '1,2q', 3)

# Implicit script is expression #1 too.
diagnostic(['l11'], 'posix', 'extra characters after command',
           '-e expression #1, line 1, column 2', 1, 'l11', 1)

# -f filename and line, including CR/control/tab escaping in the source.
with tempfile.TemporaryDirectory(prefix='bsed errors ') as directory:
    original = os.getcwd()
    os.chdir(directory)
    Path('prog.sed').write_bytes(b'p\n1\t}\n')
    diagnostic(['-f', 'prog.sed'], 'posix', "unexpected '}'",
               'file prog.sed, line 2, column 3', 2, '1\\t}', 3)
    Path('multi.sed').write_bytes(b'p\ns/a/b/\n')
    p = run(['-f', 'multi.sed'], 'bsd', env_extra={'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'})
    assert p.returncode == 0 and p.stdout == b''
    # A missing command in a file reports that file's final line.
    Path('bad.sed').write_bytes(b'p\n2')
    diagnostic(['-f', 'bad.sed'], 'bsd', 'missing command',
               'file bad.sed, line 2, column 1', 2, '2', 0)

    for mode in ('posix', 'gnu', 'bsd'):
        name = 'bad\x1b[2J\nfile'
        for args in (['-f', name], ['p', name], ['--' + name]):
            p = run(args, mode)
            assert p.returncode > 0 and not p.stdout and b'\\x1b[2J\\nfile' in p.stderr, p
            check_no_controls(p.stderr)
            assert p.stderr.count(b'\n') == 1, p
        p = run(['w no-such-dir/bad\x1b[2J'], mode)
        assert p.returncode == 2 and b'\\x1b[2J' in p.stderr, p
        check_no_controls(p.stderr)
        Path(name).write_text('1}')
        p = run(['-f', name], mode)
        assert p.returncode == 1 and b'\\x1b[2J\\nfile' in p.stderr, p
        check_no_controls(p.stderr)
        if mode == 'gnu':
            Path(name).write_text('e')
            p = run(['--sandbox', '-f', name], mode)
            assert b'\\x1b[2J\\nfile' in p.stderr and b'sandbox' in p.stderr, p
        Path(name).unlink()
    os.chdir(original)

for mode in ('posix', 'bsd'):
    diagnostic(['--check', '-e', 'b typo', '-e', 'p'], mode, 'undefined label',
               'expression #1, line 1, column 1', 1, 'b typo', 0)
    diagnostic(['--explain', '-e', 'p', '-e', '1{', '-e', '2p'], mode, "unmatched '{'",
               'expression #2, line 1, column 2', 1, '1{', 1)
    diagnostic(['-E', r's/(a)/\2/'], mode, r'invalid reference \2',
               'line 1, column 7', 1, r's/(a)/\2/', 6)
    diagnostic(['-E', '-e', '# (a', '-e', '/(a/p'], mode, 'Unmatched (',
               'expression #2, line 1, column 2', 1, '/(a/p', 1)
    diagnostic(['s#x#new'], mode, "unterminated 's' command",
               'line 1, column 8', 1, 's#x#new', 7)
    diagnostic([b'\xff'], mode, r"unknown command: '\xff'",
               'line 1, column 1', 1, r'\xff', 0)

# Control bytes are escaped in both wording and snippet; the caret stays aligned.
p = run(['-e', 'p;1\x01'], 'posix')
assert p.returncode == 1 and p.stdout == b''
check_no_controls(p.stderr)
text = p.stderr.decode('utf-8')
assert "unknown command: '\\x01'" in text and 'p;1\\x01' in text, text
assert text.splitlines()[2].endswith('    |    ^'), text

p = run(['-e', 'p;1\x1b'], 'bsd')
assert p.returncode == 1 and p.stdout == b''
check_no_controls(p.stderr)
assert b'\\x1b' in p.stderr and b'\x1b' not in p.stderr

# Long lines are bounded around the error and keep the caret under it.
long = 'p;/' + 'a' * 200 + '/Q'
p = run(['-e', long], 'posix')
assert p.returncode == 1 and p.stdout == b''
lines = p.stderr.decode('utf-8').splitlines()
assert len(lines) == 3 and '...' in lines[1], lines
assert len(lines[1]) < 100, len(lines[1])
rendered = lines[1].split(' | ', 1)[1]
caret = len(lines[2].split(' | ', 1)[1]) - 1
assert 0 <= caret < len(rendered) and rendered[caret] == 'Q', (rendered, caret)

# C-locale script transport maps parser bytes back to source bytes and escapes
# malformed/non-ASCII bytes without emitting them raw.
p = subprocess.run([sed, b'-e', b's/\xff/a/;1}'], input=b'', capture_output=True,
                   timeout=5, env={'PATH': '/usr/bin:/bin', 'LC_ALL': 'C', 'BSED_MODE': 'posix'})
count += 1
assert p.returncode == 1 and p.stdout == b''
check_no_controls(p.stderr)
assert b'\xff' not in p.stderr and b'\\xff' in p.stderr, p.stderr
lines = p.stderr.decode('utf-8').splitlines()
assert 'line 1, column 9' in lines[0], lines[0]
assert lines[1].endswith(' | s/\\xff/a/;1}'), lines[1]
assert lines[2].endswith(' | ' + ' ' * 11 + '^'), lines[2]

# UTF-8 scripts report the source byte column while the caret aligns to the
# rendered scalar.
locale = subprocess.run(['sh', '-c',
    "locale -a | grep -Ei '^(en_US|C)\\.utf-?8$' | head -n 1"],
    capture_output=True, text=True).stdout.strip()
if locale:
    p = run(['-e', 's/é/a/;1}'], 'posix', env_extra={'LC_ALL': locale})
    assert p.returncode == 1 and p.stdout == b'', (p.returncode, p.stderr)
    lines = p.stderr.decode('utf-8').splitlines()
    assert 'line 1, column 10' in lines[0] and "unexpected '}'" in lines[0], lines[0]
    assert lines[1].endswith(' | s/é/a/;1}'), lines[1]
    assert lines[2].endswith(' | ' + ' ' * 8 + '^'), lines[2]

# Regex compile diagnostics use the dialect-specific reason and point into the RE.
for mode in ('posix', 'bsd'):
    p = run(['-E', '-e', 's/(a/x/'], mode)
    assert p.returncode == 1 and p.stdout == b'', (mode, p.returncode, p.stderr)
    lines = p.stderr.decode('utf-8').splitlines()
    assert len(lines) == 3 and 'Unmatched ( or \\(' in lines[0], lines
    assert lines[0].startswith('bsed: -e expression #1, line 1, column 3:'), lines[0]
    assert lines[1].endswith(' | s/(a/x/'), lines[1]
    assert lines[2].endswith(' |   ^'), lines[2]

# GNU output wording and locations are untouched.
p = run(['-e', 's/./x/pp'], 'gnu')
assert p.returncode == 1 and p.stdout == b''
assert p.stderr == b"sed: -e expression #1, char 8: multiple 'p' options to 's' command\n", p.stderr
p = run(['-e', 'p', '-e', r'/\1/p'], 'gnu')
assert p.returncode == 1 and p.stderr.endswith(b'expression #2, char 4: Invalid back reference\n'), p.stderr
p = run(['-f', '-'], 'gnu', data=b'p\n2')
assert b'line 2:' in p.stderr and p.stderr.startswith(b'sed: file - line 2:'), p.stderr

if locale:
    diagnostic(['s/界/a/;1}'], 'posix', "unexpected '}'", 'line 1, column 11',
               1, 's/界/a/;1}', 9, env_extra={'LC_ALL': locale})
    p = run(['--check', '-e', 'p', '-f', '-'], 'bsd', data=b'p\ns/\xff/a/\n',
            env_extra={'LC_ALL': locale})
    assert b'file -, line 2, column 3: script is not valid UTF-8' in p.stderr, p
    assert not p.stdout and p.returncode == 1 and b'LC_ALL=C' in p.stderr
    p = run(['s/\u202e/a/;1}'], 'posix', env_extra={'LC_ALL': locale})
    assert b'\\xe2\\x80\\xae' in p.stderr and '\u202e'.encode() not in p.stderr, p

# Highlight only our caret, only on suitable terminals. Piped stderr stays plain.
for mode, term, no_color, color in [('posix', 'xterm', '', True), ('bsd', 'xterm', '', True),
                                   ('posix', 'dumb', '', False), ('bsd', 'xterm', '1', False),
                                   ('gnu', 'xterm', '', False)]:
    master, slave = pty.openpty()
    try:
        p = subprocess.run([sed, 's/a/b'], env=dict(PATH='/usr/bin:/bin', LC_ALL='C', BSED_MODE=mode, TERM=term, NO_COLOR=no_color),
                           stdout=subprocess.PIPE, stderr=slave, input=b'', timeout=5)
        assert p.returncode == 1 and not p.stdout
        err = os.read(master, 4096)
        assert (b'\x1b[1;31m^\x1b[0m' in err) == color and err.count(b'\x1b') == 2 * color, err
        count += 1
    finally:
        os.close(slave)
        os.close(master)
p = run(['s/a/b'], 'posix', env_extra={'TERM': 'xterm'})
check_no_controls(p.stderr)
print(f'passed {count} script and diagnostic cases')
