"""Offline exact-byte regex, diagnostics, and streaming checks for all three dialects."""
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile

sed = Path(sys.argv[1]).resolve()
count = 0
skipped = 0


def env(mode, locale):
    return {'LC_ALL': locale, 'BSED_MODE': mode, 'PATH': '/usr/bin:/bin'}


def run(label, args, data=b'', expected=b'', *, mode='posix', locale='C',
        status=0, stderr=None, timeout=5):
    global count
    p = subprocess.run([sed, *args], input=data, capture_output=True,
                       timeout=timeout, env=env(mode, locale))
    if p.returncode != status or p.stdout != expected or (
            stderr is not None and p.stderr != stderr):
        raise AssertionError((label, mode, locale, args, p.returncode,
                              p.stdout, p.stderr, expected, stderr))
    if stderr is None and status == 0 and p.stderr != b'':
        raise AssertionError((label, mode, locale, args, 'unexpected stderr',
                              p.stderr))
    count += 1


def fail(label, args, message, *, mode='posix', status=1, locale='C'):
    run(label, args, b'a\n', b'', mode=mode, locale=locale,
        status=status, stderr=message)


def stream(label, args, first, expected_first, rest, expected_total, *,
           mode='posix', locale='C'):
    global count
    p = subprocess.Popen([sed, *args], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         env=env(mode, locale), bufsize=0)
    try:
        p.stdin.write(first)
        p.stdin.flush()
        got = b''
        while len(got) < len(expected_first):
            ready, _, _ = select.select([p.stdout], [], [], 3)
            if not ready:
                raise AssertionError((label, mode, 'stalled', args, got))
            chunk = os.read(p.stdout.fileno(), len(expected_first) - len(got))
            if not chunk:
                raise AssertionError((label, mode, 'premature eof', args, got))
            got += chunk
        if got != expected_first:
            raise AssertionError((label, mode, got, expected_first))
        p.stdin.write(rest)
        p.stdin.close()
        p.stdin = None
        out, err = p.communicate(timeout=3)
        if p.returncode != 0 or got + out != expected_total or err != b'':
            raise AssertionError((label, mode, p.returncode, got + out,
                                  expected_total, err))
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
    count += 1


# ---------------------------------------------------------------------------
# Standard BRE/ERE, global/empty-match scan, and byte safety in every dialect.

CORE_BRE = [
    ('longest-tie', [r's/\(a*\)\(a*\)\1/[\1][\2]/'], b'aaaa\n', b'[aa][]\n'),
    ('overall-before-capture', [r's/a*\(a*\)b\1/[&]/'], b'xaaabaaa!\n',
     b'x[aaabaaa]!\n'),
    ('empty-backref', [r's/^\(a*\)b*\1$/X/'], b'bb\nabbaa\naabaa\n',
     b'X\nabbaa\nX\n'),
    ('repeated-backref-bounds', [r's/\([a-z]\{2\}\)\1\{1,3\}ab$/X/'],
     b'xababab\nabab\n', b'xX\nabab\n'),
    ('zero-stride-backref', [r's/\([^]x]*\)\1*x/X/'], b']x\n', b']X\n'),
    ('bounds', [r's/a\{2,3\}/*/g'], b'a aa aaa aaaa\n', b'a * * *a\n'),
    ('open-bounds', [r's/a\{2,\}/X/g'], b'a aa aaaa\n', b'a X X\n'),
    ('nested-captures', [r's/\(\(..\)\(..\)\)/\2:\3:\1/'], b'1234\n',
     b'12:34:1234\n'),
    ('repeated-group', [r's/\(ab\)*/\1/'], b'ababab!\n', b'ab!\n'),
    ('classes', [r's/[[:upper:]]/!/g'], b'09:A z\n', b'09:! z\n'),
    ('negated-class', [r's/[^0-9]/_/g'], b'a0-9B\n', b'_0_9_\n'),
    ('bracket-leading-close', [r's/[]-]/X/g'], b'a]b-c\n', b'aXbXc\n'),
    ('bracket-backslash-slash', [r's/[\/]/X/g'], b'\\/\n', b'XX\n'),
    ('bracket-equivalence', [r's/[[=a=]]/X/'], b'ab\n', b'Xb\n'),
    ('bracket-collating', [r's/[[.a.]/]/X/g'], b'a/b\n', b'XXb\n'),
    ('nul-backref', [r's/\(.\)\1/[\1]/g'], b'\x00\x00\xff\xff\n',
     b'[\x00][\xff]\n'),
    ('dot-binary', [r's/./X/g'], b'\x80\xff\x00\n', b'XXX\n'),
    ('dot-bound-backref', [r's/^\(.\{2,4\}\)\1$/X/'], b'a\x00ba\x00b\n',
     b'X\n'),
    ('dot-bound-miss', [r's/^\(.\{2,4\}\)\1$/X/'], b'abcdeabcde\n',
     b'abcdeabcde\n'),
    ('literal-nul', [r's/aba/[&]/g'], b'ababa\x00aba\n',
     b'[aba]ba\x00[aba]\n'),
    ('literal-over-64', ['s/' + 'a' * 65 + '/X/'], b'a' * 65 + b'\n', b'X\n'),
    ('anchored-literal', ['-n', '/^abc$/p'], b'abc\nabcd\nabc\n', b'abc\nabc\n'),
    ('empty-match-global', [r's/x*/-/g'], b'ab\n\n', b'-a-b-\n-\n'),
    ('empty-match-tail', [r's/a*/-/g'], b'abb\n', b'-b-b-\n'),
    ('empty-match-nth', [r's/x*/-/2'], b'ab\n', b'a-b\n'),
    ('nth-dot', [r's/./X/10'], b'abcdefghijk\n', b'abcdefghiXk\n'),
    ('nth-repeat', [r's/aa/X/2'], b'aaaaa\n', b'aaXa\n'),
    ('casefold-match', [r's/ab/<&>/ig'], b'Ab aB AB\n', b'<Ab> <aB> <AB>\n'),
    ('casefold-backref', [r's/\(.\)\1/[\1]/ig'], b'aA Bb AA\n',
     b'[a] [B] [A]\n'),
    ('anchor-start-global', [r's/^/-/g'], b'abc\n', b'-abc\n'),
    ('anchor-end-global', [r's/$/-/g'], b'abc\n', b'abc-\n'),
]

