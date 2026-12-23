# Compatibility

`bsed` targets POSIX.1-2024 by default and provides explicit opt-in modes for GNU and
macOS BSD scripts. It never auto-detects a dialect, and it is not a
byte-for-byte clone of any vendor `sed`.

## Modes and key behavioral differences

Select a dialect by passing `--mode=posix` (default), `--mode=gnu`, or
`--mode=bsd` as the **first** argument, or by setting `BSED_MODE` (the flag
overrides the environment). `bsed` reads no startup or rc files.

- **In-place edits on symlinks.** GNU `sed -i` replaces a symbolic link with a
  new regular file unless `--follow-symlinks` is passed. `bsed` refuses a final
  symlink by default in both GNU and BSD modes. In GNU mode, pass `--follow-symlinks` to edit the
  resolved target in place, keep the symlink intact, and apply any backup
  suffix to the target path. Non-regular files are always refused.
- **Regular expressions, ambiguous captures, and collation.** `bsed` compiles
  and matches regular expressions in Blood rather than through host libc
  `regcomp`/`regexec` or libc collation. Single-character equivalence classes
  (`[=c=]`) and collating elements (`[.c.]`) match that character directly, and
  multibyte encodings other than UTF-8 are not supported. Patterns without
  backreferences or reluctant quantifiers use leftmost-longest whole matches;
  backreference patterns use bounded matching. Ambiguous subgroup priorities, repeated
  nullable alternatives with anchors, and complex backreferences can still
  differ from GNU or BSD `sed`.
- **Empty regular expression (`s//.../i`).** POSIX mode
  applies `i` to that substitution without leaking it to later `//` matches, BSD
  mode ignores it, and GNU mode rejects modifiers on an empty regex.
- **Two-address `c` reaching EOF inside an open range** (e.g., `2,5c` on 3
  lines): BSD mode emits the replacement text at EOF; POSIX and GNU modes emit
  nothing.
- **Other vendor dialects.** BSD mode targets macOS `/usr/bin/sed`, not
  FreeBSD (`-I`), NetBSD, or OpenBSD (bare `-i`). BusyBox and Toybox also
  encode expectations that differ from GNU 4.10, including range starts skipped
  by `d` or `N`, `s///x`, and `-z` append terminators.
- **Branding and diagnostics.** `--version` and `--help` identify `bsed`, never
  GNU sed. POSIX and BSD modes print source-excerpt diagnostics with a caret;
  GNU mode uses plain GNU-style lines, though exact diagnostic wording and some
  exit statuses still differ from upstream editors.

See [the manual](../man/bsed.1) for full command, option, regex, and exit-code
details.

## Windows

Windows support is experimental. Both the arm64 and x86_64 PE binaries were
smoke-tested with Windows Python under Wine rather than on native Windows. To
run the portable smoke suite yourself, invoke `python tests/cli/portable.py
path/to/bsed.exe`, optionally passing an absolute path to a POSIX `sh.exe` as
a second argument to exercise GNU shell evaluation (both architectures were
checked this way with BusyBox-w32 `sh.exe`).

Unix file permissions and ownership semantics do not carry over on Windows.
In-place editing (`-i`) requires stable file identity and handle-relative
operations, and `-i` backups require hard links.

GNU `e` and `s///e` have no default shell on Windows, and no shell is bundled.
Set `BSED_SHELL` to the full, drive-qualified path of an existing, trusted
POSIX `sh.exe` (for example, `C:\Program Files\Git\bin\sh.exe`); `bsed` never
falls back to `cmd.exe` or searches `PATH`, and rejects both commands before
opening input data or write destinations if `BSED_SHELL` is unset or invalid.
Because `e` and `s///e` can execute input data as code, trust both the script
and its input; `--sandbox` rejects both commands even when `BSED_SHELL` is
set. On Unix, `bsed` runs `/bin/sh -c` and ignores `BSED_SHELL`.

## Upstream test results

The table below reports a full `just compat --uutils-control` run on macOS
arm64 with Blood 0.0.19 using the default seeds and sample sizes. Control rows
run the pinned GNU sed 4.10 binary through the same harness for comparison.

