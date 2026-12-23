"""Build local bsed archives and SHA256SUMS. Does not tag or publish."""
import argparse
import gzip
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import tarfile
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / 'dist'
PLATFORMS = {'macos': 'apple-darwin', 'linux': 'unknown-linux-gnu', 'windows': 'pc-windows-msvc'}
ARCHES = {'arm64': 'aarch64', 'x86_64': 'x86_64'}
TARGETS = [f'{p}-{a}' for p in PLATFORMS for a in ARCHES]


def compile_editor(target, exe, work):
    platform, arch = target.split('-')
    cpu = ARCHES[arch]
    triple = f'{cpu}-{PLATFORMS[platform]}'
    cmd = ['blood', 'build', '--release', '--target', triple]
    env = dict(os.environ, BLOOD_CPU='generic')
    if target == 'macos-arm64':
        sp.run([*cmd, '--strip-blame', '--opt', '2', '--lto', 'full', '-o', exe], env=env, check=True)
        return

    # Emit the pinned Blood compiler's LLVM modules into a fresh directory;
    # never modify the toolchain, dependency cache or the accepted build.
    ir = work / 'ir'
    sp.run([*cmd, '--emit', 'ir', '-o', ir], env=env, check=True)
    modules = sorted(ir.glob('*.ll'))
    flags = ['-O2', '-ffp-contract=off', '-Wno-override-module',
             '-ffunction-sections', '-fdata-sections']
    if platform == 'macos':
        # Blood 0.0.19 uses Darwin's 64-bit inode layout. On Intel the
        # unsuffixed libc symbols still return the legacy struct stat.
        # LTO also keeps cross-shard subtraction relocations resolvable.
        for module in modules:
            data = module.read_bytes()
            fixed = re.sub(rb'@(fstatat|fstat|lstat|stat)\(', rb'@\1$INODE64(', data)
            if fixed != data:
                module.write_bytes(fixed)
        cc = ['clang', '-target', 'x86_64-apple-macosx15.0', '-flto=full', '-Wl,-dead_strip']
    elif platform == 'linux':
        # std.sys.spawn_child imports posix_spawn_file_actions_addchdir_np.
        cc = ['zig', 'cc', '-target', f'{cpu}-linux-gnu.2.29', '-fPIC', '-pie',
              '-Wl,--gc-sections', '-Wl,-z,relro,-z,now', '-s']
        if arch == 'x86_64':
            # Rosetta's ELF loader can fault on a non-page-aligned, purely
            # zero-fill PT_LOAD after RELRO. Give that segment a file byte.
            layout = work / 'data.ld'
            layout.write_text('SECTIONS { .data : { BYTE(0) } } INSERT BEFORE .bss;\n')
            cc.extend(['-T', layout])
    else:
        # MinGW passes a copy of argv to main. Blood 0.0.19 recognizes a
        # process command line by UCRT pointer identity; the copy looks like
        # test arguments and selects ANSI bytes instead of GetCommandLineW.
        entry, = ir.glob('*-entry.ll')
        data = entry.read_text()
        store = 'store ptr %argv, ptr @__blood_argv, align 8'
        if data.count(store) != 1:
            raise RuntimeError('unexpected Blood Windows startup ABI')
        entry.write_text(data.replace(store, '''%argv_slot = call ptr @__p___argv()
  %ucrt_argv = load ptr, ptr %argv_slot, align 8
  store ptr %ucrt_argv, ptr @__blood_argv, align 8''') +
                         '\ndeclare ptr @__p___argv() nounwind\n')
        cc = ['zig', 'cc', '-target', f'{cpu}-windows-gnu', '-Wl,--stack,8388608', '-s',
              '-lntdll', '-lkernel32', '-lbcrypt', '-lws2_32', '-lapi-ms-win-core-synch-l1-2-0']
    sp.run([*cc, *flags, *modules, '-o', exe], check=True)


def archive(target, version, toolchain, stage):
    name = f'bsed-{version}-{target}'
    windows = target.startswith('windows-')
    work = stage / target
    work.mkdir()
    exe = work / ('bsed.exe' if windows else 'bsed')
    compile_editor(target, exe, work)
    files = {
        'bin/' + exe.name: exe,
        'LICENSE': Path('LICENSE'),
        'share/man/man1/bsed.1': Path('man/bsed.1'),
        'share/bash-completion/completions/bsed': Path('completions/bsed.bash'),
        'share/zsh/site-functions/_bsed': Path('completions/_bsed'),
        'share/fish/vendor_completions.d/bsed.fish': Path('completions/bsed.fish'),
    }
    for notice in ('LICENSE', 'THIRD-PARTY-NOTICES.md', 'UNICODE-LICENSE.txt'):
        files[f'share/doc/bsed/Blood/{notice}'] = toolchain / notice
    if not target.startswith('macos-'):
        zig = Path(shutil.which('zig')).resolve().parent
        files['share/doc/bsed/Zig/LICENSE'] = next(
            path / 'LICENSE' for path in (zig, zig.parent) if (path / 'LICENSE').is_file())
        if windows:
            env = sp.check_output(['zig', 'env'], text=True)
            lib = Path(re.search(r'\.lib_dir = "([^"]+)"', env)[1])
            files['share/doc/bsed/MinGW/COPYING'] = lib / 'libc/mingw/COPYING'

    # Package only these files, never the builder's paths, UID or debug sidecars.
    out = stage / (name + ('.zip' if windows else '.tar.gz'))
    if windows:
        with zipfile.ZipFile(out, 'w') as z:
            for rel, src in files.items():
                entry = zipfile.ZipInfo(f'{name}/{rel}')
                entry.external_attr = 0o100644 << 16
                z.writestr(entry, src.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
    else:
        with gzip.GzipFile(out, 'wb', mtime=0) as gz, tarfile.open(mode='w', fileobj=gz) as tar:
            for rel, src in files.items():
                info = tarfile.TarInfo(f'{name}/{rel}')
                info.mode = 0o755 if src == exe else 0o644
                info.size = src.stat().st_size
                with src.open('rb') as data:
                    tar.addfile(info, data)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('targets', nargs='*', help=', '.join(TARGETS))
    targets = parser.parse_args().targets or TARGETS
    if len(set(targets)) != len(targets) or set(targets) - set(TARGETS):
        parser.error('select distinct targets from: ' + ', '.join(TARGETS))
    os.chdir(ROOT)
    manifest = Path('package.blood').read_text()
    version = re.search(r'version: "(\d+\.\d+\.\d+)"', manifest)[1]
    pinned = re.search(r'toolchain: "(\d+\.\d+\.\d+)"', manifest)[1]
    if sp.check_output(['blood', '--version'], text=True).split()[1] != pinned:
        parser.error(f'need Blood {pinned}')
    toolchain = Path(shutil.which('blood')).resolve().parent
    sp.run(['blood', 'pkg', 'fetch', '--offline'], check=True)
    DIST.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=DIST) as tmp:
        stage = Path(tmp)
        archives = [archive(t, version, toolchain, stage) for t in targets]
        sums = stage / 'SHA256SUMS'
        sums.write_text(''.join(f'{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n'
                                for f in archives))
        for f in [*archives, sums]:
            f.replace(DIST / f.name)
            print('dist/' + f.name)


if __name__ == '__main__':
    main()