CORE_ERE = [
    ('leftmost-longest', ['-E', r's/a|ab/[&]/g'], b'abab\n', b'[ab][ab]\n'),
    ('alternation', ['-E', r's/ab+|bbc/X/'], b'abbc\n', b'Xc\n'),
    ('alt-prefix-leftmost',
     ['-E', r's/a|ab|abc|xab|abz|abcde|bcd/[&]/g'],
     b'abcde bcd abcd abc ab abz xab xabc',
     b'[abcde] [bcd] [abc]d [abc] [ab] [abz] [xab] [xab]c'),
    ('alt-suffix-capture', ['-E', r's/(a|ab|abc)b/[\1]/g'],
     b'ab abb abcb abxb ababc\n', b'[a] [ab] [abc] [a]xb [a][a]c\n'),
    ('alt-pair-captures', ['-E', r's/(a|ab)c(d|de)/\2-\1/g'],
     b'acd abcde abcd acde abc\n', b'd-a de-ab d-ab de-a abc\n'),
    ('alt-nested-capture', ['-E', r's/(a|(ab)c|ab)(z)?/[\1|\2|\3]/g'],
     b'abz abcz ab abcx abczz',
     b'[ab||z] [abc|ab|z] [ab||] [abc|ab|]x [abc|ab|z]z'),
    ('alt-reuse-address', ['-E', r'/foo|foobar/s//X/g'],
     b'foo foobar fooz\n', b'X X Xz\n'),
    ('alt-reuse-capture', ['-E', r's/(ab|abc)/[&]/;s//<&,\1>/'],
     b'abc ab\n', b'[<abc,abc>] ab\n'),
    ('optional-capture', ['-E', r's/a(b)?/<\1>/g'], b'a ab\n', b'<> <b>\n'),
    ('captures', ['-E', r's/([a-z]+):([0-9]+)/\2=\1/g'], b'a:1 bb:22\n',
     b'1=a 22=bb\n'),
    ('capture-start-context', ['-E', r's/(^b)|(b)/[\1|\2]/g'], b'ab\n', b'a[|b]\n'),
    ('capture-word-context', ['-E', r's/(a$)|(a)/[\1|\2]/g'], b'ba xa', b'b[|a] x[a|]'),
    ('nine-captures', ['-E', r's/(.)(.)(.)(.)(.)(.)(.)(.)(.)/\9\1/'],
     b'abcdefghi\n', b'ia\n'),
    ('interval', ['-E', r's/[0-9]{3}/[&]/'], b'12/3456\n', b'12/[345]6\n'),
]

for mode in ('posix', 'gnu', 'bsd'):
    for name, args, data, expected in CORE_BRE + CORE_ERE:
        run(f'core/{name}', args, data, expected, mode=mode)

# POSIX newline bracket escape is dialect-sensitive in the script parser;
# retain the default-mode behavior explicitly.
run('core/bracket-newline', [r's/[\n]/X/g'], b'n\\a\n', b'XXa\n', mode='posix')
run('core/bracket-newline', [r's/[\n]/X/g'], b'n\\a\n', b'XXa\n', mode='bsd')

# Empty-match anchored alternatives: POSIX/GNU retain the trailing match at
# end of buffer; macOS/BSD mode follows Darwin's global-substitution result.
for mode in ('posix', 'gnu'):
    run('ere/bounds', ['-E', r's/^|$/_/g'], b'a\nab\n\n',
        b'_a_\n_ab_\n_\n', mode=mode)
    run('ere/reversed-bounds', ['-E', r's/$|^/_/g'], b'abc\n',
        b'_abc_\n', mode=mode)
    run('ere/nullable-branch', ['-E', r's/^|a*/!/g'], b'xaax\n',
        b'!x!x!\n', mode=mode)
    run('ere/anchor-class', ['-E', r's/^|([$^]+)|$/_\1/g'], b'^$a\n',
        b'_^$a_\n', mode=mode)
