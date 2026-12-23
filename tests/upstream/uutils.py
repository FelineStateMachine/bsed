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
import os
from pathlib import Path
import re
import stat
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
                path.resolve().relative_to(work.resolve())
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(tar.extractfile(member).read())
        return tar.extractfile(root + 'by-util/test_sed.rs').read().decode()


class Skip(Exception):
    pass


def raw(value):
    return value.encode() if isinstance(value, str) else value


def split_top(text, sep=','):
    """Split on separators outside (), [] and {}."""
    out, start, depth = [], 0, 0
    for i, ch in enumerate(text):
        if ch in '([{':
            depth += 1
        elif ch in ')]}':
            depth -= 1
        elif ch == sep and depth == 0:
            out.append(text[start:i])
            start = i + 1
    out.append(text[start:])
    return [x.strip() for x in out if x.strip()]


def format_value(fmt, args, scope):
    """Rust-style literal format! with {} and {name} fields, no code eval."""
    if not isinstance(fmt, str):
        raise Skip('nonliteral Rust format')
    try:
        return fmt.format(*args, **{k: v for k, v in scope.items()
                                    if isinstance(k, str) and k.isidentifier()})
    except (IndexError, KeyError, ValueError):
        raise Skip('nonliteral Rust format')


def eval_expr(expr, scope):
    """Evaluate the small, side-effect-free value subset used in tests."""
    expr = expr.strip()
    if not expr:
        raise Skip('nonliteral Rust argument')
    while expr.startswith('(') and expr.endswith(')'):
        # Strip only a matching outer pair.
        depth = 0
        for i, ch in enumerate(expr):
            depth += ch == '('
            depth -= ch == ')'
            if depth == 0 and i != len(expr) - 1:
                break
        else:
            expr = expr[1:-1].strip()
            continue
        break
    if expr.endswith('[..]'):
        expr = expr[:-3].strip()
    if expr.startswith('&'):
        expr = expr[1:].strip()
    for suffix in ('.to_owned()', '.to_string()', '.clone()', '.to_vec()', '.as_str()'):
        if expr.endswith(suffix):
            return eval_expr(expr[:-len(suffix)], scope)
    if expr.startswith('Some(') and expr.endswith(')'):
        return eval_expr(expr[5:-1], scope)
    if expr.startswith('String::from(') and expr.endswith(')'):
        return eval_expr(expr[12:-1], scope)
    m = re.fullmatch(r'(.+)\.repeat\((\d+)\)', expr)
    if m:
        base = eval_expr(m[1], scope)
        if not isinstance(base, (str, bytes)):
            raise Skip('nonliteral Rust repeat')
        return base * int(m[2])
    for name, combine in (('format!', 'format'), ('concat!', 'concat')):
        if expr.startswith(name + '(') and expr.endswith(')'):
            items = split_top(expr[len(name) + 1:-1])
            vals = [eval_expr(x, scope) for x in items]
            if combine == 'concat':
                if not vals:
                    return ''
                if isinstance(vals[0], bytes):
                    return b''.join(vals)
                return ''.join(vals)
            if not vals:
                raise Skip('nonliteral Rust format')
            return format_value(vals[0], vals[1:], scope)
    if expr.startswith('vec![') and expr.endswith(']'):
        return [eval_expr(x, scope) for x in split_top(expr[5:-1])]
    if expr.startswith('[') and expr.endswith(']'):
        return [eval_expr(x, scope) for x in split_top(expr[1:-1])]
    # PathBuf helpers on values bound to safe paths relative to work.
    m = re.fullmatch(r'(.+)\.path\(\)', expr)
    if m:
        return eval_expr(m[1], scope)
    m = re.fullmatch(r'(.+)\.(?:display\(\)|to_str\(\)\.(?:unwrap|expect\([^()]*\))\(\)|to_string_lossy\(\))', expr)
    if m:
        val = eval_expr(m[1], scope)
        if isinstance(val, bytes):
            return val.decode()
        return str(val)
    m = re.fullmatch(r'(.+)\.to_str\(\)\.expect\([^()]*\)', expr)
    if m:
        val = eval_expr(m[1], scope)
        return val.decode() if isinstance(val, bytes) else str(val)
    m = re.fullmatch(r'(.+)\.file_name\(\)\.unwrap\(\)(?:\.to_string_lossy\(\))?', expr)
    if m:
        return Path(str(eval_expr(m[1], scope))).name
    m = re.fullmatch(r'(.+)\.with_file_name\((.*)\)', expr, re.S)
    if m:
        base = str(eval_expr(m[1], scope))
        name = str(eval_expr(m[2], scope))
        return str(Path(base).parent / name)
    m = re.fullmatch(r'(\w+)\.path\(\)\.join\((.*)\)', expr)
    if m:
        base, name = scope.get(m[1]), eval_expr(m[2], scope)
        if base is None:
            raise Skip('unknown Rust path variable')
        return str(Path(str(base)) / str(name))
    m = re.fullmatch(r'(\w+)\.child\((.*)\)', expr)
    if m:
        base, name = scope.get(m[1]), eval_expr(m[2], scope)
        if base is None:
            raise Skip('unknown Rust path variable')
        return str(Path(str(base)) / str(name))
    m = re.fullmatch(r'script_path\((.*)\)', expr)
    if m:
        return eval_expr(m[1], scope)
    if expr.endswith(')'):
        m = re.search(r'\.(?:expect\([^()]*\)|unwrap\(\))$', expr)
        if m:
            return eval_expr(expr[:m.start()], scope)
    if expr in scope:
        return scope[expr]
    if expr.isdecimal():
        return int(expr)
    if re.fullmatch(r'0o[0-7]+', expr):
        return int(expr, 8)
    raise Skip('nonliteral Rust argument')


