"""Check release CLI allocation scaling; no timing or RSS thresholds."""
import argparse
import json
from pathlib import Path
import subprocess as sp
import tempfile

from bench import CASES, ROOT, TAIL, build, env, fixtures, tail_fixtures


# Reuse the same operand names, script, capacities and filesystem for both
# runs. The short run already crosses the 64 KiB input/output boundaries.
def measure(exe, data, case):
    name, args, filename, locale, vendor = case
    side = data / 'result'
    if name == 'read':
        args = ['-n', f'R {data}/extra']
    elif name == 'write':
        side.unlink(missing_ok=True)
        args = ['-n', f'W {side}']
    cmd = ['blood', 'profile', '--bin', exe, '--json', '--alloc',
           '--runs', '1', '--warmup', '0', '--', *args, data / filename]
    p = json.loads(sp.check_output(cmd, env=env(locale, vendor), cwd=data, timeout=120))
    s = p['summary']
    if (p['schema'] != 'blood.profile.v1' or not p['ok'] or len(s['run_results']) != 1
            or s['run_results'][0]['exit_code'] != 0 or s['run_results'][0]['signal'] is not None):
        raise RuntimeError(f'{name}: failed profile: {s["run_results"]}')
    if name == 'write' and side.read_bytes() != (data / filename).read_bytes():
        raise ValueError('W changed the bytes written')
    return tuple(s[k] for k in ('heap_allocs', 'heap_bytes', 'buffer_copies'))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--observe', type=Path, help='report only, for a historical source snapshot')
    args = ap.parse_args()
    rows = (65536, 131072)
    cases = [c for c in CASES if c[0] != 'startup']
    cases.extend(c for c in TAIL if c[0].endswith('-burst') or c[0].startswith('mixed'))
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        exe = build(args.observe or ROOT, folder / 'release')
        for count in rows:
            fixtures(folder, count)
            tail_fixtures(folder, count)
            results.append([measure(exe, folder, c) for c in cases])
    print('Blood release heap allocations / bytes / buffer copies (65536 -> 131072 rows)')
    # Compiling the general matcher and capture machine costs more once
    # per process. Doubling the input must still leave all counters flat.
    compile_limits = {'ere-branch': (416, 56), 'utf8-branch': (272, 16),
                      'scalar-burst': (272, 16), 'suffix-burst': (272, 28),
                      'choice-burst': (320, 32), 'mixed': (272, 16), 'mixed-alt': (416, 56)}
    failed = []
    for case, small, large in zip(cases, *results):
        print(f'{case[0]:10s} {small} -> {large}')
        allocs, copies = compile_limits.get(case[0], (96, 1))
        if (small != large or not 0 < large[0] <= allocs or not 0 < large[1] <= 2**22
                or not 0 <= large[2] <= copies):
            failed.append(case[0])
    if failed and not args.observe:
        raise SystemExit('unexpected allocation/copy counts: ' + ', '.join(failed))


if __name__ == '__main__':
    main()