run('ere/bsd-empty-anchor', ['-E', r's/^|$/_/g'], b'a\nab\n\n',
    b'_a\n_ab\n_\n', mode='bsd')
run('ere/bsd-anchor-class', ['-E', r's/^|([$^]+)|$/_\1/g'], b'^$a\n',
    b'_^$a\n', mode='bsd')

# ERE backreferences are retained in POSIX/GNU mode; unenhanced BSD mode
# treats the escape as non-backreferencing.
for mode in ('posix', 'gnu'):
    run('ere/backref', ['-E', r's/(ab)\1/[\1]/'], b'abab x\n',
        b'[ab] x\n', mode=mode)
run('ere/backref-bsd', ['-E', r's/(ab)\1/[\1]/'], b'abab x\n',
    b'abab x\n', mode='bsd')

# ---------------------------------------------------------------------------
# GNU extensions: BRE operators, classes, assertions, multiline, intervals.

GNU_CASES = [
    ('plus', [r's/a\+/P/'], b'a+b aaa\n', b'P+b aaa\n'),
    ('question', [r's/a\?/P/'], b'a?b aaa\n', b'P?b aaa\n'),
    ('alternation', [r's/a\|b/P/'], b'a|b ab a\n', b'P|b ab a\n'),
    ('bre-alternation-prefix', [r's/a\|ab\|abc/[&]/g'],
     b'abc ab a abcd\n', b'[abc] [ab] [a] [abc]d\n'),
    ('ere-backref', ['-E', r's/(ab)\1/[\1]/'], b'abab x\n', b'[ab] x\n'),
    ('ere-backref-fold', ['-E', r's/(ab)\1/[\1]/i'], b'abAB x\n',
     b'[ab] x\n'),
    ('ere-empty-alternative', ['-E', r's/(a|)/X/g'], b'ab\n', b'XbX\n'),
    ('ere-empty-first', ['-E', r's/(|a)/X/g'], b'ab\n', b'XbX\n'),
    ('ere-omitted-lower', ['-E', r's/a{,2}/X/g'], b'aaa\n', b'XX\n'),
    ('ere-identity-bound', ['-E', r's/a{1}*/X/'], b'aaa\n', b'X\n'),
    ('bre-greedy-repeat', [r's/a\+\?/X/g'], b'aaa\n', b'X\n'),
    ('word-class', [r's/\w/X/g'], b'a_1 -\n', b'XXX -\n'),
    ('nonword-class', [r's/\W/X/g'], b'a_1 -\n', b'a_1XX\n'),
    ('space-class', [r's/\s/X/g'], b'a \t\r\n', b'aXXX\n'),
    ('nonspace-class', [r's/\S/X/g'], b'a \t\n', b'X \t\n'),
    ('word-boundary', [r's/\b/!/g'], b'ab cd.\n', b'!ab! !cd!.\n'),
    ('nonword-boundary', [r's/\B/!/g'], b'ab cd.\n', b'a!b c!d.!\n'),
    # A repeated search retains the preceding character (GNU 4.10).
    ('word-start', [r's/\<./[/g'], b'ab cd\n', b'[b [d\n'),
    ('word-end', [r's/.\>/]/g'], b'ab cd\n', b'a] c]\n'),
    ('buffer-start', [r's/\`a/P/'], b'ba\na\n', b'ba\nP\n'),
    ('buffer-end', [r"s/a\'/P/"], b'a\nab\n', b'P\nab\n'),
    ('nul-dollar', [r's/$/!/'], b'a\x00b\n', b'a\x00b!\n'),
    ('nul-caret', [r's/^/!/'], b'a\x00b\n', b'!a\x00b\n'),
    ('nul-dot', [r's/a.b/X/'], b'a\x00b\n', b'X\n'),
    ('nul-star', [r's/.*/X/'], b'a\x00b\n', b'X\n'),
    ('nul-backref', [r's/\(.\)\1/[\1]/g'], b'\x00\x00\xff\xff\n',
     b'[\x00][\xff]\n'),
    ('repl-case-ascii',
     [r's/\(a\)\?\(B\)/x\L\u\1FOO\2\E&\U\l\2xy/g'], b'B aB\n',
     b'xFoobBbXY xAfoobaBbXY\n'),
    ('z-multiline', ['-z', 'N;N;s/^/X/g;s/^/X/mg;s/$/Y/g;s/$/Y/mg'],
     b'a\0b\0c\0', b'XXaY\0XbY\0XcYY\0'),
    ('z-multiline-capture', ['-zE', r'N;s/(.)$/[\1]/mg'], b'a\0b\0',
     b'[a]\0[b]\0'),
]
for name, args, data, expected in GNU_CASES:
    run(f'gnu/{name}', args, data, expected, mode='gnu')

