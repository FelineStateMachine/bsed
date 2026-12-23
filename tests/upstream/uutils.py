"""Replay literal uutils/sed Rust integration cases without building Rust.

tests/tests.rs overwrites UUTESTS_BINARY_PATH with Cargo's compiled-in path.
Instead read the pinned test_sed.rs as data: expand rstest tables, replay
simple new_ucmd! chains and compare raw bytes. No upstream Rust is executed.
"""
import ast
import hashlib
import io
import itertools
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile

REV = '1ad1dcf37832c9899d5d63296de86510f8c07805'
SHA = '11519b6d49821d9f0c15b77438feaf2fb04a2c01cea27ef7e9692387c6522f29'
ENV = {'LC_ALL': 'C.UTF-8', 'PATH': '/usr/bin:/bin'}


def sources(cache, work):
    archive = cache / f'{REV}.tar.gz'
    data = archive.read_bytes() if archive.exists() else b''
    if hashlib.sha256(data).hexdigest() != SHA:
        with tempfile.NamedTemporaryFile(dir=cache) as tmp:
            subprocess.run(['curl', '-fsSL', '--max-time', '45', '--retry', '2',
                            f'https://codeload.github.com/uutils/sed/tar.gz/{REV}',
                            '-o', tmp.name], check=True)
            data = tmp.read()
            if hashlib.sha256(data).hexdigest() != SHA:
                raise ValueError('uutils archive digest mismatch')
            archive.write_bytes(data)
    root = f'sed-{REV}/tests/'
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        prefix = root + 'fixtures/sed/'
        for member in tar:
            if member.isfile() and member.name.startswith(prefix):
                path = work / member.name[len(prefix):]
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(tar.extractfile(member).read())
        return tar.extractfile(root + 'by-util/test_sed.rs').read().decode()


class Skip(Exception):
    pass


def raw(value):
    return value.encode() if isinstance(value, str) else value


def values(expr, scope):
    """Literal identifiers, numbers, and &[...] arrays only."""
    def array(match):
        scope['_array'] = values(match[1], scope)
        return '_array'
    expr = re.sub(r'Some\((\w+)\)', r'\1', expr)
    expr = re.sub(r'&\[([^\[\]]*)\]', array, expr)
    result = []
    for key in expr.strip().rstrip(',').split(','):
        key = key.strip()
        if key in scope:
            result.append(scope[key])
        elif key.isdecimal():
            result.append(int(key))
        elif key:
            raise Skip('nonliteral Rust argument')
    return result


def tests(source):
    # Hide punctuation in strings before splitting the pinned syntax. Rust
    # ordinary string/byte escapes here also work as Python literal escapes.
    literals = {'None': None}

    def token(match):
        s = match[0]
        if s.startswith('//'):
            return ''
        k = f'_s{len(literals)}'
        literals[k] = (s[3:-2] if s.startswith('r#') else s[2:-1] if s.startswith('r')
                       else ast.literal_eval(s))
        return k

    source = re.sub(r'//[^\n]*|r#".*?"#|r"[^"]*"|b?"(?:\\.|[^"\\])*"|\'[sy]\'', token, source, flags=re.S)
    for key, val in re.findall(r'const (\w+): &str =\s*(\w+);', source):
        literals[key] = literals[val]
    for block in re.split(r'^\}', source, flags=re.M):
        if '#[cfg(windows)]' in block or not re.search(r'#\[(?:rs)?test\]', block):
            continue
        name, params, body = re.search(r'^fn (\w+)\((.*?)\)\s*(?:->[^{]*)?\{(.*)', block, re.M | re.S).groups()
        keys = re.findall(r'#\[case\]\s*(\w+):', params)
        rows = re.findall(r'#\[case::(\w+)\((.*?)\)\]', block, re.S)
        axes = re.findall(r'#\[values\((.*?)\)\]\s*(\w+):', params, re.S)
        for label, row in rows or [('', '')]:
            title = name + ('/' + label if label else '')
            try:
                args = values(row, literals)
                if len(args) != len(keys):
                    raise Skip('nonliteral rstest case')
                choices = [values(items, literals) for items, _ in axes]
                for i, combo in enumerate(itertools.product(*choices), 1):
                    scope = literals.copy()
                    scope.update(zip(keys, args))
                    scope.update(zip([k for _, k in axes], combo))
                    yield title + (f'/{i}' if combo else ''), name, body, scope
            except Skip as exc:
                yield title, name, str(exc), None