| Corpus | Pass | Fail | Skip | Timeout |
| --- | ---: | ---: | ---: | ---: |
| GNU 4.10 control | 64 | 0 | 11 | 0 |
| GNU 4.10 on `bsed` | 62 | 2 | 11 | 0 |
| ↳ inherited BSD sections | 88 | 0 | 0 | 0 |
| BusyBox | 93 | 3 | 0 | 0 |
| Toybox | 106 | 5 | 0 | 0 |
| FreeBSD | 162 | 9 | 1 | 0 |
| NetBSD | 7 | 2 | 0 | 0 |
| OpenBSD targets | 9 | 5 | 0 | 0 |
| uutils adaptation, GNU 4.10 control | 515 | 97 | 18 | 0 |
| uutils adaptation, `bsed` | 513 | 99 | 18 | 0 |
| GNU command differential | 2,000 | 0 | 0 | 0 |
| macOS command differential | 2,000 | 0 | 0 | 0 |
| GNU ERE differential | 1,176 | 23 | 0 | 1 (reference) |

### Reading the numbers

Do not treat these counts as a POSIX conformance score. Corpora overlap and
count different units—a single differing diagnostic can fail an entire Automake
script containing many passing assertions—and vendor dialects disagree with one
another. Each suite runs its source's own assertions (not all check stderr or
exit status), so a failure records a behavioral difference rather than
automatically a POSIX violation. Skipped cases never count as passes, and
reference timeouts are reported separately rather than as candidate passes.