# GNU M: anchors, dot and negated classes ignore the embedded newline only
# when REG_NEWLINE-like M is requested; \` and \' stay absolute buffer anchors.
GNU_M = [
    ('abs-anchor', ['-n', r'N;/^b$/p'], b'a\nb\n', b''),
    ('line-anchor', ['-n', r'N;/^b$/Mp'], b'a\nb\n', b'a\nb\n'),
    ('caret-sub', ['-n', r'N;s/^b/B/Mp'], b'a\nb\n', b'a\nB\n'),
    ('dollar-sub', ['-n', r'N;s/a$/A/Mp'], b'a\nb\n', b'A\nb\n'),
    ('caret-global', ['-n', r'N;s/^/>/Mgp'], b'a\nb\n', b'>a\n>b\n'),
    ('dollar-global', ['-n', r'N;s/$/</Mgp'], b'a\nb\n', b'a<\nb<\n'),
    ('dot-joins', ['-n', r'N;s/a.b/X/p'], b'a\nb\n', b'X\n'),
    ('dot-excludes', ['-n', r'N;s/a.b/X/Mp'], b'a\nb\n', b''),
    ('negated-joins', ['-n', r'N;s/a[^x]b/X/p'], b'a\nb\n', b'X\n'),
    ('negated-excludes', ['-n', r'N;s/a[^x]b/X/Mp'], b'a\nb\n', b''),
    ('backtick-with-m', ['-n', r'N;s/\`/>/Mp'], b'a\nb\n', b'>a\nb\n'),
    ('apostrophe-with-m', ['-n', "N;s/\\'/</Mp"], b'a\nb\n', b'a\nb<\n'),
]
for name, args, data, expected in GNU_M:
    run(f'gnu-m/{name}', args, data, expected, mode='gnu')

# Intervals above Darwin's RE_DUP_MAX use the bounded native path and must
# preserve capture numbering for the following expression.
a300 = b'a' * 300
run('gnu/large-bound', ['-E', r's/(a{300})\W+/[\1]/;s/b/B/'],
    a300 + b'!!b\n', b'[' + a300 + b']B\n', mode='gnu')
run('gnu/large-bound-ref', ['-E', r's/(a{300})\1/[\1]/;s//\1/'],
    b'a' * 600 + b'\n', b'[' + a300 + b']\n', mode='gnu')
run('gnu/native-reuse-capture', ['-E', r's/(ab)\1/[\1]/;s//\1/'],
    b'abab\n', b'[ab]\n', mode='gnu')
run('gnu/native-then-capture', ['-E', r's/(ab)\1/[\1]/;s/(x)/<\1>/'],
    b'abab x\n', b'[ab] <x>\n', mode='gnu')

# Empty-RE modifier is local to POSIX mode, ignored by BSD mode, and rejected
# by GNU mode's parser.
run('posix/empty-reuse-fold', [r's/a/a/;s//X/i'], b'A\n', b'X\n',
    mode='posix')
run('posix/empty-reuse-fold-backref', [r's/\(a\)/-/;s//[\1]/ig'],
    b'ABBA\n', b'[A]BB[A]\n', mode='posix')
run('bsd/empty-reuse-fold', [r's/a/a/;s//X/i'], b'A\n', b'A\n', mode='bsd')
run('bsd/empty-reuse-fold-backref', [r's/\(a\)/-/;s//[\1]/ig'],
    b'ABBA\n', b'ABBA\n', mode='bsd')
run('posix/fixed-alternative-reuse-fold',
    ['-E', r's/(foo|foobar)/<\1>/;s//[\1]/i'],
    b'FOOBAR FooBar fooBAR\n', b'[FOOBAR] FooBar <foo>BAR\n', mode='posix')

# ---------------------------------------------------------------------------
# BSD unenhanced escapes, replacement differences, and empty-anchor handling.

BSD_CASES = [
    ('plus-literal', [r's/a\+/P/'], b'a+b aaa\n', b'Pb aaa\n'),
    ('question-literal', [r's/a\?/P/'], b'a?b aaa\n', b'Pb aaa\n'),
    ('bar-literal', [r's/a\|b/P/'], b'a|b ab a\n', b'P ab a\n'),
    ('word-literal', [r's/\w/P/g'], b'w word\n', b'P Pord\n'),
    ('space-literal', [r's/\s/P/g'], b's a\n', b'P a\n'),
    ('angles-literal', [r's/\<x\>/P/'], b'<x> x\n', b'P x\n'),
    ('zero-replacement', [r's/a/\0&/'], b'a\n', b'0a\n'),
]
for name, args, data, expected in BSD_CASES:
    run(f'bsd/{name}', args, data, expected, mode='bsd')
run('gnu/zero-replacement', [r's/a/\0&/'], b'a\n', b'aa\n', mode='gnu')

# ---------------------------------------------------------------------------
# UTF-8 locale: scalar dot/captures, classes, folding, word boundaries and
# GNU malformed-byte handling.  Skipped when no supported UTF-8 locale exists.

