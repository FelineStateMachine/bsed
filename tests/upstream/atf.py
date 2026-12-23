"""Run FreeBSD sed TAP and ATF tests and NetBSD t_sed without installing ATF."""
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile

FREE = 'freebsd/freebsd-src/b67b3baf374121e8593639e5ec92858962b53f97/'
NET = 'NetBSD/src/9989c62210df0ff198c015d9e60e09242c517460/'
MULTI = ['1.4.1'] + [f'{i}.{j}' for i, n in enumerate(
    (18, 23, 4, 8, 8, 6, 8, 23, 31), 1) for j in range(1, n + 1)]
LEGACY = 'G P psl bcb y sg s3 s4 s5 c0 c1 c2 c3 b2a icase1 icase2 icase3 icase4 hanoi math not'


def sources(cache):
    files = {'regress.m4': FREE + 'usr.bin/tests/regress.m4'}
    for folder, prefix in [('netbsd', NET + 'tests/'), ('freebsd', FREE + 'contrib/netbsd-tests/')]:
        for name in ('t_sed.sh', 'd_c2048.in'):
            files[folder + '/' + name] = prefix + 'usr.bin/sed/' + name
    names = 'sed2_test.sh multi_test.sh inplace_race_test.sh legacy_test.sh regress.sh regress.in math.sed hanoi.sed'.split()
    names += [f'regress.{n}.out' for n in LEGACY.split()]
    names += ['regress.multitest.out/' + n for n in MULTI]
    for name in names:
        files['freebsd/' + name] = FREE + 'usr.bin/sed/tests/' + name

    def fetch(name):
        path = cache / name
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            url = 'https://raw.githubusercontent.com/' + files[name]
            with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
                download = Path(tmp) / 'download'
                subprocess.run(['curl', '-q', '-fsSL', '--max-time', '25', '--retry', '2',
                                '-o', download, url], check=True, timeout=85)
                os.replace(download, path)
        return path.read_bytes()

    # Pin the entire manifest, including paths and every expected output.
    digest = hashlib.sha256()
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        for name, data in zip(sorted(files), pool.map(fetch, sorted(files))):
            digest.update(name.encode() + b'\0' + hashlib.sha256(data).digest())
    if digest.hexdigest() != '86e2a8d60e36698f7521374bcc463ef7ab0e43ce5021278704dec9d63d8e0b12':
        raise ValueError(f'bad SHA256 ({digest.hexdigest()}); clear {cache} and retry')


# Only the atf-sh operations used by these two revisions. Keep outputs in
# files: command substitution would discard trailing line feeds. FreeBSD's
# Makefile strips the PR bin/28126 expected failure from its NetBSD import.
ATF = r'''
atf_test_case() { :; }
atf_expect_fail() { [ "$1" = "PR bin/28126" ] || exit 2; }
atf_get_srcdir() { echo src; }
check_stream() {
    case "$1" in
        empty) [ ! -s "$2" ] ;;
        not-empty) [ -s "$2" ] ;;
        ignore) : ;;
        file:*) cmp -s "${1#*:}" "$2" ;;
        save:*) cp "$2" "${1#*:}" ;;
        inline:*) printf '%b' "${1#*:}" >.expected; cmp -s .expected "$2" ;;
        match:*) grep -Eq "${1#*:}" "$2" ;;
        *) exit 2 ;;
    esac
}
atf_check() {
    local out=empty err=empty want=exit:0 rc=0
    while :; do
        case "$1" in
            -s) want=$2; shift 2 ;;
            -o) out=$2; shift 2 ;;
            -e) err=$2; shift 2 ;;
            -x) shift; set -- /bin/bash -c "$1"; break ;;
            *) break ;;
        esac
    done
    "$@" >.out 2>.err || rc=$?
    if { [ "$want" = "exit:$rc" ] || { [ "$want" = not-exit:0 ] && [ "$rc" -ne 0 ]; }; } &&
       check_stream "$out" .out && check_stream "$err" .err; then return 0; fi
    printf 'expected %s stdout=%s stderr=%s, got exit:%s: %s\n' "$want" "$out" "$err" "$rc" "$*" >&2
    cat .err >&2
    exit 1
}
'''


def run(work, script, log, seconds=10):
    # A private PATH with no fallback to system sed, including in -x shells.
    env = dict(PATH=str(work.parent / 'bin'), LC_ALL='C', SRCDIR='src', SED='sed')
    with log.open('wb') as output:
        proc = subprocess.Popen(['/bin/bash', '-c', 'ulimit -f 16384\n' + script],
                                env=env, cwd=work, stdin=subprocess.DEVNULL, stdout=output,
                                stderr=subprocess.STDOUT, start_new_session=True)
        try:
            return proc.wait(timeout=seconds)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            return None


def result(suite, name, status, detail=''):
    return dict(suite=suite, name=name, status=status, detail=detail[:400])


