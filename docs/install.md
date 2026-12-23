# Installation and setup

Requires [Blood 0.0.19](https://github.com/anomalyco/blood/releases/tag/v0.0.19)
(pinned in `package.blood`) and Clang 16+. Tests also need `just` and
Python 3.10+. Run these commands from the repository root. Tested on macOS
`arm64`.

## Build and test

Fetch the locked `regex` dependency (`--offline` verifies an existing cache) and
build an optimized binary:

```sh
blood pkg fetch
blood build --release -o bsed
```

That invocation uses Blood's standard release settings and preserves internal trap
location metadata ("blame").

The `just` recipes apply tighter release flags when building and testing.
`just build`, `just test`, and `just shim` pass `--release --opt 2 --strip-blame`
to Blood, plus `--lto full` on macOS:

- `--opt 2` selects `-O2` code generation.
- `--strip-blame` removes internal trap source-location metadata from the binary
  to reduce executable size. It does not strip or change CLI error messages or
  script diagnostics.
- `--lto full` (macOS only) enables full link-time optimization across compilation units.

Run the offline compiler, unit, CLI, and completion test suite with `just test`.

## Packaging

From the repository root, fetch dependencies, build the archives, and verify
their checksums in a subshell:

```sh
blood pkg fetch
just package
(cd dist && shasum -a 256 -c SHA256SUMS)
```

`just package` cross-builds six targets (`macos`, `linux`, and `windows`, each
for `arm64` and `x86_64`) into `dist/` along with `SHA256SUMS`, producing
`.tar.gz` archives for macOS and Linux and `.zip` archives for Windows. Pass a
target name such as `just package macos-arm64` to build a single archive. Each
archive contains the executable, manual page, three shell completions, the MIT
license, and Blood notices.

Cross-building has been tested on Apple Silicon macOS with Xcode Command Line
Tools (Clang 16+), Python 3.10+, `just`, Blood 0.0.19, and Zig 0.17.0 (for
Linux and Windows targets).

Current platform status and limits:

- **macOS (arm64, x86_64):** Extract the archive and run `bin/bsed`. Builds
  are not signed with an Apple Developer ID or notarized. The arm64 build
  passed the full test suite natively; x86_64 passed the CLI suite under
  Rosetta.
- **Linux (arm64, x86_64):** Requires glibc 2.29 or newer; extract the archive
  and run `bin/bsed`. Both architectures passed the CLI suite under Docker
  Desktop (x86_64 via Rosetta).
- **Windows (arm64, x86_64, experimental):** Extract the archive and run
  `bin/bsed.exe`. Both PE binaries were smoke-tested with Windows Python under
  Wine, not on native Windows; GNU `e` and `s///e` require setting
  `BSED_SHELL` to a full, drive-qualified path to an existing `sh.exe` (not
  bundled).

## Prefix install and removal

Install under a prefix you control without replacing system `sed` or editing
shell startup files (add `"$prefix/bin"` to `PATH` yourself to run `bsed` by
name):

```sh
prefix="$HOME/.local"
mkdir -p "${prefix:?}/bin" "$prefix/share/man/man1"
install -m 755 bsed "$prefix/bin/bsed"
install -m 644 man/bsed.1 "$prefix/share/man/man1/bsed.1"
```

Remove both installed files:

```sh
prefix="$HOME/.local"
rm -- "${prefix:?}/bin/bsed" "${prefix:?}/share/man/man1/bsed.1"
```

## Shell completions

Completions in `completions/` target the `bsed` command once it is on `PATH`.
Load one for the current shell without editing rc files (copy it to your shell's
completion directory to keep it):

- **Bash 3.2+** (no `bash-completion` needed): `source completions/bsed.bash`
- **Zsh** (`completions/_bsed`): `fpath=("$PWD/completions" $fpath); autoload -Uz compinit && compinit`
- **Fish**: `source completions/bsed.fish`

## Local `sed` shim

Test existing scripts against `bsed` as `sed` without changing your system
`PATH` (`just shim bsd` and `just shim posix` work the same way; remove the
generated file under `.compat/bin/` when done):

```sh
just shim gnu
printf 'alpha\nbeta\n' | PATH="$PWD/.compat/bin/gnu:$PATH" sed -n '0,/alpha/p'
```

## Safety and in-place edits

- **Dialects and config.** Leading `--mode=posix` (default), `--mode=gnu`, or
  `--mode=bsd` overrides `BSED_MODE`. `bsed` never auto-detects a dialect and
  reads no rc, startup, or project config files.
- **GNU `e` / `s///e` and `--sandbox`.** On Unix, only GNU mode runs `/bin/sh -c` via `e`
  or `s///e` (with your privileges, potentially on input text—trust both script
  and input). `--mode=gnu --sandbox` rejects scripts using `e`, `r`, `R`, `w`,
  `W`, `s///e`, or `s///w` before running (even in unreachable branches), but is
  not OS isolation: it does not restrict `-f`, input operands, `-i`, CPU, or
  memory.
- **In-place `-i`.** Edits regular files only and refuses final symlinks by
  default; GNU `--follow-symlinks` resolves final symlinks (editing the target,
  keeping the link intact, and naming any backup after the target). Backups are
  hard links that overwrite existing files at the backup path. Multi-file edits
  are not atomic as a group, and `-n` with `-i` and no print can empty files.

Try in-place edits on copies first, make sure no `.bak` file already exists, and
validate with `--check` before editing. Choose one dialect:

GNU: attach the suffix directly (bare `-i` skips the backup).

```sh
./bsed --mode=gnu --check 's/old/new/'
./bsed --mode=gnu -i.bak 's/old/new/' copy.conf
```

macOS BSD: pass the suffix separately (`-i ''` skips the backup).

```sh
./bsed --mode=bsd --check 's/old/new/'
./bsed --mode=bsd -i .bak 's/old/new/' copy.conf
```

See [man/bsed.1](../man/bsed.1) (`man ./man/bsed.1`),
[compatibility.md](compatibility.md), and [performance.md](performance.md) for
the full reference, dialect differences, and benchmarks.