E_ACUTE = b'\xc3\xa9'
E_GRAVE = b'\xc3\xa8'
E_CAP = b'\xc3\x89'
ALPHA = b'\xce\xb1'
BETA = b'\xce\xb2'
EMOJI = b'\xf0\x9f\x98\x80'
NBSP = b'\xc2\xa0'


def find_utf8_locale():
    try:
        text = subprocess.run(['locale', '-a'], capture_output=True,
                              text=True, timeout=5).stdout
    except Exception:
        return None
    for line in text.splitlines():
        if line.lower() in ('en_us.utf-8', 'en_us.utf8',
                            'c.utf-8', 'c.utf8'):
            return line
    return None


locale = find_utf8_locale()
if locale is None:
    skipped += 1
else:
    for mode in ('posix', 'gnu'):
        run('utf8/dot-scalar-backref', [r's/\(.\)\1/[\1]/g'],
            E_ACUTE + E_ACUTE + EMOJI + EMOJI + b'aa\nx' + E_ACUTE + E_ACUTE +
            b'\n\xc3\xa5b\xc3\xa5b',
            b'[' + E_ACUTE + b'][' + EMOJI + b'][a]\nx[' + E_ACUTE +
            b']\n\xc3\xa5b\xc3\xa5b', mode=mode, locale=locale)
        run('utf8/dot-scalar-nth', [r's/\(.\)\1/[\1]/2'],
            E_ACUTE + E_ACUTE + EMOJI + EMOJI + b'aa\n',
            E_ACUTE + E_ACUTE + b'[' + EMOJI + b']aa\n',
            mode=mode, locale=locale)
        run('utf8/casefold-ref', [r's/\(.\)\1/[\1]/ig'],
            E_ACUTE + E_CAP + b'Aa\n',
            b'[' + E_ACUTE + b'][A]\n', mode=mode, locale=locale)
    run('utf8/ere-backref', ['-E', r's/(.)\1/[\1]/g'],
        E_ACUTE + E_ACUTE + EMOJI + EMOJI,
        b'[' + E_ACUTE + b'][' + EMOJI + b']', locale=locale)
    run('utf8/joined-newline-ref', [r'N;s/\(.\)\n\1/[\1]/'],
        E_ACUTE + b'\n' + E_ACUTE + b'!\n',
        b'[' + E_ACUTE + b']!\n', locale=locale)
    run('utf8/scalar-indexes', [r's/./X/1;s/./X/3'],
        E_ACUTE + E_CAP + b'Aa\n', b'X' + E_CAP + b'Xa\n', locale=locale)
    run('utf8/empty-global-step', [r's/z*/_/g'],
        E_ACUTE + EMOJI + b'a\n',
        b'_' + E_ACUTE + b'_' + EMOJI + b'_a_\n', locale=locale)
    run('utf8/shared-prefix-alternatives', ['-E', r's/é|è|α|β/X/g'],
        E_ACUTE + E_GRAVE + ALPHA + BETA + b'a' + E_ACUTE + b'\n',
        b'XXXXaX\n', locale=locale)
    run('utf8/scalar-alternative-longest',
        ['-E', r's/é|éé|😀|😀a/[&]/g'],
        E_ACUTE * 3 + b' ' + EMOJI + b'a ' + EMOJI + b' ' + E_ACUTE + b'\n',
        b'[' + E_ACUTE * 2 + b'][' + E_ACUTE + b'] [' + EMOJI +
        b'a] [' + EMOJI + b'] [' + E_ACUTE + b']\n', locale=locale)
    run('utf8/alternative-dot-captures',
        ['-E', r's/(é|β|a)(.)/[\2|\1]/g'],
        b'a' + E_ACUTE + b' ' + BETA + b'a ' + E_ACUTE + BETA +
        b' a' + EMOJI + b'\n',
        b'[' + E_ACUTE + b'|a] [a|' + BETA + b'] [' + BETA + b'|' +
        E_ACUTE + b'] [' + EMOJI + b'|a]\n', locale=locale)
    run('utf8/bracket-multibyte', [r's/[' + 'é' + r']/X/g'],
        E_ACUTE + b'a' + E_ACUTE + b'\n', b'XaX\n', locale=locale)
    run('utf8/equivalence', [r's/[[=é=]]/X/g'],
        E_ACUTE + b'a\n', b'Xa\n', locale=locale)
    run('utf8/alpha-class', [r's/[[:alpha:]]/!/g'],
        b'a1' + E_ACUTE + EMOJI + b'\n', b'!1!' + EMOJI + b'\n',
        locale=locale)
    run('utf8/upper-class', [r's/[[:upper:]]/!/g'],
        E_CAP + b'a' + E_ACUTE + b'\n', b'!a' + E_ACUTE + b'\n',
        locale=locale)
    run('utf8/lower-class', [r's/[[:lower:]]/!/g'],
        E_CAP + b'a' + E_ACUTE + b'\n', E_CAP + b'!!\n', locale=locale)
    run('utf8/digit-class', [r's/[[:digit:]]/!/g'],
        b'a1' + E_ACUTE + b'2\n', b'a!' + E_ACUTE + b'!\n', locale=locale)

    run('utf8/gnu-word-class', [r's/\w/X/g'],
        E_ACUTE + b' a_1-\n', b'X XXX-\n', mode='gnu', locale=locale)
    run('utf8/gnu-space-class', [r's/\s/X/g'],
        b'a' + NBSP + b'b c\n', b'aXbXc\n', mode='gnu', locale=locale)
    run('utf8/gnu-boundary', [r's/\b/!/g'],
        E_ACUTE + b'x ' + E_ACUTE + E_ACUTE + b'\n',
        b'!' + E_ACUTE + b'x! !' + E_ACUTE + E_ACUTE + b'!\n',
        mode='gnu', locale=locale)
    run('utf8/gnu-literal-fold', [r's/é/É/ig'],
        E_ACUTE + E_CAP + E_ACUTE + b'\n',
        E_CAP * 3 + b'\n', mode='gnu', locale=locale)
    run('utf8/gnu-repl-case', [r's/\(.*\)/\L\1/'],
        b'\xc3\x89\xc3\x80\xc3\x96\n',
        b'\xc3\xa9\xc3\xa0\xc3\xb6\n', mode='gnu', locale=locale)
    run('utf8/gnu-repl-upper', [r's/\(.*\)/\U\1/'],
        b'\xc3\xa9\xc3\xa0\xc3\xb6\n',
        b'\xc3\x89\xc3\x80\xc3\x96\n', mode='gnu', locale=locale)
    run('utf8/gnu-repl-title', [r's/\(.*\)/\u\1/'],
        b'\xc3\xa9\xc3\xa0\xc3\xb6 \xc3\x84BC\n',
        b'\xc3\x89\xc3\xa0\xc3\xb6 \xc3\x84BC\n',
        mode='gnu', locale=locale)

    run('utf8/gnu-incomplete-replacement', [b's/^/\\L\x9b\xfd\\\x80/'],
        b'\n', b'\x9b\xfd\x80\n', mode='gnu', locale=locale)
    # GNU mode treats a malformed byte as a non-character (dot/classes skip
    # it) and falls back per-expression for malformed pattern bytes.
    run('utf8/gnu-invalid-dot', [r's/./X/g'], b'a\xc8b\n', b'X\xc8X\n',
        mode='gnu', locale=locale)
    run('utf8/gnu-invalid-star', [r's/.*/[&]/g'], b'a\xc8b\n',
        b'[a]\xc8[b]\n', mode='gnu', locale=locale)
    run('utf8/gnu-invalid-class', [r's/[[:alpha:]]/!/g'], b'a\xc8b\n',
        b'!\xc8!\n', mode='gnu', locale=locale)
    run('utf8/gnu-invalid-alternatives', ['-E', r's/é|è|α|β/X/g'],
        b'\xc3a' + E_ACUTE + E_GRAVE + ALPHA + BETA + b'\xff',
        b'\xc3aXXXX\xff', mode='gnu', locale=locale)
    run('utf8/gnu-invalid-dot-scalars', [r's/./X/g'],
        b'a\xc8b ' + E_ACUTE + b' ' + EMOJI + b' \xc3\n',
        b'X\xc8XXXXXX\xc3\n', mode='gnu', locale=locale)
    run('utf8/gnu-invalid-alt-dot-capture',
        ['-E', r's/(é|β)(.)/[\2\1]/g'],
        E_ACUTE + b'\xc8 ' + BETA + b'\xff\n',
        E_ACUTE + b'\xc8 ' + BETA + b'\xff\n',
        mode='gnu', locale=locale)

    with tempfile.TemporaryDirectory(prefix='bsed regex ') as directory:
        script = Path(directory) / 'raw-utf8.sed'
        script.write_bytes(b's/\xce/X/\n')
        run('utf8/gnu-invalid-pattern', ['-f', str(script)], b'a\xceb\n',
            b'aXb\n', mode='gnu', locale=locale)

