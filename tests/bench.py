"""Interleaved release CLI comparison. No downloads; see docs/performance.md."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import signal
import statistics
import subprocess as sp
import sys
import tempfile
import time

from upstream import gnu

ROOT = Path(__file__).resolve().parents[1]
MIB = 1 << 20
UTF8 = 'en_US.UTF-8'
# name, arguments, fixture, locale, GNU-only. No editor-specific script rewrites.
CASES = [
    ('startup', ['-n', '1p'], 'tiny', 'C', False),
    ('copy', [''], 'rows', 'C', False),
    ('delete', ['d'], 'rows', 'C', False),
    ('sub', ['s/abc/xyz/g'], 'rows', 'C', False),
    ('miss', ['s/missing/xyz/g'], 'rows', 'C', False),
    ('ere', ['-E', r's/([a-z]+):([0-9]+)/\2=\1/g'], 'rows', 'C', False),
    # Pairs with matching output: fixed alternatives and a variable branch
    # which still exercises the general matcher and its capture pass.
    ('ere-alt', ['-E', r's/(alpha|beta):([0-9]+)/\2=\1/g'], 'rows', 'C', False),
    ('ere-branch', ['-E', r's/(alpha|be[a-z]+):([0-9]+)/\2=\1/g'], 'rows', 'C', False),
    ('utf8-ere', ['-E', r's/(é|β)(.)/\2\1/g'], 'utf8', UTF8, False),
    ('utf8-branch', ['-E', r's/(é|β+)(.)/\2\1/g'], 'utf8', UTF8, False),
    ('backref', [r's/\(a.*\)\1/z/'], 'rows', 'C', False),
    ('hold', ['h;s/alpha/A/;x;G'], 'rows', 'C', False),
    ('exchange', ['-n', 'x;x;x;x;x;x;x;x;x;x;x;x;x;x;x;x;x;x;x;x;p'], 'rows', 'C', False),
    ('range', ['-n', '/^start/,/^end/p'], 'rows', 'C', False),
    ('translate', ['y/abc/ABC/'], 'rows', 'C', False),
    ('ascii-y', ['y/abc/ABC/'], 'rows', UTF8, False),
    ('unicode', ['y/éaβ/αBç/'], 'utf8', UTF8, False),
    ('long', ['s/needle/hit/g'], 'long', 'C', False),
    ('binary', ['s/abc/q/g'], 'binary', 'C', True),
    ('nul', ['-z', 's/abc/q/g'], 'nul', 'C', True),
    ('read', ['-n', 'R extra'], 'rows', 'C', True),
    ('write', ['-n', 'W result'], 'rows', 'C', True),
]


# Put the same exceptional record first or last. Only its position changes:
# a slow first record must not make all subsequent records slow.
TAIL = []
for prefix, script, locale in [
    ('scalar', r's/(é|β)(.)/\2\1/g', UTF8),
    ('suffix', r's/([a-z]+)ing:/<\1>/g', 'C'),
    ('choice', r's/(user|service).*:([0-9])/\2=\1/g', 'C'),
]:
    for order in ('first', 'last', 'burst'):
        name = f'{prefix}-{order}'
        TAIL.append((name, ['-E', script], name, locale, False))
TAIL.extend([
    ('mixed', ['-E', r's/([a-z]+):([0-9]+)/\2=\1/g'], 'mixed', UTF8, False),
    ('mixed-alt', ['-E', r's/(alpha|beta):([0-9]+)/\2=\1/g'], 'mixed', UTF8, False),
])


def tail_fixtures(folder, count):
    for prefix, row, outlier in [
        ('scalar', 'alpha café βeta abc βé\n'.encode(), b'\xff invalid byte\n'),
        ('suffix', b'reading: writing: matching:\n', b'a' * 4096 + b'ingx:\n'),
        ('choice', b'user id:7 service id:4\n', b'user ' * 1024 + b':x\n'),
    ]:
        bulk = row * (count - 1)
        (folder / f'{prefix}-first').write_bytes(outlier + bulk)
        (folder / f'{prefix}-last').write_bytes(bulk + outlier)
        # A near miss every 256 records exercises repeated fallback and
        # makes an unbounded retry-on-every-record policy visible.
        blocks, rest = divmod(count, 256)
        burst = (outlier + row * 255) * blocks
        if rest:
            burst += outlier + row * (rest - 1)
        (folder / f'{prefix}-burst').write_bytes(burst)
    with (folder / 'mixed').open('wb') as f:
        for i in range(count):
            f.write(('café' if i % 100 == 0 else 'event').encode() + b' beta:123 alpha:42\n')


def fixtures(folder, count):
    folder.mkdir(exist_ok=True)
    rows = b''.join(tag + b' alpha abc abc beta:123 alpha:42\n'
                    for tag in [b'start', b'middle', b'end', b'other']) * (count // 4)
    for name, data in [('rows', rows), ('extra', rows), ('tiny', b'alpha\n'),
                       ('utf8', 'alpha café βeta abc βé\n'.encode() * count),
                       ('long', (b'x' * 65536 + b'needle\n') * max(1, count // 1024)),
                       ('binary', b'\xffabc\0defabc\x80\n' * count),
                       ('nul', rows.replace(b'\n', b'\0'))]:
        (folder / name).write_bytes(data)


def env(locale, vendor):
    result = dict(os.environ, LC_ALL=locale)
    result.pop('POSIXLY_CORRECT', None)
    result.pop('BSED_MODE', None)
    if vendor:
        result['BSED_MODE'] = 'gnu'
    return result


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(MIB), b''):
            h.update(block)
    return h.hexdigest()


def run(exe, case, cwd, validate=False):
    name, args, data, locale, vendor = case
    cmd = [exe, *args, data]
    environ = env(locale, vendor)
    side = cwd / 'result'
    if name == 'write':
        side.unlink(missing_ok=True)
    if validate:
        with (cwd / 'out').open('wb') as out:
            sp.run(cmd, cwd=cwd, env=environ, check=True, timeout=60, stdout=out)
        return [digest(cwd / 'out'), digest(side) if name == 'write' else None]

    # Collect this child's high-water RSS, not the cumulative RUSAGE_CHILDREN.
    start = time.perf_counter_ns()
    with sp.Popen(cmd, cwd=cwd, env=environ, stdout=sp.DEVNULL) as proc:
        signal.alarm(60)
        try:
            _, status, usage = os.wait4(proc.pid, 0)
            elapsed = time.perf_counter_ns() - start
            proc.returncode = os.waitstatus_to_exitcode(status)
        except BaseException:
            proc.kill()
            raise
        finally:
            signal.alarm(0)
        if proc.returncode:
            raise sp.CalledProcessError(proc.returncode, cmd)
    # Linux can include the Python launcher's pre-exec high-water mark,
    # which grows with fixture size and masks the editor's own peak.
    sample = {'ns': elapsed}
    if sys.platform == 'darwin':
        sample['rss'] = usage.ru_maxrss
    return sample


def p95_ns(samples):
    # Nearest rank. Do not advertise the maximum of a handful of samples
    # as tail latency: only report p95 with at least 100 observations.
    if len(samples) < 100:
        return None
    return sorted(s['ns'] for s in samples)[(95 * len(samples) - 1) // 100]


def compare(editors, cases, cwd, rounds, report):
    rng = random.Random(318)
    for case in cases:
        name, _, data, _, vendor = case
        order = [k for k in editors if not (vendor and k == 'macos')]
        hashes = {k: run(editors[k], case, cwd, True) for k in order}
        if len(set(map(tuple, hashes.values()))) != 1:
            raise ValueError(f'{name}: output or side file differs: {hashes}')
        size = (cwd / data).stat().st_size
        row = {'case': case, 'input_bytes': size, 'sha256': hashes[order[0]], 'editors': {}}
        for k in order:
            run(editors[k], case, cwd)  # warm-up with the timed sink
            row['editors'][k] = {'samples': []}
        for i in range(rounds):
            if i % 2 == 0:
                rng.shuffle(order)
            else:
                order.reverse()
            for k in order:
                row['editors'][k]['samples'].append(run(editors[k], case, cwd))
        fields = []
        for k, r in row['editors'].items():
            ns = statistics.median(s['ns'] for s in r['samples'])
            r.update(ms=ns / 1e6, mib_s=size / MIB * 1e9 / ns)
            field = f"{k} {r['ms']:.2f}ms {r['mib_s']:.1f}MiB/s"
            p95 = p95_ns(r['samples'])
            if p95 is not None:
                r['p95_ms'] = p95 / 1e6
                field += f" p95={r['p95_ms']:.2f}ms"
            if 'rss' in r['samples'][0]:
                r['rss_mib'] = statistics.median(s['rss'] for s in r['samples']) / MIB
                field += f" {r['rss_mib']:.1f}MiB"
            fields.append(field)
        print(f'{name:10s} ' + ' | '.join(fields), flush=True)
        report['results'][name] = row


def build(src, exe, *opts):
    if not opts:
        opts = ['--opt', '2']
        if sys.platform == 'darwin':
            opts.extend(['--lto', 'full'])
    sp.run(['blood', 'build', '--release', '--strip-blame', *opts, '-o', exe], cwd=src, check=True)
    return exe


def variants(work, editors):
    for k, opts in [('opt2', ['--opt', '2']), ('opt3', ['--opt', '3']),
                    ('thin', ['--lto', 'thin']), ('full', ['--lto', 'full'])]:
        editors[k] = build(ROOT, work / k, *opts)
    raw = work / 'profiles'
    raw.mkdir()
    training = work / 'training'
    fixtures(training, 8192)
    instrumented = build(ROOT, work / 'train', '--pgo', f'generate={raw}')
    for case in CASES:
        run(instrumented, case, training)
    merged = work / 'merged.profdata'
    tool = ['xcrun', 'llvm-profdata'] if sys.platform == 'darwin' else ['llvm-profdata']
    sp.run([*tool, 'merge', '-output', merged, raw], check=True)
    editors['pgo'] = build(ROOT, work / 'pgo', '--pgo', f'use={merged}')


def deadline(*_):
    raise TimeoutError('editor exceeded 60s')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--rows', type=int, default=100000)
    ap.add_argument('--rounds', type=int, default=6)
    ap.add_argument('--tail', action='store_true',
                    help='probe fallback latency with --local --baseline PATH and >=100 rounds')
    ap.add_argument('--only', nargs='+', choices=[case[0] for case in CASES + TAIL])
    ap.add_argument('--gnu', type=Path, help='existing GNU sed 4.10 binary instead of cached source build')
    ap.add_argument('--baseline', type=Path, help='also compare a supplied bsed executable')
    build_mode = ap.add_mutually_exclusive_group()
    build_mode.add_argument('--candidate', type=Path, help='test a prebuilt bsed without invoking Blood')
    build_mode.add_argument('--variants', action='store_true', help='also evaluate compiler configurations')
    ap.add_argument('--local', action='store_true', help='skip GNU and macOS sed')
    args = ap.parse_args()
    if args.rounds < 2 or args.rows < 4 or args.rows % 4:
        ap.error('need at least two rounds and a positive multiple of four rows')
    if args.tail and (not args.local or not args.baseline or args.rounds < 100):
        ap.error('--tail requires --local, --baseline PATH, and at least 100 rounds')
    suite = TAIL if args.tail else CASES
    if args.only and not set(args.only) <= {c[0] for c in suite}:
        ap.error('select cases from the active suite only (--tail or standard)')
    signal.signal(signal.SIGALRM, deadline)
    dest = ROOT / '.compat/bench'
    dest.mkdir(parents=True, exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix='run-', dir=dest))
    print(out, flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        editors = {'bsed': args.candidate.resolve() if args.candidate else build(ROOT, work / 'candidate')}
        if args.baseline:
            editors['base'] = args.baseline.resolve()
        if not args.local:
            if args.gnu:
                g = args.gnu.resolve()
            else:
                cache = ROOT / '.compat/cache'
                if not (cache / 'gnu/sed-4.10.tar.xz').exists():
                    ap.error('provide --gnu PATH, prime the cache via just compat --only gnu, or use --local')
                g = gnu.build(work, cache, out) / 'sed/sed'
            if not sp.check_output([g, '--version']).splitlines()[0].endswith(b'(GNU sed) 4.10'):
                ap.error('expected GNU sed 4.10')
            editors['gnu'] = g
            if sys.platform == 'darwin':
                editors['macos'] = Path('/usr/bin/sed')
        if args.variants:
            variants(work, editors)
        data = work / 'data'
        if args.tail:
            data.mkdir()
            tail_fixtures(data, args.rows)
        else:
            fixtures(data, args.rows)
        report = dict(platform=platform.platform(),
                      rows=args.rows, rounds=args.rounds,
                      binaries={k: digest(v) for k, v in editors.items()},
                      binary_bytes={k: v.stat().st_size for k, v in editors.items()}, results={})
        # Keep local measurement provenance when available. Source archives
        # and shallow checkouts need no Git history to run the comparison.
        if args.candidate:
            report['candidate'] = str(editors['bsed'])
        else:
            report['blood'] = sp.check_output(['blood', '--version'], text=True).strip()
        if not args.candidate and (ROOT / '.git').exists():
            report['revision'] = sp.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
            report['dirty'] = bool(sp.check_output(['git', 'status', '--porcelain'], cwd=ROOT))
        cases = [c for c in suite if not args.only or c[0] in args.only]
        try:
            compare(editors, cases, data, args.rounds, report)
        finally:
            (out / 'results.json').write_text(json.dumps(report, indent=2) + '\n')


if __name__ == '__main__':
    main()
