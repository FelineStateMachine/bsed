"""Check a complete compatibility run, never an aggregate pass percentage."""
from collections import Counter
import json
from pathlib import Path
import sys


STATUSES = ('pass', 'fail', 'skip', 'error', 'timeout')


def check(cases, metrics, expected=None):
    if expected is None:
        expected = json.loads(Path(__file__).with_name('expected.json').read_text())
    counts = {suite: Counter() for suite in expected}
    seen = set()
    errors = []

    def record(suite, name, status, shared=False):
        key = (suite, name)
        if suite not in expected or key in seen:
            errors.append(f'unknown suite or duplicate case: {key!r}')
            return
        seen.add(key)
        counts[suite][status] += 1
        if status == 'pass':
            return
        # A paired candidate can share a known control failure or skip, but
        # cannot turn a control pass into a failure without its own exception.
        if status in ('fail', 'skip', 'reference_timeout'):
            if shared or name in expected[suite].get(status, []):
                return
        errors.append(f'{suite} {name!r}: unexpected {status!r}')

    for case in cases:
        suite, name, status = case['suite'], case['name'], case['status']
        if status == 'timeout' and case.get('role') == 'reference':
            status = 'reference_timeout'
        shared = False
        if suite in ('gnu', 'uutils'):
            control = case['control']
            record(suite + '-control', name, control)
            shared = status == control
        record(suite, name, status, shared)

    lines = []
    for suite, totals in counts.items():
        want = expected[suite]['cases']
        if totals.total() != want:
            errors.append(f'{suite}: expected {want} cases, got {totals.total()}')
        for status in STATUSES:
            lines.append(f'compat.{suite}.{status} {totals[status]}')
        if suite in ('differential', 'macos', 'ere'):
            lines.append(f'compat.{suite}.reference_timeout {totals["reference_timeout"]}')
    if metrics:
        with Path(metrics).open('a') as out:
            print(*lines, sep='\n', file=out)
    for error in errors:
        print(error, file=sys.stderr)
    return not errors
