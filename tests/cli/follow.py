"""Focused CLI regressions for GNU --follow-symlinks and safe -i handling."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sed = Path(sys.argv[1]).resolve()
count = 0


def run(args, data=b'', mode='gnu', status=0):
    global count
    p = subprocess.run([sed, *args], input=data, capture_output=True, timeout=5,
                       env={'LC_ALL': 'C', 'BSED_MODE': mode, 'PATH': os.environ['PATH']})
    if p.returncode != status:
        raise AssertionError((args, p.returncode, status, p.stderr, p.stdout))
    count += 1
    return p


with tempfile.TemporaryDirectory(prefix='bsed follow ') as directory:
    root = Path(directory)
    os.chdir(root)

    # Default remains a refusal: neither link nor target changes.
    (root / 'a').write_bytes(b'one\n')
    (root / 'la1').symlink_to('a')
    (root / 'la2').symlink_to('la1')
    for mode, flags in [('gnu', ['-i']), ('bsd', ['-i', ''])]:
        p = run([*flags, 's/one/ONE/', 'la1'], mode=mode, status=4)
        assert (root / 'la1').is_symlink() and (root / 'la1').readlink() == Path('a')
        assert (root / 'a').read_bytes() == b'one\n'
        assert p.stdout == b'' and p.stderr and not list(root.glob('.bsed-*'))
        assert b'symbolic link' in p.stderr
        if mode == 'gnu':
            assert b'--follow-symlinks' in p.stderr
        else:
            assert b'--follow-symlinks' not in p.stderr
    # Directory diagnostics stay put and do not suggest following symlinks.
    (root / 'dir').mkdir()
    p = run(['-i', 's/one/ONE/', 'dir'], mode='gnu', status=4)
    assert b'not a regular file' in p.stderr and b'--follow-symlinks' not in p.stderr
    p = run(['-i', '', 's/one/ONE/', 'dir'], mode='bsd', status=4)
    assert p.stderr and b'--follow-symlinks' not in p.stderr and b'symbolic link' not in p.stderr

    # GNU F resolves one or several levels, including absolute targets, and
    # prints each resolved operand. --follow-symlinks leaves stdin alone.
    assert run(['-n', 'F', 'la1']).stdout == b'la1\n'
    assert run(['-n', '--follow-symlinks', 'F', 'la1']).stdout == b'a\n'
    assert run(['-n', '--follow-symlinks', 'F', 'la2']).stdout == b'a\n'
    assert run(['--follow-symlinks', '-n', 'F', 'la1', 'la2']).stdout == b'a\na\n'
    abs_target = root / 'a'
    (root / 'la-abs').symlink_to(abs_target)
    assert run(['-n', '--follow-symlinks', 'F', 'la-abs']).stdout == \
        f'{abs_target}\n'.encode()
    assert run(['--follow-symlinks', 's/a/d/'], data=b'abc\n').stdout == b'dbc\n'

    # A missing path or a symlink loop reports a readlink/follow error.
    p = run(['--follow-symlinks', 'F', 'missing'], status=4)
    assert b'readlink' in p.stderr and p.stdout == b''
    (root / 'loop').symlink_to('loop')
    p = run(['--follow-symlinks', '-i', 's/x/y/', 'loop'], status=4)
    assert b'follow symlink' in p.stderr
    assert (root / 'loop').is_symlink()

    # Relative targets in a subdirectory and long targets resolve to the real
    # file; the link survives and permissions come from the target.
    (root / 'sub').mkdir()
    (root / 'real').write_bytes(b'old\n')
    (root / 'real').chmod(0o640)
    (root / 'sub' / 'rel').symlink_to('../real')
    run(['--follow-symlinks', '-i', 's/old/new/', 'sub/rel'])
    assert (root / 'sub' / 'rel').is_symlink() and (root / 'sub' / 'rel').readlink() == Path('../real')
    assert (root / 'real').read_bytes() == b'new\n'
    assert (root / 'real').stat().st_mode & 0o777 == 0o640

    long_dir = root / ('d/' * 64)
    long_dir.mkdir(parents=True)
    target = long_dir / 'file'
    target.write_bytes(b'x\n')
    (root / 'long1').symlink_to('long2')
    (root / 'long2').symlink_to(target.relative_to(root))
    run(['-i', '--follow-symlinks', 's/x/y/', 'long1'])
    assert (root / 'long1').is_symlink() and (root / 'long2').is_symlink()
    assert target.read_bytes() == b'y\n'

    # GNU names the backup after the resolved target, not the operand link.
    (root / 'bt').write_bytes(b'before\n')
    (root / 'bl').symlink_to('bt')
    run(['-i.bak', '--follow-symlinks', 's/before/after/', 'bl'])
    assert (root / 'bl').is_symlink() and (root / 'bl').readlink() == Path('bt')
    assert (root / 'bt').read_bytes() == b'after\n'
    assert (root / 'bt.bak').read_bytes() == b'before\n'
    assert not (root / 'bl.bak').exists()

    # A dangling link fails before creating a temp file or touching the link.
    (root / 'dangling').symlink_to('absent')
    p = run(['-i', '--follow-symlinks', 's/a/b/', 'dangling'], status=4)
    assert p.stderr and (root / 'dangling').is_symlink()
    assert not list(root.glob('.bsed-*'))

    # Use an explicit e command as a deterministic hook between opening
    # and committing. Swapping an intermediate link cannot redirect either
    # the edited file or its backup to the new parent.
    (root / 'original').mkdir()
    (root / 'other').mkdir()
    (root / 'parent').symlink_to('original')
    (root / 'original/file').write_bytes(b'old')
    (root / 'other/file').write_bytes(b'untouched')
    run(['-i.bak', 'e rm parent && ln -s other parent\ns/old/new/', 'parent/file'])
    assert (root / 'parent').readlink() == Path('other')
    assert (root / 'original/file').read_bytes() == b'new'
    assert (root / 'original/file.bak').read_bytes() == b'old'
    assert (root / 'other/file').read_bytes() == b'untouched'
    assert not (root / 'other/file.bak').exists()

    # Refuse both an in-place modification and an inode replacement. A
    # failed commit must leave the writer's result and prior backup intact.
    for change in ('printf changed > edited', 'printf changed > fresh && mv fresh edited'):
        (root / 'edited').write_bytes(b'old\n')
        (root / 'edited.bak').write_bytes(b'prior')
        p = run(['-i.bak', 'e ' + change, 'edited'], status=2)
        assert p.stderr and not p.stdout
        assert (root / 'edited').read_bytes() == b'changed'
        assert (root / 'edited.bak').read_bytes() == b'prior'
        assert not list(root.rglob('.bsed-*'))

    # The option is GNU-only; other dialects refuse it.
    for mode in ('posix', 'bsd'):
        run(['--follow-symlinks', 'p', 'a'], mode=mode, status=1)

print(f'passed {count} follow-symlink cases')