# Raw byte pattern in C locale via -f (includes high bytes and NUL data).
with tempfile.TemporaryDirectory(prefix='bsed regex ') as directory:
    script = Path(directory) / 'raw.sed'
    script.write_bytes(b's/\xff/X/g\n')
    run('bytes/raw-pattern', ['-f', str(script)], b'a\xff\xff\n', b'aXX\n',
        locale='C')

# ---------------------------------------------------------------------------
# Compile-error mapping must stay identical without regcomp.

PAREN_POSIX = (b'bsed: -e expression #1, line 1, column 3: '
               b'Unmatched ( or \\(\n'
               b'  1 | s/\\(a/x/\n'
               b'    |   ^\n')
for mode in ('posix', 'bsd'):
    fail('error/unmatched-paren', ['s/\\(a/x/'], PAREN_POSIX, mode=mode)
    fail('error/ere-unmatched-paren', ['-E', 's/(a/x/'],
         b'bsed: -e expression #1, line 1, column 3: Unmatched ( or \\(\n'
         b'  1 | s/(a/x/\n'
         b'    |   ^\n', mode=mode)
    fail('error/bad-range', ['s/[z-a]/x/'],
         b'bsed: -e expression #1, line 1, column 3: Invalid range end\n'
         b'  1 | s/[z-a]/x/\n'
         b'    |   ^\n', mode=mode)
    fail('error/bad-bound', ['s/a\\{3,2\\}/x/'],
         b'bsed: -e expression #1, line 1, column 3: '
         b'Invalid content of \\{\\}\n'
         b'  1 | s/a\\{3,2\\}/x/\n'
         b'    |   ^\n', mode=mode)
    fail('error/unmatched-brace', ['s/a\\{2/x/'],
         b'bsed: -e expression #1, line 1, column 3: Unmatched \\{\n'
         b'  1 | s/a\\{2/x/\n'
         b'    |   ^\n', mode=mode)
    fail('error/bad-backref', ['s/\\1/x/'],
         b'bsed: -e expression #1, line 1, column 3: '
         b'Invalid back reference\n'
         b'  1 | s/\\1/x/\n'
         b'    |   ^\n', mode=mode)
    fail('error/bad-class', ['s/[[:bogus:]]/x/'],
         b'bsed: -e expression #1, line 1, column 3: '
         b'Invalid character class name\n'
         b'  1 | s/[[:bogus:]]/x/\n'
         b'    |   ^\n', mode=mode)
    fail('error/leading-repeat', ['-E', 's/+a/x/'],
         b'bsed: -e expression #1, line 1, column 3: '
         b'Invalid preceding regular expression\n'
         b'  1 | s/+a/x/\n'
         b'    |   ^\n', mode=mode)
    fail('error/rhs-reference', ['-E', 's/(a)/\\2/'],
         b"bsed: -e expression #1, line 1, column 7: "
         b"invalid reference \\2 on 's' command's RHS\n"
         b'  1 | s/(a)/\\2/\n'
         b'    |       ^\n', mode=mode)