def calls(body, scope, work):
    def formatted(match):
        key = match[1]
        scope[key] = scope[key].format_map(scope)
        return key

    body = re.sub(r'\s+', '', body).replace('.to_vec()', '')
    body = body.replace('.timeout(std::time::Duration::from_secs(5))', '')
    if body.startswith('letfile=script_file(script);'):
        (work / 'program').write_bytes(raw(scope['script']) + b'\n')
        scope['program'] = 'program'
        body = body.split(';', 1)[1].replace('script_path(&file)', 'program')
    if body.startswith('new_ucmd!'):
        body = re.sub(r'&?format!\((_s\d+)\)', formatted, body)
    for statement in body.rstrip(';').split(';'):
        if not re.fullmatch(r'new_ucmd!\(\)(?:\.\w+\([^()]*\))+', statement):
            raise Skip('Rust setup or assertion not adapted')
        argv, stdin, env, checks = [], b'', ENV.copy(), []
        for method, expr in re.findall(r'\.(\w+)\(([^()]*)\)', statement):
            args = values(expr, scope)
            value = args[0] if args else None
            if method == 'arg':
                argv.append(value)
            elif method == 'args':
                argv.extend(value)
            elif method == 'pipe_in':
                stdin = raw(value)
            elif method == 'env':
                env[value] = args[1]
            elif method == 'pipe_in_fixture':
                stdin = (work / value).read_bytes()
            elif method.startswith('stdout_is_fixture'):
                checks.append(('stdout_is', (work / value).read_bytes()))
            elif method == 'stderr_only':
                checks.extend([('no_stdout', None), ('stderr_is', raw(value))])
            elif method in ('succeeds', 'fails', 'code_is', 'fails_with_code', 'no_stdout',
                            'no_stderr', 'stdout_is', 'stdout_is_bytes', 'stderr_is',
                            'stdout_contains', 'stderr_contains'):
                checks.append((method, raw(value)))
            elif method != 'ignore_stdin_write_error':
                raise Skip('unsupported uutests method ' + method)
        if any('/tmp/' in a or 'w /xyzzy/' in a for a in argv):
            raise Skip('absolute path outside temporary directory')
        yield argv, stdin, env, checks


def compare(key, got, expected):
    if got != expected:
        i = next((i for i, (a, b) in enumerate(zip(got, expected)) if a != b), min(len(got), len(expected)))
        raise AssertionError(f'{key} byte {i}: expected {expected[i:i+60]!r}, got {got[i:i+60]!r}')


def check(proc, checks):
    code = proc.returncode
    if code < 0:
        raise AssertionError(f'signal {-code}')
    for key, expected in checks:
        if key in ('succeeds', 'fails', 'code_is', 'fails_with_code'):
            want = {'succeeds': 0, 'fails': 'nonzero'}.get(key, expected)
            matched = code != 0 if want == 'nonzero' else code == want
            if not matched:
                raise AssertionError(f'exit {code}, expected {want}: {proc.stderr[:150]!r}')
        elif key == 'sha256':
            compare(key, hashlib.sha256(proc.stdout).hexdigest(), expected)
        else:
            data = proc.stdout if 'stdout' in key else proc.stderr
            if key.endswith('_contains'):
                if expected not in data:
                    raise AssertionError(f'{key}: missing {expected!r} in {data[:100]!r}')
            else:
                compare(key, data, expected or b'')