def values(expr, scope):
    """Literal identifiers, numbers, arrays, concat!/format! of those."""
    return [eval_expr(part, scope) for part in split_top(expr)]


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
        if not isinstance(got, (bytes, str)) or not isinstance(expected, type(got)):
            raise AssertionError(f'{key}: expected {expected!r}, got {got!r}')
        i = next((i for i, (a, b) in enumerate(zip(got, expected)) if a != b), min(len(got), len(expected)))
        raise AssertionError(f'{key} byte {i}: expected {expected[i:i+60]!r}, got {got[i:i+60]!r}')


def check(proc, checks):
    if not checks:
        raise Skip('no adapted command assertion')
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
        elif key == 'stdout_only':
            compare('stdout_only', proc.stdout, expected)
            compare('stderr', proc.stderr, b'')
        else:
            data = proc.stdout if 'stdout' in key else proc.stderr
            if key.endswith('_contains'):
                if expected not in data:
                    raise AssertionError(f'{key}: missing {expected!r} in {data[:100]!r}')
            else:
                compare(key, data, expected or b'')



def split_statements(body):
    """Split a test body on top-level semicolons without running anything."""
    out, start, depth = [], 0, 0
    for i, ch in enumerate(body):
        if ch in '([{':
            depth += 1
        elif ch in ')]}':
            depth -= 1
        elif ch == ';' and depth == 0:
            out.append(body[start:i].strip())
            start = i + 1
    tail = body[start:].strip()
    if tail:
        out.append(tail)
    return [x for x in out if x and x != 'Ok(())' and not x.startswith('use ')]


def closing_paren(text, start):
    depth = 0
    for i in range(start, len(text)):
        if text[i] == '(':
            depth += 1
        elif text[i] == ')':
            depth -= 1
            if depth == 0:
                return i
    raise Skip('nonliteral Rust call')


