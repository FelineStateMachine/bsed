"""GNU 4.10's actual Automake suite and a section breakdown of its BSD test."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys

SHA = 'b8e72182b2ec96a3574e2998c47b7aaa64cc20ce000d8e9ac313cc07cecf28c7'
URL = 'https://ftp.gnu.org/gnu/sed/sed-4.10.tar.xz'


def build(work, cache, reports):
    cache = cache / 'gnu'
    cache.mkdir(parents=True, exist_ok=True)
    archive = cache / 'sed-4.10.tar.xz'
    if not archive.exists():
        data = sp.check_output(['curl', '-fsSL', '--retry', '2', '--max-time', '60', URL])
        if hashlib.sha256(data).hexdigest() != SHA:
            raise ValueError('wrong GNU sed archive digest')
        archive.write_bytes(data)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA:
        raise ValueError(f'bad archive: {archive}')
    sp.run(['tar', 'xf', archive], cwd=work, check=True)
    src = work / 'sed-4.10'
    with (reports / 'build.log').open('wb') as log:
        for cmd in [['./configure', '--disable-nls', '--disable-dependency-tracking'],
                    ['make', '-j4', 'sed/sed', 'testsuite/get-mb-cur-max', 'testsuite/test-mbrtowc']]:
            sp.run(cmd, cwd=src, stdout=log, stderr=sp.STDOUT, check=True, timeout=480)
    return src


def sections(src, results):
    # bsd.sh's $SED is unquoted. Use the local sed link, not an absolute
    # binary path which might contain spaces. Keep header and blank lines.
    work = src / 'bsd-run'
    work.mkdir()
    sp.run(['sh', '../testsuite/bsd.sh', '../sed/sed'], cwd=work, check=True, timeout=30)
    def split(data):
        chunks = re.split(rb'(?m)(?=^=+\nTest [\d.]+:\d+\n=+\n)', data)
        return {x.splitlines()[1].decode(): x for x in chunks if x}
    expected = split((src / 'testsuite/bsd.good').read_bytes())
    actual = split((work / 'sed.out').read_bytes())
    if len(expected) != 88 or expected.keys() != actual.keys():
        raise ValueError('incomplete BSD transcript')
    for name, want in expected.items():
        got = actual[name]
        results.append(dict(suite='gnu-bsd', name=name, status='pass' if got == want else 'fail',
                            detail='' if got == want else f'expected {want[:400]!r}, got {got[:400]!r}'))


def check(src, reports, label):
    dest = reports / label
    dest.mkdir()
    # A runaway script must not prevent the other 74 scripts from running.
    # Paths used by make variables must be shell-safe even if the checkout
    # and/or Python installation path includes spaces.
    with (dest / 'make.log').open('wb') as log:
        prefix = '$(abs_top_builddir)/python $(abs_top_builddir)/deadline.py '
        sp.run(['make', '-j4', 'check-TESTS', 'SH_LOG_COMPILER=' + prefix + '$(SHELL)',
                'PL_LOG_COMPILER=' + prefix + '$(TESTSUITE_PERL) $(TESTSUITE_PERL_OPTIONS)'],
               cwd=src, stdout=log, stderr=sp.STDOUT)
    names = re.findall(r'testsuite/([\w-]+\.(?:sh|pl))\b',
                       (src / 'testsuite/local.mk').read_text().split('TESTS = $(SEDTESTS)')[0])
    if len(names) != 75:
        raise ValueError('unexpected GNU test manifest')
    outcomes = {}
    for name in names:
        stem = src / 'testsuite' / Path(name).stem
        trs, log = stem.with_suffix('.trs'), stem.with_suffix('.log')
        if log.exists():
            shutil.copy(log, dest / (name + '.log'))
        if not trs.exists() or not log.exists():
            raise RuntimeError(f'missing {trs.name} or log, see {dest}/make.log')
        status = trs.read_text().splitlines()[0].split()[-1].lower()
        if b'BSED: test group timed out' in log.read_bytes():
            status = 'timeout'
        outcomes[name] = status
        trs.unlink()
        log.unlink(missing_ok=True)
    return outcomes


def run(src, binary, reports):
    (src / 'python').symlink_to(sys.executable)
    shutil.copy(Path(__file__).with_name('deadline.py'), src)
    control = check(src, reports, 'control')
    if set(control.values()) - {'pass', 'skip'}:
        raise RuntimeError('GNU sed control failed; inspect control/make.log')
    # Two helper functions normalize log files using GNU -i. They are not
    # testing the candidate. Leave *all* testsuite/*.sh and *.pl untouched.
    cfg = src / 'init.cfg'
    cfg.write_text(cfg.read_text().replace('\n  sed -i ', '\n  "$abs_top_builddir/sed/reference" -i '))
    sed = src / 'sed/sed'
    sed.rename(src / 'sed/reference')
    sed.symlink_to(binary)
    actual = check(src, reports, 'gnu')
    results = []
    for name, status in actual.items():
        results.append(dict(suite='gnu', name=name, status=status, control=control[name],
                            detail=f'control={control[name]}; see gnu/{name}.log'))
    sections(src, results)
    (reports / 'gnu.json').write_text(json.dumps(results, indent=2) + '\n')
