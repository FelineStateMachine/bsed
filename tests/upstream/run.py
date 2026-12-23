"""Run pinned vendor corpora. The editor is a black box, never imported."""
import argparse
from collections import Counter
import itertools
import json
import os
from pathlib import Path
import random
import shlex
import subprocess as sp
import sys
import tempfile

import gnu

HERE = Path(__file__).resolve().parent
ADAPTERS = {'gnu': 'gnu', 'small': 'gnu', 'atf': 'bsd', 'openbsd': 'bsd',
            'uutils': 'gnu', 'differential': 'gnu', 'macos': 'bsd', 'ere': 'gnu'}


def scripts(count):
    # Reproducible black-box adaptation of the uutils fuzzing idea. Generate
    # only bounded scripts without branches, filesystem effects or shell commands.
    rng = random.Random(316)
    ops = ['p', 'P', 'h', 'g', 'G', 'H', 'x', 'd', 's/a/b/g', 's/b//', 's/ab/a/',
           'q', 'n', 'N', 'y/ab/ba/', 's/.*/[&]/', 's/./!/2p', 's/^/x/g', 's/b*/-/g',
           's/[ab]*/X/', 's/a/x/p', r's/\n/@/', 's/[[:alpha:]]/./g', 'a\\\nAPPEND',
           'i\\\nINSERT', 'c\\\nCHANGE', '=']
    addresses = ['', '1', '2', '3', '$', '/a/', '/b/', '/./', '/^$/', '/^a/'] + [''] * 6
    ranges = ['1,2', '2,1', '2,$', '2,3', '2,/a/', '/a/,/b/', '/a/,/a/', '/b/,3', '/a/,$', '/a/,1']
    for i in range(count):
        lines = []
        for _ in range(rng.randrange(1, 8)):
            op = rng.choice(ops)
            addr = rng.choice(addresses + ([] if op[0] in 'qia=' else ranges))
            lines.append(addr + ('!' if addr and rng.random() < .17 else '') + op)
        args = rng.choice([['-n'], []]) + ['\n'.join(lines)]
        data = rng.choice([b'a\nbb\nab\naab\n', b'a\n\nbbb\n', b'ab\n', b'\n',
                           b'a\naba\n\n\nbb\n', b'b\na\na\nc\nb\nz\n'])
        yield f'seed316/{i}', args, data


def ere_scripts(count):
    # Different seed, grammar and subject set from the command generator.
    rng = random.Random(490)
    data = b''.join(bytes(t) + b'\n' for n in range(5) for t in itertools.product(b'ab', repeat=n))
    atoms = ['a', 'b', '[ab]', '[^a]', '.', '(ab)', '(a|b)']
    quant = ['*', '?', '+', '{1,2}', '{0,2}', '']
    pick = rng.choice

    def branch():
        start = pick(['^', '', '', '', ''])
        terms = ''.join(pick(atoms) + pick(quant) for _ in range(rng.randint(1, 2)))
        return start + terms + pick(['$', '', '', '', ''])

    for i in range(count):
        pattern = pick([branch(), branch() + '|' + branch(), pick(['^', '$', branch()]) + '|' + branch(),
                        '(' + branch() + '|' + branch() + ')' + pick(quant),
                        pick(['^', '']) + '(' + pick(['^', '$']) + '|' + branch() + ')' + pick(['$', ''])])
        yield f'seed490/{i}', ['-E', 's/' + pattern + '/[&]/g'], data