def macro_args(text, name):
    if not text.startswith(name + '(') or not text.endswith(')'):
        raise Skip('nonliteral Rust assertion')
    end = closing_paren(text, len(name))
    if text[end + 1:].strip():
        raise Skip('nonliteral Rust macro suffix')
    return split_top(text[len(name) + 1:end])


def parse_chain(rest, scope):
    """Parse .method(args) chains; no Rust is evaluated, only argument tokens."""
    out, i = [], 0
    while i < len(rest):
        while i < len(rest) and (rest[i].isspace() or rest[i] == '?'):
            i += 1
        if i == len(rest):
            break
        if rest[i] != '.':
            raise Skip('Rust setup or assertion not adapted')
        i += 1
        m = re.match(r'[A-Za-z_]\w*', rest[i:])
        if not m:
            raise Skip('Rust setup or assertion not adapted')
        name = m.group(0)
        i += len(name)
        while i < len(rest) and rest[i].isspace():
            i += 1
        if i >= len(rest) or rest[i] != '(':
            raise Skip('unsupported Rust field or assertion')
        end = closing_paren(rest, i)
        args = [eval_expr(x, scope) for x in split_top(rest[i + 1:end])]
        out.append((name, args))
        i = end + 1
    return out


def run_rust_body(binary, work, body, scope):
    """Safely replay the setup, command and assertion subset of test_sed.rs."""
    work = work.resolve()
    bindings = dict(scope)
    scenes = {}
    counter = [0]
    case = Path(tempfile.mkdtemp(prefix='case-', dir=work))
    case_rel = str(case.relative_to(work))
    cwd = work
    ran_command = False

    def safe(rel):
        p = Path(str(rel))
        if p.is_absolute() or '..' in p.parts:
            raise Skip('absolute path outside temporary directory')
        full = work / p
        try:
            full.resolve(strict=False).relative_to(work)
        except ValueError:
            raise Skip('absolute path outside temporary directory')
        return full

    def new_temp(kind):
        counter[0] += 1
        if kind == 'file':
            rel = str(Path(case_rel) / f'tmp{counter[0]}')
            p = safe(rel)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b'')
            return rel
        rel = str(Path(case_rel) / f'dir{counter[0]}')
        safe(rel).mkdir(parents=True, exist_ok=True)
        return rel

    def bind(name, value):
        if name != '_':
            bindings[name] = value

    def put(rel, data):
        p = safe(rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(raw(data))

    def get(rel):
        return safe(rel).read_bytes()

    def run_chain(stmt, base_cwd):
        nonlocal ran_command
        if stmt.startswith('new_ucmd!()'):
            rest = stmt[len('new_ucmd!()'):]
            run_cwd = base_cwd
        else:
            m = re.match(r'(\w+)\s*\.\s*ucmd\(\)', stmt, re.S)
            if not m or m[1] not in scenes:
                raise Skip('Rust setup or assertion not adapted')
            rest = stmt[m.end():]
            run_cwd = work / scenes[m[1]]
        methods = parse_chain(rest, bindings)
        argv, stdin, env, checks = [], b'', ENV.copy(), []
        for method, args in methods:
            value = args[0] if args else None
            if method == 'arg':
                argv.append(value)
            elif method == 'args':
                argv.extend(value)
            elif method == 'pipe_in':
                stdin = raw(value)
            elif method == 'env':
                env[str(args[0])] = str(args[1])
            elif method == 'pipe_in_fixture':
                stdin = get(value)
            elif method == 'current_dir':
                run_cwd = safe(value)
            elif method == 'stdout_is_fixture':
                checks.append(('stdout_is', get(value)))
            elif method == 'stderr_only':
                checks.extend([('no_stdout', None), ('stderr_is', raw(value))])
            elif method == 'stdout_only':
                checks.append(('stdout_only', raw(value)))
            elif method in ('succeeds', 'fails', 'code_is', 'fails_with_code', 'no_stdout',
                            'no_stderr', 'stdout_is', 'stdout_is_bytes', 'stderr_is',
                            'stdout_contains', 'stderr_contains'):
                checks.append((method, raw(value)))
            elif method in ('ignore_stdin_write_error', 'timeout'):
                continue
            else:
                raise Skip('unsupported uutests method ' + method)
        for a in argv:
            if not isinstance(a, str) or '/tmp/' in a:
                raise Skip('absolute path outside temporary directory')
            if re.search(r'(?:^|[\s;/])[wWrR]\s+/|/w\s+/', a):
                raise Skip('absolute path outside temporary directory')
        limit = 90 if any(a.endswith('.sed') for a in argv) else 5
        proc = subprocess.run([binary, *argv], input=stdin, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, env=env, cwd=run_cwd, timeout=limit)
        check(proc, checks)
        ran_command = True

    def assert_eq(args):
        if len(args) < 2:
            raise Skip('nonliteral Rust assertion')
        lhs, rhs = args[0].strip(), args[1].strip()
        m = re.fullmatch(r'(?:std::)?fs::read_to_string\((.*)\)\?', lhs)
        if m:
            got = get(eval_expr(m[1], bindings))
            compare('assert_eq', got, raw(eval_expr(rhs, bindings)))
            return
        m = re.fullmatch(r'(\w+)\.reopen\(\)\?\.read_to_string\(&mut\s+(\w+)\)\?', lhs)
        if m:
            got = get(bindings[m[1]])
            compare('assert_eq', got, raw(eval_expr(rhs, bindings)))
            return
        m = re.fullmatch(r'(?:std::)?fs::metadata\((.*)\)\?\.permissions\(\)\.mode\(\)\s*&\s*0o?([0-7]+)', lhs)
        if m:
            mode = stat.S_IMODE(os.stat(safe(eval_expr(m[1], bindings))).st_mode)
            compare('mode', mode & int(m[2], 8), eval_expr(rhs, bindings))
            return
        m = re.fullmatch(r'(?:std::)?fs::read_dir\((.*)\)\?\.count\(\)', lhs)
        if m:
            d = safe(eval_expr(m[1], bindings))
            compare('read_dir', len(list(d.iterdir())), eval_expr(rhs, bindings))
            return
        m = re.fullmatch(r'(\w+)\.fixtures\.read\((.*)\)', lhs)
        if m and m[1] in scenes:
            got = get(str(Path(scenes[m[1]]) / str(eval_expr(m[2], bindings))))
            compare('fixture', got, raw(eval_expr(rhs, bindings)))
            return
        if re.fullmatch(r'\w+', lhs) and lhs in bindings:
            left = bindings[lhs]
            right = eval_expr(rhs, bindings)
            if isinstance(left, int) or isinstance(right, int):
                compare('assert_eq', left, right)
            else:
                compare('assert_eq', raw(left), raw(right))
            return
        raise Skip('nonliteral Rust assertion')

    for stmt in split_statements(body):
        stmt = stmt.strip()
        if not stmt:
            continue
        if stmt.startswith('let '):
            # Named tuple of paths, e.g. let (one, two, text) = (...)
            m = re.match(r'let\s+(?:mut\s+)?\(([^)]*)\)\s*=\s*(.+)$', stmt, re.S)
            if m:
                names = [x.strip() for x in m[1].split(',')]
                rhs = m[2].strip()
                m2 = re.fullmatch(r'two_inputs\((.*)\)\??', rhs, re.S)
                if m2:
                    vals = [eval_expr(x, bindings) for x in split_top(m2[1])]
                    if len(vals) != 2:
                        raise Skip('nonliteral Rust setup')
                    d = new_temp('dir')
                    p1, p2 = str(Path(d) / 'input1'), str(Path(d) / 'input2')
                    put(p1, vals[0])
                    put(p2, vals[1])
                    for n, v in zip(names, (d, p1, p2)):
                        bind(n, v)
                    continue
                if rhs.startswith('(') and rhs.endswith(')?'):
                    rhs = rhs[:-2]
                if rhs.startswith('(') and rhs.endswith(')'):
                    vals = [eval_expr(x, bindings) for x in split_top(rhs[1:-1])]
                    for n, v in zip(names, vals):
                        bind(n, v)
                    continue
                raise Skip('nonliteral Rust setup')
            m = re.match(r'let\s+(?:mut\s+)?(\w+)\s*(?::[^=]+)?=\s*(.+)$', stmt, re.S)
            if not m:
                raise Skip('Rust setup or assertion not adapted')
            var, rhs = m[1], m[2].strip()
            if rhs.startswith('new_ucmd!()'):
                raise Skip('Rust control flow not adapted')
            if rhs.startswith('NamedTempFile::new()'):
                bind(var, new_temp('file'))
            elif rhs.startswith('tempfile::tempdir()') or rhs.startswith('assert_fs::TempDir::new()'):
                bind(var, new_temp('dir'))
            elif rhs.startswith('TestScenario::new'):
                d = new_temp('dir')
                bind(var, d)
                scenes[var] = d
            elif rhs.startswith('script_file('):
                end = closing_paren(rhs, len('script_file'))
                val = eval_expr(rhs[len('script_file('):end], bindings)
                p = new_temp('file')
                put(p, raw(val) + b'\n')
                bind(var, p)
            elif rhs in ('String::new()', 'String::default()'):
                bind(var, b'')
            elif rhs.startswith(('std::fs::read_to_string(', 'fs::read_to_string(')):
                op = rhs.index('(')
                end = closing_paren(rhs, op)
                bind(var, get(eval_expr(rhs[op + 1:end], bindings)))
            elif rhs.startswith(('std::fs::metadata(', 'fs::metadata(')):
                op = rhs.index('(')
                end = closing_paren(rhs, op)
                mode = stat.S_IMODE(os.stat(safe(eval_expr(rhs[op + 1:end], bindings))).st_mode)
                msk = re.search(r'&\s*0o?([0-7]+)', rhs[end:])
                bind(var, mode & int(msk[1], 8) if msk else mode)
            else:
                bind(var, eval_expr(rhs, bindings))
            continue
        if stmt.startswith('assert_eq!'):
            assert_eq(macro_args(stmt, 'assert_eq!'))
            continue
        if stmt.startswith('assert!'):
            inner = macro_args(stmt, 'assert!')[0].strip()
            neg = inner.startswith('!')
            if neg:
                inner = inner[1:].strip()
            m = re.fullmatch(r'(.+?)\.path\(\)\.exists\(\)', inner)
            if not m:
                raise Skip('Rust setup or assertion not adapted')
            exists = safe(eval_expr(m[1], bindings)).exists()
            if exists == neg:
                raise AssertionError(f'assert!({inner}) failed')
            continue
        if re.match(r'^(?:std::)?fs::write\(', stmt):
            op = stmt.index('(')
            end = closing_paren(stmt, op)
            args = split_top(stmt[op + 1:end])
            if len(args) != 2:
                raise Skip('nonliteral Rust setup')
            put(eval_expr(args[0], bindings), eval_expr(args[1], bindings))
            continue
        if re.match(r'^std::os::unix::fs::symlink\(', stmt):
            op = stmt.index('(')
            end = closing_paren(stmt, op)
            args = split_top(stmt[op + 1:end])
            if len(args) != 2:
                raise Skip('nonliteral Rust setup')
            target = safe(eval_expr(args[0], bindings))
            link = safe(eval_expr(args[1], bindings))
            link.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(str(target), str(link))
            continue
        if re.match(r'^std::fs::set_permissions\(', stmt):
            op = stmt.index('(')
            end = closing_paren(stmt, op)
            args = split_top(stmt[op + 1:end])
            mode = re.fullmatch(r'(?:std::fs::)?Permissions::from_mode\(0o([0-7]+)\)', args[1])
            if not mode:
                raise Skip('nonliteral Rust setup')
            os.chmod(safe(eval_expr(args[0], bindings)), int(mode[1], 8))
            continue
        if re.match(r'^(?:std::)?fs::read_to_string\(', stmt):
            # Standalone read result is only useful when bound; reject.
            raise Skip('Rust setup or assertion not adapted')
        m = re.fullmatch(r'(\w+)\.reopen\(\)\?\.read_to_string\(&mut\s+(\w+)\)\?', stmt)
        if m:
            bind(m[2], get(bindings[m[1]]))
            continue
        m = re.fullmatch(r'(\w+)\.fixtures\.(write|write_bytes)\((.*)\)\??', stmt, re.S)
        if m and m[1] in scenes:
            args = split_top(m[3])
            if len(args) != 2:
                raise Skip('nonliteral Rust setup')
            rel = str(Path(scenes[m[1]]) / str(eval_expr(args[0], bindings)))
            put(rel, eval_expr(args[1], bindings))
            continue
        m = re.match(r'(\w+)\s*\.\s*(write_all|write_str)\(', stmt)
        if m:
            op = stmt.index('(')
            end = closing_paren(stmt, op)
            val = eval_expr(stmt[op + 1:end], bindings)
            if m[2] == 'write_str' and isinstance(val, str):
                val = val.encode()
            put(bindings[m[1]], val)
            continue
        if stmt.startswith('new_ucmd!()') or re.match(r'\w+\s*\.\s*ucmd\(\)', stmt, re.S):
            run_chain(stmt, cwd)
            continue
        if stmt.startswith(('for ', 'if ', 'while ', 'match ')):
            raise Skip('Rust control flow not adapted')
        raise Skip('Rust setup or assertion not adapted')

    if not ran_command:
        raise Skip('no adapted command invocation')


def replay(binary, work, name, body, scope):
    if scope is None:
        raise Skip(body)
    if name in ('test_help_mentions_uutils', 'test_version', 'test_fancy_regex_error'):
        raise Skip('uutils branding or backtracking limit')
    if name in ('test_e_command_with_arg_runs_real_shell_command',
                'test_e_command_rejected_with_sandbox_no_side_effect'):
        raise Skip('e command shell execution not replayed from parsed Rust')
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
        try:
            commands = list(calls(body, scope, work))
        except Skip:
            run_rust_body(binary, work, body, scope)
            return
    if not commands:
        raise Skip('no adapted command invocation')
    for argv, stdin, env, checks in commands:
        limit = 90 if any(a.endswith('.sed') for a in argv) else 5
        proc = subprocess.run([binary, *argv], input=stdin, stdout=stdout, stderr=subprocess.PIPE,
                              env=env, cwd=work, timeout=limit)
        check(proc, checks)
        for key, expected in files.items():
            if not (work / key).is_file():
                raise AssertionError(f'missing file: {key}')
            compare(key, (work / key).read_bytes(), expected)


def self_check():
    """Focused regression checks for the literal Rust subset evaluator."""
    scope = {'_a': 'a\n', '_b': 3, '_fmt': '{}-{}', '_x': 'x', '_r': 'ab',
             'tmp': 'case/tmp'}
    assert eval_expr('concat!(_a, _a)', scope) == 'a\na\n'
    assert eval_expr('format!(_fmt, _x, _b)', scope) == 'x-3'
    assert eval_expr('_r.repeat(3)', scope) == 'ababab'
    assert eval_expr('tmp.path().to_str().unwrap()', scope) == 'case/tmp'
    assert split_top('a, format!("{}-{}", x, y), [1, 2]', ',') == [
        'a', 'format!("{}-{}", x, y)', '[1, 2]']
    try:
        eval_expr('some_rust_call()', scope)
    except Skip:
        pass
    else:
        raise AssertionError('unknown Rust expression was not skipped')


def main(binary, cache, report, reference):
    self_check()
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
