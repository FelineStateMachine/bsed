"""Run the pinned BusyBox and Toybox sed scripts with a Bash 3 compatible adapter."""

import hashlib
import json
import os
from pathlib import Path
import select
import shutil
import signal
import subprocess
import sys
import tempfile


# Raw GitHub paths, SHA-256 digests and expected number of active calls.
SOURCES = {
    'busybox': (
        'mirror/busybox/371fe9f71d445d18be28c82a2a6d82115c8af19d/testsuite/sed.tests',
        '16f23def9a2237e95211d761882b6cbc0d51f995fc79603352c7a5f6ab9d8ee1', 96),
    'toybox': (
        'landley/toybox/887dc6590e76e48f0f0d114730883ca2a3631cde/tests/sed.test',
        '3b39894ae78535933b41efd508f894e10d3aa7fc89d6d4b6e3dc9c9bd9d1b619', 111),
}


def fetch(cache, source, digest):
    path = cache / Path(source).name
    if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        data = subprocess.check_output([
            'curl', '-fsSL', '--retry', '2', '--max-time', '30',
            'https://raw.githubusercontent.com/' + source], timeout=120)
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f'bad SHA-256 for {source}')
        path.write_bytes(data)
    return path


# Leave quoting, escape expansion, setup and teardown to the original scripts.
# Synchronize at each testing() so Python can time out an entire pipeline without
# losing the remaining cases. Include toyonly and the normally SKIP=1 benchmark.
ADAPTER = r'''
FAILCOUNT=0
export ECHO=echo
toyonly() { "$@"; }
testcmd() { testing "${1:-$2}" "sed $2" "$3" "$4" "$5"; }
testing() {
    [[ $# == 5 ]] || exit 2
    printf '%s' "${1:-$2}" > name || exit 2
    printf '%s' "$2" > command || exit 2
    echo -n${RAW-e} "$3" > expected || exit 2
    if [[ $suite == busybox || -n $4 ]]; then
        echo -n${RAW-e} "$4" > input || exit 2
    fi
    echo -n${RAW-e} "$5" > stdin || exit 2
    echo ready
    read -r reply || exit 2
    rm -f input
}
'''


def run_case(work, env, suite):
    name = (work / 'name').read_text()
    cmd = (work / 'command').read_text()
    expected = (work / 'expected').read_bytes()
    data = (work / 'stdin').read_bytes()
    # macOS lacks timeout and sha1sum. Apply the same deadline and digest here.
    benchmark = cmd == "timeout 20 sed 's/x/y/g' | sha1sum"
    if benchmark:
        cmd = "sed 's/x/y/g'"
    limit = 20 if benchmark else 5
    result = dict(suite=suite, name=name, status='pass')
    if 'seq ' in cmd and not shutil.which('seq', path=env['PATH']):
        return dict(result, status='skip', detail='platform lacks seq')
    with subprocess.Popen(['/bin/bash', '-c', cmd], cwd=work, env=env,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, start_new_session=True) as proc:
        try:
            actual, err = proc.communicate(data, timeout=limit)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.communicate()
            return dict(result, status='timeout', detail=f'{limit}s: {cmd}')
    if benchmark:
        actual = hashlib.sha1(actual).hexdigest().encode() + b'  -\n'
    # Both harnesses compare stdout, not exit status, except Toybox's signal check.
    rc = proc.returncode
    if actual != expected or (suite == 'toybox' and (rc < 0 or rc > 128)):
        result.update(status='fail', detail=(
            f'{cmd} (exit {rc}); expected {expected[:512]!r}, got {actual[:512]!r}'
            f'; stderr {err[:512]!r}'))
    return result


def run_suite(binary, root, suite, script, count):
    results = []
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        work = Path(tmp)
        (work / 'sed').symlink_to(binary)
        # BusyBox sources this file. Toybox normally gets the functions from its driver.
        (work / 'testing.sh').touch()
        env = dict(PATH='./:/usr/bin:/bin', LC_ALL='C', suite=suite, ECHO='echo')
        with subprocess.Popen(['/bin/bash', '-c', ADAPTER + '\nsource "$1"',
                               'driver', script], cwd=work, env=env,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as driver:
            try:
                while select.select([driver.stdout], [], [], 15)[0]:
                    line = driver.stdout.readline()
                    if not line:
                        break
                    if line != b'ready\n':
                        raise RuntimeError(f'unexpected driver output: {line!r}')
                    results.append(run_case(work, env, suite))
                    driver.stdin.write(b'next\n')
                    driver.stdin.flush()
                else:
                    raise TimeoutError(f'{suite} driver stalled')
                if driver.wait(timeout=5) or len(results) != count:
                    raise RuntimeError(f'{suite} driver failed: {len(results)}/{count} cases')
            finally:
                if driver.poll() is None:
                    driver.kill()
    return results


def main(binary, cache, reports, _reference):
    if not binary.is_file() or not os.access(binary, os.X_OK):
        raise ValueError(f'not executable: {binary}')
    cache = cache / 'small'
    root = reports / 'small'
    for directory in (cache, root):
        directory.mkdir(parents=True, exist_ok=True)
    results = []
    for suite, (source, digest, count) in SOURCES.items():
        script = fetch(cache, source, digest)
        results.extend(run_suite(binary, root, suite, script, count))
    (reports / 'small.json').write_text(json.dumps(results, indent=2) + '\n')


if __name__ == '__main__':
    main(*map(Path, sys.argv[1:]))