def replay(binary, work, name, body, scope):
    if scope is None:
        raise Skip(body)
    if name in ('test_help_mentions_uutils', 'test_version', 'test_fancy_regex_error'):
        raise Skip('uutils branding or backtracking limit')
    files = {}
    # Three write tests use NamedTempFile and compare the resulting files to fixtures.
    writes = {
        'subst_write_file': ('-n', 's/_1/S_1/w out'),
        'write_single_file': ('-e', '3,12w out'),
        'write_two_files': ('-e', '3,12w out_1\n1,2w out_2'),
    }
    success = [('succeeds', None)]
    stdout = subprocess.PIPE
    if name == 'http-log-redact.sed':
        commands = [(scope['args'], scope['input'], ENV, success + [('stdout_is', scope['expected'])])]
    elif 'check_output(args, expected)' in body or name == 'text_commands_posix':
        args = ([scope['posix']] if 'posix' in scope else []) + scope['args']
        expected = (work / 'output' / scope['expected']).read_bytes()
        commands = [(args, b'', ENV, success + [('stdout_is', expected)])]
    elif name in writes:
        for suffix in (['_1', '_2'] if name == 'write_two_files' else ['']):
            files['out' + suffix] = (work / 'output' / (name + suffix)).read_bytes()
            (work / ('out' + suffix)).write_bytes(b'')
        commands = [([*writes[name], scope['LINES1']], b'', ENV, success)]
    elif name == 'test_special_file':
        stdout = subprocess.DEVNULL
        commands = [(['-e', '', scope['fixture']], b'', ENV, success)]
    elif name == 'test_buffer_start_and_end_anchors':
        args = ([scope['mode']] if scope['mode'] else []) + ['-e', scope['script']]
        commands = [(args, raw(scope['input']), ENV, success + [('stdout_is', raw(scope['expected']))])]
    elif name == 'test_bach_prelude_matches':
        digest, = [scope[s] for s in re.findall(r'_s\d+', body) if len(scope[s]) == 64]
        commands = [(['-E', '-f', 'script/bach.sed'], b'\n', ENV, success + [('sha256', digest)])]
    elif name == 'in_place_edit_separate':
        for i, key in enumerate(('first', 'second'), 1):
            (work / key).write_bytes(raw(scope[key]))
            files[key] = raw(scope[f'expected{i}'])
        commands = [(scope['args'] + list(files), b'', ENV, success)]
    else:
        commands = list(calls(body, scope, work))
    for argv, stdin, env, checks in commands:
        limit = 90 if any(a.endswith('.sed') for a in argv) else 5
        proc = subprocess.run([binary, *argv], input=stdin, stdout=stdout, stderr=subprocess.PIPE,
                              env=env, cwd=work, timeout=limit)
        check(proc, checks)
        for key, expected in files.items():
            if not (work / key).is_file():
                raise AssertionError(f'missing file: {key}')
            compare(key, (work / key).read_bytes(), expected)


def main(binary, cache, report, reference):
    cache, scratch = cache / 'uutils', report / 'uutils'
    for directory in (cache, scratch):
        directory.mkdir(exist_ok=True, parents=True)
    results = []
    with tempfile.TemporaryDirectory(dir=scratch) as tmp:
        work = Path(tmp)
        source = sources(cache, work)
        # This benchmark script has no Rust test or output fixture.
        log = b'192.0.2.7 - - [10/Oct/2000:13:55:36 -0700] "GET / HTTP/1.0" 200 123 "Mozilla/5.0"\nunchanged'
        args = ['-E', '-f', 'script/http-log-redact.sed']
        opts = dict(input=log, capture_output=True, env=ENV, cwd=work, timeout=5)
        golden = subprocess.run([reference, *args], check=True, **opts)
        benchmark = ('http-log-redact.sed', 'http-log-redact.sed', '', {'args': args, 'input': log, 'expected': golden.stdout})
        for title, name, body, scope in itertools.chain(tests(source), [benchmark]):
            # Include script filenames (upstream spells Mandelbrot 'mandelbrod').
            script = {'test_mandelbrod': 'mandelbrot', 'test_bach_prelude_matches': 'bach',
                      'large_scripts': 'math', 'hanoi': 'hanoi'}.get(name)
            if script:
                title = f'{script}.sed/{title}'
            result = dict(suite='uutils', name=title, status='pass')
            try:
                replay(binary, work, name, body, scope)
            except Skip as exc:
                result.update(status='skip', detail=str(exc))
            except AssertionError as exc:
                result.update(status='fail', detail=str(exc))
            except subprocess.TimeoutExpired as exc:
                result.update(status='timeout', detail=f'{exc.timeout}s')
            results.append(result)
    # Guard against silent under-extraction if the pinned syntax changes.
    if len({r['name'] for r in results}) != 630:
        raise ValueError('unexpected uutils test count')
    (report / 'uutils.json').write_text(json.dumps(results, indent=2) + '\n')


if __name__ == '__main__':
    main(*map(Path, sys.argv[1:]))
