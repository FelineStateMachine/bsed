"""GNU script execution is explicit, forbidden in --sandbox and never implicit."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

editor = Path(sys.argv[1]).resolve()
count = 0


def check(args, data=b'in\n', want=b'', status=0, message=b'', mode='gnu'):
    global count
    p = subprocess.run([editor, *args], input=data, capture_output=True, timeout=5,
                       env={'PATH': '/usr/bin:/bin', 'LC_ALL': 'C', 'BSED_MODE': mode})
    if p.returncode != status or p.stdout != want or message not in p.stderr:
        raise AssertionError((args, p.returncode, p.stdout[:100], p.stderr, want[:100]))
    count += 1


with tempfile.TemporaryDirectory(prefix='bsed gnu ') as directory:
    os.chdir(directory)
    check(['e printf abc'], want=b'abcin\n')
    check(['-n', 'e printf a\\\nprintf b'], want=b'ab')
    check(['e'], b'printf answer\n', b'answer\n')
    check(['e'], b'printf "a\\nb\\n\\n"\n', b'a\nb\n\n')
    check(['-z', 'e'], b'printf "a\\000b\\000"\0', b'a\0b\0')
    check(['e'], b"printf '\xff'\n", b'\xff\n')
    check(['s/.*/printf hi/ep'], want=b'hi\nhi\n')
    check(['s/.*/printf hi/pe'], want=b'printf hi\nhi\n')
    check(['s/.*/printf hi/e'], b'input', b'hi')
    check(['s/no/touch unwanted/e'], want=b'in\n')
    check(['-n', 's/.*/printf x/ew result'])
    assert Path('result').read_bytes() == b'x\n'
    check(['e'], b'touch unwanted\x00extra\n', status=2, message=b'NUL')
    for mode in ['posix', 'bsd']:
        check(['e touch unwanted'], mode=mode, status=1)
        check(['s/.*/touch unwanted/e'], mode=mode, status=1)
    for script in ['e', 'e touch unwanted', 's/.*/touch unwanted/e', 's/i/X/w unwanted',
                   'w unwanted', 'W unwanted', 'r file', 'R file', '0r file', '2{e touch unwanted\n}']:
        check(['--sandbox', script], b'touch unwanted\n', status=1, message=b'disabled in sandbox mode')
    check(['--sandbox', 's/i/o/'], want=b'on\n')
    assert not Path('unwanted').exists()
    check(['-i', '='], status=4, message=b'no input files')
    check(['-i', 's//x/', 'result'], status=1, message=b'no previous regular expression')
    assert Path('result').read_bytes() == b'x\n'
    # Source locations, strict mode, control escapes and queued output.
    check(['-e', 'p', '-e', r'/\1/p'], status=1,
          message=b'expression #2, char 4: Invalid back reference')
    check(['--posix', 's/1**//'], status=1, message=b'Invalid preceding regular expression')
    check(['--posix', '-e', 'i\\', '-e', 'foo'], status=1, message=b'incomplete command')
    check(['--posix', r'a\text\x21'], want=b'in\ntext!\n')
    check(['--posix', r's/i/\1/'], want=b'n\n')
    check(['--posix', r's/\t[\t]\t/X/'], b'\tt\t\n', b'X\n', message=b'not portable')
    check(['-n', '2,+' + '4' * 40 + 'p'], b'a\nb\nc\n', b'b\nc\n')
    check(['-z', 'N;N;s/^/X/g;s/^/X/mg;s/$/Y/g;s/$/Y/mg'], b'a\0b\0c\0', b'XXaY\0XbY\0XcYY\0')
    check(['-zE', r'N;s/(.)$/[\1]/mg'], b'a\0b\0', b'[a]\0[b]\0')
    check(['e\\'], b'printf hi\n', b'hi\n')
    check(['a\\'], b'hello', b'hello\n')
    check([r'a hello\c'], b'hello', b'hello\nhelloJ')
    check(['w /dev/stdout'], b'a', b'aa')
    check(['r missing'], b'a', b'a\n')
    for script in [r's/b/\c\d/', r's/\c\d/x/', r'y/a/\c\d/', r'a foo\c\d']:
        check([script], status=1, message=b'recursive escaping')
    check(['-E', 's/a{1}*/X/'], b'aaa', b'X')
    check([r'/l\{1,2}/p'], status=1, message=b'Unmatched \\{')
    # Larger than Darwin RE_DUP_MAX: native counted repetition and capture
    # must preserve numbering for subsequent expressions.
    check(['-E', r's/(a{1024})\W+/[\1]/;s/b/B/'], b'a' * 1024 + b'!!b', b'[' + b'a' * 1024 + b']B')
    check(['-E', 's/a{32768}/b/'], status=1, message=b'Regular expression too big')
    check(['--sandbox', '-e', 'w unwanted', '-e', 'e touch unwanted'], status=1,
          message=b'expression #1, char 1: e/r/w commands disabled')
    Path('original').write_bytes(b'touch unwanted\0extra\n')
    check(['-i.bak', 'e', 'original'], status=2, message=b'NUL')
    assert Path('original').read_bytes() == b'touch unwanted\0extra\n'
    assert not Path('original.bak').exists() and not Path('unwanted').exists()
    assert not list(Path('.').glob('.bsed-*'))
    # GNU R/W: shared per-file cursors, raw terminators, and first-line writes
    # including pending newlines and /dev/stdout ordering.
    Path('rsrc').write_bytes(b'one\ntwo\nthree\nfour\n')
    check(['-n', '-e', 'R rsrc', '-e', 'R rsrc'], b'a\nb\n', b'one\ntwo\nthree\nfour\n')
    check(['-n', '-e', 'R rsrc'], b'x\n', b'one\n')
    Path('runterminated').write_bytes(b'one\ntwo')
    check(['-n', '-e', 'R runterminated'], b'a\nb\nc\n', b'one\ntwo')
    block = b'a' * 65535 + b'\n\n' + b'b' * 131072 + b'\xff'
    Path('rblocks').write_bytes(block)
    check(['-n', 'R rblocks'], b'1\n2\n3\n4', block)
    check(['R rblocks'], b'last', b'last\n' + block[:65536])
    Path('rempty').write_bytes(b'')
    check(['R rempty'], b'last', b'last')
    Path('rzero').write_bytes(b'one\0two\0')
    check(['-z', '-n', '-e', 'R rzero'], b'a\0b\0', b'one\0two\0')
    check(['-e', 'R missing'], b'a\n', b'a\n')
    Path('ra').write_bytes(b'1\n2\n')
    Path('rb').write_bytes(b'3\n4\n')
    check(['-n', '-e', 'R ra', '-e', 'R rb'], b'x\ny\n', b'1\n3\n2\n4\n')
    check(['-s', '-n', '-e', 'R rsrc'], b'z\n', b'one\n')
    check(['-n', '-e', 'W wout', '-e', 'N', '-e', 'W wout'], b'a\nb\nc\nd\n', b'')
    assert Path('wout').read_bytes() == b'a\na\nc\nc\n'
    check(['-n', '-e', 'W wunterminated'], b'a', b'')
    assert Path('wunterminated').read_bytes() == b'a'
    check(['-n', '-e', 'N', '-e', 'W wsplit'], b'a\nb', b'')
    assert Path('wsplit').read_bytes() == b'a\n'
    check(['-n', '-e', 'N', '-e', 'W /dev/stdout', '-e', 'P'], b'a\nb\nc', b'a\na\n')
    check(['-e', 'N', '-e', 'W /dev/stdout'], b'a\nb', b'a\na\nb')
    check(['-z', '-n', '-e', 'W /dev/stdout', '-e', 'p'], b'ab\0cd\0', b'ab\0ab\0cd\0cd\0')
print(f'passed {count} GNU compatibility and sandbox cases')