fail('error/gnu-unmatched-paren', ['s/\\(a/x/'],
     b'sed: -e expression #1, char 8: Unmatched ( or \\(\n', mode='gnu')
fail('error/gnu-bad-range', ['s/[z-a]/x/'],
     b'sed: -e expression #1, char 10: Invalid range end\n', mode='gnu')
fail('error/gnu-bad-bound', ['s/a\\{3,2\\}/x/'],
     b'sed: -e expression #1, char 13: '
     b'Invalid content of \\{\\}\n', mode='gnu')
fail('error/gnu-unmatched-brace', ['s/a\\{2/x/'],
     b'sed: -e expression #1, char 9: Unmatched \\{\n', mode='gnu')
fail('error/gnu-bad-backref', ['s/\\1/x/'],
     b'sed: -e expression #1, char 7: Invalid back reference\n', mode='gnu')
fail('error/gnu-bad-class', ['s/[[:bogus:]]/x/'],
     b'sed: -e expression #1, char 16: Invalid character class name\n',
     mode='gnu')
fail('error/gnu-leading-repeat', ['-E', 's/+a/x/'],
     b'sed: -e expression #1, char 7: '
     b'Invalid preceding regular expression\n', mode='gnu')
fail('error/gnu-rhs-reference', ['-E', 's/(a)/\\2/'],
     b"sed: -e expression #1, char 9: "
     b"invalid reference \\2 on 's' command's RHS\n", mode='gnu')
fail('error/gnu-too-big', ['-E', 's/a{32768}/b/'],
     b'sed: -e expression #1, char 13: Regular expression too big\n',
     mode='gnu')
fail('error/gnu-empty-modifier', ['s/a/a/;s//X/i'],
     b'sed: -e expression #1, char 13: '
     b'cannot specify modifiers on empty regexp\n', mode='gnu')
fail('error/gnu-class-syntax', ['s/[:space:]/x/'],
     b'sed: character class syntax is [[:space:]], not [:space:]\n',
     mode='gnu', status=4)
fail('error/posix-strict-repeat', ['--posix', 's/1**//'],
     b'sed: -e expression #1, char 7: '
     b'Invalid preceding regular expression\n', mode='gnu')
fail('error/posix-strict-backref', ['--posix', 's/\\1/x/'],
     b'sed: -e expression #1, char 7: Invalid back reference\n', mode='gnu')

# ---------------------------------------------------------------------------
# Streaming, bounded work, and repeated-record throughput.

for mode in ('posix', 'gnu', 'bsd'):
    stream('stream/substitute',
           ['-n', r's/\(a\)\(b\)/\2\1/p'],
           b'ab\nab', b'ba\n', b'\n', b'ba\nba\n', mode=mode)