- **GNU 4.10:** Both failures on `bsed` are branding checks (`help-version.sh`
  expects the GNU version string and `help.sh` expects GNU's contact email).
  The GNU 4.10 control skipped the same 11 scripts. All 88 inherited BSD
  sections (`bsd.sh`, exercised by `bsd-wrapper.sh`) pass; they are a breakdown
  within the 75 GNU scripts, **not** additive to them.
- **uutils adaptation:** Of the 515 adapted cases passing on the GNU 4.10
  control, `bsed` passes 513. Both extra failures expect `-i` to replace a
  symlink instead of refusing it. Both editors failed 97 other assertions and
  skipped 18; a shared failure means neither satisfied the upstream assertion,
  not necessarily that stdout, stderr, and exit status were identical. Inspect
  both JSON reports for per-case details.
- **Differential suites:** The 4,000 command comparisons exercise a bounded
  common grammar without branches, file I/O, or shell commands. The separate
  1,200-case ERE suite still finds real output differences, especially on
  repeated nullable alternatives with anchors; GNU 4.10 timed out on
  `s/(b{0,2}b*|^(a|b)?$)+/[&]/g`, recorded above as a reference timeout.

## Suites and attribution

All upstream test suites are pinned to specific releases or commits with
SHA-256 verification in [tests/upstream/](../tests/upstream/). Pass
`--only` with one or more names below to run a subset.

| `--only` | Upstream source | Default mode | What runs |
| --- | --- | --- | --- |
| `gnu` | GNU sed 4.10 Automake suite | `gnu` | 75 Automake scripts (control + candidate) and 88 `gnu-bsd` sections from `bsd.sh` |
| `small` | BusyBox `sed.tests` and Toybox `sed.test` | `gnu` | 96 BusyBox and 111 Toybox cases, including `toyonly` and the 1 MiB benchmark |
| `atf` | FreeBSD ATF/TAP suites and NetBSD `t_sed.sh` | `bsd` | FreeBSD ATF, TAP legacy, `multi`, and `race` cases plus NetBSD `t_sed.sh` |
| `openbsd` | OpenBSD `regress/usr.bin/sed` | `bsd` | All 14 regress targets, including Sierpiński, Hanoi, math, `sedtest`, and `substitute` |
| `uutils` | uutils/sed `test_sed.rs` and fixtures | `gnu` | 630 cases including a GNU-generated `http-log-redact.sed` fixture check |
| `differential` | Seeded command generator (inspired by uutils fuzzer) | `gnu` | 2,000 bounded command sequences compared against GNU 4.10 |
| `macos` | Same seeded command generator | `bsd` | Same 2,000 bounded command sequences compared against `/usr/bin/sed` on macOS |
| `ere` | Seeded GNU ERE generator | `gnu` | 1,200 GNU ERE substitutions over all 31 strings over `a` and `b` of length 0–4 |

**Harness notes:**

- `gnu` builds GNU sed 4.10, runs all 75 scripts as a control, then swaps in
  the candidate and repeats with per-script deadlines covering descendants
  (logs go to `control/` and `gnu/`). Two `init.cfg` helpers that normalize
  logs stay on the control binary. Do not add the 88 `gnu-bsd` sections to the
  75 scripts.
- `small` runs the upstream shell scripts through a Bash adapter that enforces
  the 1 MiB benchmark's 20-second timeout and SHA-1 check in Python on macOS.
- `atf` uses a minimal shell shim without requiring ATF. FreeBSD's `bracket_y`
  checks `echo` rather than `sed` and is marked skipped; `/usr/share/dict/words`
  availability and contents determine whether FreeBSD `multi` case `7.7` runs.
- `openbsd` numbers `sedtest` output files so case-insensitive filesystems do
  not collide, and reports nested pass/fail counts for `sedtest` and
  `substitute`.
- `uutils` parses pinned Rust literals, setup, command chains, and assertions
  as data rather than invoking Cargo or compiling Rust. Rust-only setup,
  unsupported assertions, branding, `e` shell tests, and unsafe paths are
  skipped with explicit reasons.
- `differential` and `macos` compare stdout bytes and exit `0` against their
  reference (skipping cases the reference rejects). They are inspired by the
  uutils fuzzer, not its Rust fuzz target. `ere` tags reference timeouts
  separately in case details.

## How to verify locally

For everyday offline checks without network downloads or external build
scripts, run `just test`.

> **Opt-in network downloads and unsandboxed execution.** Unlike `just test`,
> `just compat` downloads SHA-256-pinned upstream archives and executes their
> build and test scripts as your current user. Runs are **not sandboxed**, and
> GNU-mode test programs can execute shell commands via `e` or `s///e`. A
> checksum mismatch aborts as a runner error rather than recording a test
> failure; discard any damaged cache under `.compat/cache/` and re-run.

The full matrix targets macOS with Blood 0.0.19, `just`, Python 3.10+, Xcode
command-line tools, `make`, Perl, `m4`, Bash, `tar`, `curl`, and standard
system utilities. No Rust, ATF, package installation, or persistent `PATH`
changes are required. Run from the repository root:

```sh
blood pkg fetch
just compat --uutils-control
```

### Forge CI

On macOS, `forge attest` runs [`.forge/ci`](../.forge/ci) locally in a
worktree, fetching the pinned Blood dependency and running `just test`, `just
perf-check`, and the full upstream matrix with GNU and uutils controls. Unlike
local `just test`, the compatibility run may download and execute unsandboxed
code.

CI rejects missing cases, errors, candidate timeouts, and new failures or
skips. Known per-case exceptions, including a GNU reference timeout, live in
[`tests/upstream/expected.json`](../tests/upstream/expected.json); `just
compat --strict` rejects even known failures.

`.forge/ci` writes per-suite counts (`compat.gnu.pass`, etc.), including
controls, to `$FORGE_METRICS`, keeping reference timeouts separate. `forge
push` shares the signed result to surface those metrics on Insights.

### Runner options, cache, and reports

- **Dialect override:** Default `auto` mode uses the table above. Pass
  `--mode posix`, `--mode gnu`, or `--mode bsd` to force one dialect, or
  `--mode native` to invoke an executable directly without setting `BSED_MODE`.
  The runner exposes the candidate through a temporary `sed` wrapper while
  leaving system utilities available for harness work.
- **Cache and rebuilds:** Downloaded archives live in `.compat/cache/`
  (override with `--cache DIR`). A warm cache avoids network downloads, though
  GNU sed 4.10 is still rebuilt in a fresh temporary directory on each run that
  needs it.
- **Paired uutils control:** `--uutils-control` replays the adapted uutils
  cases on the pinned GNU 4.10 binary with fresh fixtures. Each entry in the
  candidate's `uutils.json` records its paired control status, while full
  control output goes to `uutils-control/uutils.json` without mixing into
  candidate totals.
- **Reports and exit status:** Each run prints its unique output directory
  under `.compat/results/` (override with `--reports DIR`). Each adapter
  writes a JSON array (`suite`, `name`, `status`, and optional `detail`), and
  `summary.json` totals outcomes per suite. By default, a completed run exits
  `0` even when upstream tests fail; pass `--strict` to exit nonzero on any
  failure, error, or timeout. Runner infrastructure errors always exit nonzero.

See [the compatibility runner](../tests/upstream/run.py) for the harness
implementation, [the manual](../man/bsed.1) for dialect options and safety
rules, and [performance](performance.md) for throughput and memory
scaling.