def compare(candidate, reference, suite, count, work):
    env = {'LC_ALL': 'C', 'PATH': '/usr/bin:/bin'}
    generator = ere_scripts if suite == 'ere' else scripts
    for name, args, data in generator(count):
        case = dict(name=name, suite=suite, status='pass')
        try:
            want, got = [sp.run([exe, *args], cwd=work, input=data, capture_output=True,
                                env=env, timeout=3) for exe in (reference, candidate)]
            if want.returncode:
                case.update(status='skip', detail=f'reference rejected {args!r}: {want.stderr!r}')
            elif got.returncode or want.stdout != got.stdout:
                case.update(status='fail', detail=f'{args!r} stdin={data!r}; expected {want.stdout!r}, '
                            f'got {got.stdout!r}, exit {got.returncode}, stderr {got.stderr!r}')
        except sp.TimeoutExpired as exc:
            role = 'reference' if exc.cmd[0] == reference else 'candidate'
            case.update(status='timeout', role=role, detail=f'{role} timeout: {args!r}')
        yield case


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--editor', type=Path, default=Path('./bsed'))
    parser.add_argument('--mode', choices=['auto', 'posix', 'gnu', 'bsd', 'native'], default='auto')
    parser.add_argument('--only', nargs='+', choices=ADAPTERS, default=list(ADAPTERS))
    parser.add_argument('--uutils-control', action='store_true',
                        help='also replay uutils assertions on the pinned GNU reference')
    parser.add_argument('--cases', type=int, help='override each differential sample size')
    parser.add_argument('--cache', type=Path, default=Path('.compat/cache'))
    parser.add_argument('--reports', type=Path, default=Path('.compat/results'))
    parser.add_argument('--strict', action='store_true', help='exit 1 on any mismatch')
    parser.add_argument('--ci', action='store_true',
                        help='check the full macOS matrix and export Forge metrics')
    args = parser.parse_args()
    if args.ci:
        if sys.platform != 'darwin' or args.mode != 'auto' or args.cases or args.only != list(ADAPTERS):
            parser.error('--ci requires macOS, automatic modes and the full default matrix')
        args.uutils_control = True
        metrics = os.environ.pop('FORGE_METRICS', None)
        cases = []
    binary, cache, reports = (p.resolve() for p in (args.editor, args.cache, args.reports))
    if not binary.is_file() or not os.access(binary, os.X_OK) or (args.cases is not None and args.cases < 1):
        parser.error('need an executable editor and positive case count')
    os.environ['LC_ALL'] = 'C'
    for var in ('BSED_MODE', 'POSIXLY_CORRECT', 'VERY_EXPENSIVE_TESTS', 'RUN_EXPENSIVE_TESTS', 'MAKEFLAGS'):
        os.environ.pop(var, None)
    cache.mkdir(exist_ok=True, parents=True)
    reports.mkdir(exist_ok=True, parents=True)
    run = Path(tempfile.mkdtemp(prefix='run-', dir=reports))
    print(f'Editor: {binary}; mode: {args.mode}; reports: {run}', flush=True)
    rows = []
    with tempfile.TemporaryDirectory(prefix='bsed-') as temp:
        work = Path(temp)
        if set(args.only) & {'gnu', 'uutils', 'differential', 'ere'}:
            print('Building pinned GNU sed 4.10 control...', flush=True)
            src = gnu.build(work, cache, run)
            reference = work / 'gnu-reference'
            reference.symlink_to(src / 'sed/sed')
        else:
            reference = Path('/usr/bin/sed')  # unused by other adapters
        for name in dict.fromkeys(args.only):
            mode = ADAPTERS[name] if args.mode == 'auto' else args.mode
            directory = work / name
            directory.mkdir()
            sed = directory / 'sed'
            if mode == 'native':
                sed.symlink_to(binary)
            else:
                sed.write_text(f'#!/bin/sh\nexport BSED_MODE={mode}\nexec {shlex.quote(str(binary))} "$@"\n')
                sed.chmod(0o755)
            print(f'Running {name} ({mode})', flush=True)
            result = run / f'{name}.json'
            if name == 'gnu':
                gnu.run(src, sed, run)
                reference.unlink()
                reference.symlink_to(src / 'sed/reference')
            elif name in ('differential', 'macos', 'ere'):
                ref = reference if name != 'macos' else Path('/usr/bin/sed')
                if name == 'macos' and sys.platform != 'darwin':
                    items = [dict(suite=name, name='system', status='skip', detail='requires macOS')]
                else:
                    count = args.cases or (1200 if name == 'ere' else 2000)
                    items = list(compare(sed, ref, name, count, directory))
                result.write_text(json.dumps(items, indent=2) + '\n')
            else:
                sp.run([sys.executable, HERE / f'{name}.py', sed, cache, run, reference], check=True)
            items = json.loads(result.read_text())
            if not items:
                raise ValueError(f'empty adapter result: {name}')
            if name == 'uutils' and args.uutils_control:
                # Recreate fixtures and give the reference the same argv[0].
                control = run / 'uutils-control'
                control.mkdir()
                ref_dir = work / 'uutils-control'
                ref_dir.mkdir()
                ref = ref_dir / 'sed'
                ref.symlink_to(reference)
                print('Replaying uutils on GNU 4.10', flush=True)
                sp.run([sys.executable, HERE / 'uutils.py', ref, cache, control, reference], check=True)
                oracle = {t['name']: t['status'] for t in json.loads((control / 'uutils.json').read_text())}
                if set(oracle) != {t['name'] for t in items}:
                    raise ValueError('uutils test sets differ')
                for item in items:
                    item['control'] = oracle[item['name']]
                result.write_text(json.dumps(items, indent=2) + '\n')
                print(f'  uutils-control: {dict(Counter(oracle.values()))}', flush=True)
            if args.ci:
                cases.extend(items)
            for suite in dict.fromkeys(x['suite'] for x in items):
                counts = Counter(x['status'] for x in items if x['suite'] == suite)
                print(f'  {suite}: {dict(counts)}', flush=True)
                rows.append(dict(suite=suite, mode=mode, **counts))
            (run / 'summary.json').write_text(json.dumps(rows, indent=2) + '\n')
    if args.ci:
        from ci import check
        if not check(cases, metrics):
            return 1
    return int(args.strict and any(set(r) - {'suite', 'mode', 'pass', 'skip'} for r in rows))


if __name__ == '__main__':
    sys.exit(main())