def atf(root, cache, logs, suite, script):
    src = cache / suite
    for case in re.findall(r'^\s*atf_add_test_case (\w+)', (src / script).read_text(), re.M):
        name = script[:-3] + '/' + case
        if case == 'bracket_y':
            # atf_check ... echo ... | sed ... checks echo, not sed. Even
            # moving the check gives zxy\n for the asserted zyx.
            yield result(suite, name, 'skip', 'upstream atf_check outside pipeline checks echo, not sed')
            continue
        with tempfile.TemporaryDirectory(dir=root) as directory:
            work = Path(directory)
            (work / 'src').symlink_to(src)
            log = logs / f'{suite}-{script}-{case}.log'
            rc = run(work, ATF + f'\n. src/{script}\n{case}_body', log)
            status = {0: 'pass', 1: 'fail', None: 'timeout'}.get(rc, 'error')
            yield result(suite, name, status, log.read_text(errors='replace').strip())


def multi(work, src):
    script = (src / 'multi_test.sh').read_text()
    # 7.7 writes both A and a. Check the generated commands before use,
    # then number only their destinations in C glob order for macOS APFS.
    words = Path('/usr/share/dict/words')
    data = b''.join(words.read_bytes().splitlines(True)[:200]) if words.exists() else b''
    if hashlib.sha256(data).hexdigest() != 'd42bd0d31f169c1ad5caa04cd24c22d0f447897464149b87ea32e18b9ceaab73':
        return re.sub(r"mark '7.7'.*?mark '7.8'", "mark '7.7'\nmark '7.8'", script, flags=re.S), True
    (work / 'words').write_bytes(data)
    script = script.replace('DICT=/usr/share/dict/words', 'DICT=words')
    names = data.decode('ascii').splitlines()
    ranks = {word: i for i, word in enumerate(sorted(names))}
    (work / 'original').write_text(''.join(f's/^/{w}/w tmpdir/{w}\n' for w in names))
    (work / 'numbered').write_text(''.join(f's/^/{w}/w tmpdir/{ranks[w]:03}\n' for w in names))
    return script.replace('$SED -f script1 lines1\n\tcat tmpdir/*',
                          'cmp -s original script1 && $SED -f numbered lines1\n\tcat tmpdir/*'), False


def tap(root, src, logs, group):
    work = root / group
    work.mkdir()
    (work / 'src').symlink_to(src)
    skip_dict = False
    if group == 'legacy':
        # Same expansion as legacy_test.sh; use bash for BSD echo -n.
        script = subprocess.check_output(['/usr/bin/m4', src.parent / 'regress.m4', src / 'regress.sh'],
                                         timeout=10, text=True)
        expected = LEGACY.split() + [f'inplace{i}' for i in range(1, 6)]
    elif group == 'multi':
        script, skip_dict = multi(work, src)
        script = script.replace('SRCDIR=$(dirname $0)', 'SRCDIR=src')
        expected = MULTI
    else:
        script = (src / 'inplace_race_test.sh').read_text()
        expected = ['inplace_race']
    log = logs / f'{group}.log'
    rc = run(work, script, log, 30)
    output = log.read_text(errors='replace')
    found = re.findall(r'^(not ok|ok) (?:-|\d+) ([\w.]+)', output, re.M)
    if rc is not None and (sorted(n for _, n in found) != sorted(expected) or
                           f'1..{len(expected)}\n' not in output):
        raise RuntimeError(f'incomplete TAP output: {log}')
    marks = {name: mark for mark, name in found}
    for case in expected:
        status = {'ok': 'pass', 'not ok': 'fail', None: 'timeout'}[marks.get(case)]
        detail = '' if status == 'pass' else log.name
        if case == '7.7' and skip_dict:
            status, detail = 'skip', 'needs matching BSD /usr/share/dict/words'
        # The upstream glob watcher reports success even if every sed failed.
        if case == 'inplace_race' and status == 'pass' and not (work / 'file9.prev').exists():
            status, detail = 'fail', 'no .prev backup; race not exercised'
        yield result('freebsd', group + '/' + case, status, detail)


def main(binary, cache_root, report, reference):
    cache = cache_root / 'atf'
    logs = report / 'atf'
    logs.mkdir(parents=True, exist_ok=True)
    sources(cache)
    results = []
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        tools = root / 'bin'
        tools.mkdir()
        if not os.access(binary, os.X_OK):
            raise ValueError(f'not executable: {binary}')
        (tools / 'sed').symlink_to(binary)
        for cmd in 'awk cat cmp cp diff expr grep head hexdump jot ln mkdir rm seq stat tee tr wc'.split():
            (tools / cmd).symlink_to(shutil.which(cmd, path='/usr/bin:/bin'))
        for suite, script in [('freebsd', 'sed2_test.sh'), ('freebsd', 't_sed.sh'), ('netbsd', 't_sed.sh')]:
            results.extend(atf(root, cache, logs, suite, script))
        for group in ('legacy', 'multi', 'race'):
            results.extend(tap(root, cache / 'freebsd', logs, group))
    (report / 'atf.json').write_text(json.dumps(results, indent=2) + '\n')


if __name__ == '__main__':
    main(*map(Path, sys.argv[1:]))
