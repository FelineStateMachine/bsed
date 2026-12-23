"""Offline exact-byte regressions for macOS (BSD) mode semantics."""
import subprocess
import sys
from pathlib import Path

sed = Path(sys.argv[1]).resolve()
count = 0


def run(args, data=b'', expected=b'', error=False, env=None):
    global count
    e = {'LC_ALL': 'C', 'BSED_MODE': 'bsd'}
    if env:
        e.update(env)
    p = subprocess.run([sed, *args], input=data, capture_output=True, timeout=5, env=e)
    if (p.returncode != 0) != error or p.returncode < 0 or p.stdout != expected:
        raise AssertionError((args, e, p.returncode, p.stderr, p.stdout, expected))
    count += 1


# l uses Darwin's width (60 by default, COLUMNS via atoi), folds before the
# marker, prints backslash literally, and marks embedded lines.
run(['-n', 'l'], b'a' * 60 + b'\n', b'a' * 59 + b'\\\n' + b'a$\n')
run(['-n', 'l'], b'a' * 30 + b'\n', b'a' * 19 + b'\\\n' + b'a' * 11 + b'$\n',
    env={'COLUMNS': '20'})
run(['-n', 'l'], b'a' * 30 + b'\n', b'aaaa\\\n' * 7 + b'aa$\n', env={'COLUMNS': '5'})
for cols in ('+20', ' 20', '20x'):
    run(['-n', 'l'], b'a' * 30 + b'\n', b'a' * 19 + b'\\\n' + b'a' * 11 + b'$\n',
        env={'COLUMNS': cols})
for cols in ('0', 'abc', '-3', '2147483648', '999999999999999999999999'):
    run(['-n', 'l'], b'abc\n', b'\\\na\\\nb\\\nc\\\n$\n', env={'COLUMNS': cols})
run(['-n', 'l'], b'a' * 70 + b'\n', b'a' * 59 + b'\\\n' + b'a' * 11 + b'$\n',
    env={'COLUMNS': ''})
run(['-n', 'l'], b'\\\n', b'\\$\n')
run(['-n', 'l'], b'a\x01\n', b'a\\\n\\001\\\n$\n', env={'COLUMNS': '4'})
run(['-n', 'N;l'], b'a\nb\n', b'a$\nb$\n')
run(['-n', 'N;l'], b'aaaa\nb\n', b'aaaa\\\n$\nb$\n', env={'COLUMNS': '5'})
run(['-n', 'N;l'], b'aaaaa\nb\n', b'aaaa\\\na$\nb$\n', env={'COLUMNS': '5'})

# y recognizes only newline, CR, tab, backslash and the delimiter; other
# escapes keep the backslash as data.  A real escaped newline is rejected.
run(['y/\\q/xy/'], b'\\q\n', b'xy\n')
run(['y/\\aZ/xyz/'], b'\\aZ\n', b'xyz\n')
run(['y/\\qZ/xyZ/'], b'\\aZ\n', b'xaZ\n')
run(['y/ab/\\q\\t/'], b'ab\n', error=True)
run(['-n', 'N;y/\\nZ/PQ/;p'], b'a\nZ\n', b'aPQ\n')
run([r'yn\nZnPQn'], b'nZ\n', b'PQ\n')
run(['y/\\\nZ/PQ/'], b'\nZ\n', error=True)
run(['y/aa/bc/'], b'a\n', b'c\n')

# BSD ignores blanks between a/i/c, their backslash and the newline, and
# treats a trailing backslash as no text at all.
run(['a\\ \nX'], b'a\n', b'a\nX\n')
run(['a\\ \nX'], b'a', b'aX\n')
run(['i\\\t\nX'], b'a\n', b'X\na\n')
run(['c\\\r\nX'], b'a\n', b'X\n')
run(['a\\ '], b'a\n', b'a\n')
run(['a\\ \n'], b'a\n', b'a\n\n')

# Darwin closes a +N range only after its end line: c does not emit on a
# non-final end line, and a line reached after N/n skipped the end line is
# outside the range.  +0 still ends on its opening line.
run(['1,+1c\\\nX'], b'a\nb\nc\n', b'c\n')
run(['1,+1c\\\nX'], b'a\nb\nc', b'c')
run(['1,+1c\\\nX'], b'a\nb\n', b'X\n')
run(['1,+2c\\\nX'], b'a\nb\nc\nd\n', b'd\n')
run(['1,+0c\\\nX'], b'a\nb\n', b'X\nb\n')
run(['1,2c\\\nX'], b'a\nb\nc\n', b'X\nc\n')
run(['1,+1!c\\\nX'], b'a\nb\nc\nd\n', b'a\nb\nX\n')
run(['1,+1N'], b'a\nb\nc\n', b'a\nb\nc\n')
run(['1,+1N'], b'a\nb\nc', b'a\nb\nc')
run(['-n', '1,+1p'], b'a\nb\nc\nd\n', b'a\nb\n')
run(['-n', '1,+1!p'], b'a\nb\nc\nd\n', b'c\nd\n')
run(['1,+1D'], b'a\nb\nc\n', b'c\n')
run(['-n', '1,+1D'], b'a\nb\nc\n', b'')

# Repeated ! (with optional blanks) all count as one negation.
run(['-n', '1!!p'], b'a\nb\n', b'b\n')
run(['-n', '1!!!p'], b'a\nb\n', b'b\n')
run(['-n', '1 ! ! p'], b'a\nb\n', b'b\n')
run(['-n', '!!p'], b'a\nb\n', b'')
run(['-n', '1,2!!p'], b'a\nb\n', b'')
run(['-n', '1!!b end\np\n:end'], b'a\nb\n', b'a\n')

# Missing final line feeds follow the current input line through hold,
# pattern and exchange operations; only reading advances it.
run(['G'], b'a', b'a\n')
run(['-n', 'G;p'], b'a', b'a\n')
run(['-n', 'G;G;p'], b'a', b'a\n\n')
run(['-n', 'x;p'], b'a', b'')
run(['x'], b'a', b'')
run(['-n', 'x;p'], b'a\n', b'\n')
run(['-n', 'g;p'], b'a', b'')
run(['-n', 'g;p'], b'a\n', b'\n')
run(['-n', '1h;2x;p'], b'a\nb', b'a\na')
run(['-n', '1h;2g;p'], b'a\nb', b'a\na')
run(['-n', 'N;G;p'], b'a\nb', b'a\nb\n')
run(['-n', 'N;x;p'], b'a\nb', b'')
run(['-n', 'p;G;p'], b'a', b'aa\n')
run(['-n', 'N;P;D'], b'a\nb\nc\n', b'a\nb\n')

# Replacement escapes verified against macOS; \0 and unknown digits are data.
run(['s/a/\\0/'], b'a\n', b'0\n')
run(['s/a/\\&/'], b'a\n', b'&\n')
run(['s/\\(a\\)/[\\1\\0]/'], b'a\n', b'[a0]\n')
run(['s/a/\\n/'], b'a\n', b'\n\n')
run(['-n', '/a/p;s//X/;p'], b'a\n', b'a\nX\n')

print(f'passed {count} BSD-mode cases')