long_match = b'a' * 16383 + b'b\n'
long_miss = b'a' * 16384 + b'\n'
for mode in ('posix', 'gnu', 'bsd'):
    run('bounded/long-match', [r's/\(a*\)\1b/X/'], long_match, b'aX\n',
        mode=mode, timeout=5)
    run('bounded/long-miss', [r's/\(a*\)\1b/X/'], long_miss, long_miss,
        mode=mode, timeout=5)
    run('bounded/budget', [r's/^\(a*a*a*a*a*a*\)\1$/X/'],
        b'a' * 63 + b'\n', b'', mode=mode, status=1,
        stderr=b'bsed: regular expression exceeded backtracking limit\n',
        timeout=5)

# Long near-misses must not turn regular patterns into budget errors.
near = b'a' * 30000 + b':x\n'
run('linear/promote', ['-E', r's/([a-z]+):([0-9]+)/\2=\1/g'],
    near + b'abc:12 x:1', near + b'12=abc 1=x')
run('linear/alt-promote', ['-E', r's/(a|z)a*b/[\1]/g'],
    b'a' * 30000 + b' zab', b'a' * 30000 + b' [z]')
# Exhaust the budget after the first match, then reuse the expression
# across records. Check both sides of the fallback, including the last byte.
for mode in ('posix', 'gnu', 'bsd'):
    run('linear/late-exhaustion', ['-E', r's/(a|z)a*b/[\1]/g'],
        b'ab ' + near + b'zab ab', b'[a] ' + near + b'[z] [a]', mode=mode)
    run('linear/alternating-encoding', ['-E', r's/(a|b)(.)[0-9]+/\2=\1/g'],
        'ax1 by2\nax1 bé2\nax3 by4'.encode(), 'x=a y=b\nx=a é=b\nx=a y=b'.encode(),
        mode=mode, locale='en_US.UTF-8')
    run('linear/alternating-validity', ['-E', r's/(é|β)(.)/\2\1/g'],
        b'\xff' + 'éxβy\néxβy\n'.encode() + b'\x80' + 'βyéx'.encode(),
        b'\xff' + 'xéyβ\nxéyβ\n'.encode() + b'\x80' + 'yβxé'.encode(),
        mode=mode, locale='en_US.UTF-8')
run('linear/alt-dense', ['-E', r's/(a|absent)/x/g'], b'a' * 80000, b'x' * 80000)
run('linear/scalar-dense', ['-E', r's/(a|b)(.)/\2/g'], b'ab' * 80000, b'b' * 80000,
    locale='C.UTF-8')
run('linear/dot-miss', ['-E', 's/a.*[0-9]/X/'], near, near)
# The literal loop must set the last RE even on a miss. Escaped and
# numbered replacements still use the full expansion and counting rules.
run('literal/miss-then-reuse', ['s/ab/q/;s/zz/x/g;s//bad/'], b'abab', b'qab')
run('literal/hit-then-reuse', ['s/a/xx/;s//y/g'], b'aaa', b'xxyy')
run('literal/nonoverlap-empty-rhs', ['s/aa//g'], b'aaaaa\naaaa', b'a\n')
run('literal/escaped-rhs', [r's/ab/\&-&/g'], b'abab', b'&-ab&-ab')
run('literal/numbered-global', ['s/aa/x/2g'], b'aaaaaaa', b'aaxxa', mode='gnu')
run('ere/one-digit-backreference', ['-E', r's/(a|b)\10/X/g'], b'aa0 bb0', b'X X')
run('ere/literal-opening-brace', ['-E', 's/a{z}/X/'], b'a{z}', b'X')
run('ere/reluctant-repeat', ['-E', 's/a+?/X/g'], b'aaa', b'XXX')
run('ere/longest-alternate-ref', ['-E', r's/(a|aa)\1/[\1]/g'],
    b'xaaaa aa', b'x[aa] [a]', mode='gnu')
run('ere/capture-word-context', ['-E', r's/(ab\b)|(ab)/[\1|\2]/g'],
    b'abcd ab', b'[|ab]cd [ab|]', mode='gnu')
run('ere/capture-nonboundary', ['-E', r's/(a\B)/[\1]/g'],
    b'aaa', b'[a][a]a', mode='gnu')
run('ere/capture-end-context', ['-E', r's/(a$)|(a)/[\1|\2]/g'],
    b'ab a', b'[|a]b [a|]')
run('gnu/mixed-anchors', ['-E', r'N;s/\`b|^c/X/gM'], b'a\nb\n', b'a\nb\n', mode='gnu')

lines = 20000
run('speed/ere-capture', ['-E', r's/([a-z]+):([0-9]+)/\2=\1/'],
    b'a:1\n' * lines, b'1=a\n' * lines, timeout=5)
lines = 5000
run('speed/backref-records', [r's/\(a*\)\(a*\)\1$/[&]/'],
    b'aaaa\n' * lines, b'[aaaa]\n' * lines, timeout=5)

note = '' if skipped == 0 else ' (UTF-8 section skipped: no locale)'
print(f'passed {count} regex regression cases ({sed}){note}')
