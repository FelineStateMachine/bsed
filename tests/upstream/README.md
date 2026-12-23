# Upstream compatibility matrix

On macOS arm64 (Blood 0.0.19), `bsed` passes **62 of 64** runnable GNU sed 4.10
Automake scripts (failing only GNU branding and contact-email checks), **513 of
515** GNU-passing uutils cases (differing only on intentional symlink safety),
**2,000 of 2,000** command comparisons each against GNU and macOS, and **1,176
of 1,200** GNU ERE substitutions (23 mismatches and 1 GNU reference timeout).
Complex stress programs—GNU's binary and `dc` calculators, Hanoi, Mandelbrot,
math, HTTP redaction, Sierpiński, and the Bach prelude output digest—all pass.

> **Opt-in network downloads and unsandboxed execution.** Unlike `just test`,
> `just compat` downloads SHA-256-pinned upstream archives and executes their
> build and test scripts as your current user. Runs are **not sandboxed**, and
> GNU-mode test programs can execute shell commands via `e` or `s///e`. A
> checksum mismatch is not recorded as a test failure; discard any damaged
> cache and re-run.

## How well does bsed match upstream suites?

The table below reports a full `just compat --uutils-control` run on macOS
arm64 with Blood 0.0.19 using the default seeds and sample sizes. The
`First run` column records passes at `7b1ee0f`; because the uutils adapter has
since gained 59 previously skipped cases, its pass increase from 394 to 513
reflects wider adapter coverage as well as editor changes.

| Corpus | First run (`7b1ee0f`) | Pass | Fail | Skip | Timeout |
| --- | ---: | ---: | ---: | ---: | ---: |
| GNU 4.10 control | 64 | 64 | 0 | 11 | 0 |
| GNU 4.10 on `bsed` | 32 | 62 | 2 | 11 | 0 |
| ↳ inherited BSD sections | 88 | 88 | 0 | 0 | 0 |
| BusyBox | 93 | 93 | 3 | 0 | 0 |
| Toybox | 105 | 106 | 5 | 0 | 0 |
| FreeBSD | 160 | 162 | 9 | 1 | 0 |
| NetBSD | 7 | 7 | 2 | 0 | 0 |
| OpenBSD targets | 7 | 9 | 5 | 0 | 0 |
| uutils adaptation, GNU 4.10 control | — | 515 | 97 | 18 | 0 |
| uutils adaptation, `bsed` | 394 | 513 | 99 | 18 | 0 |
| GNU command differential | 2,000 | 2,000 | 0 | 0 | 0 |
| macOS command differential | 2,000 | 2,000 | 0 | 0 | 0 |
| GNU ERE differential | 1,175 | 1,176 | 23 | 0 | 1 (reference) |

### Interpreting failures and dialect differences

Do not read these counts as a POSIX conformance score. Upstream corpora overlap
and count different units—a single differing diagnostic can fail an entire
Automake script containing many passing assertions—and vendor `sed` dialects
disagree with one another. Each test follows its source's own assertions (not
all upstream tests check stderr or exit codes), so a failure is evidence of a
behavioral difference rather than automatically a POSIX violation.

**GNU 4.10.** Both failures on `bsed` are intentional branding checks:
`help-version.sh` expects the GNU version string and `help.sh` expects GNU's
contact email, while `bsed` identifies itself. The GNU 4.10 control skipped the
same 11 scripts; skipped scripts never count as passes. All 88 inherited BSD
sections inside `bsd-wrapper.sh` pass and are a breakdown of the 75 GNU
scripts, **not** additive to them.

**uutils adaptation.** Of the 515 cases passing on the GNU 4.10 control, `bsed` passes 513.
Both extra failures expect `-i` to replace a symlink when not following it.
`bsed` refuses that operation by default; pass `--follow-symlinks` to edit the
target instead (see [README.md](../../README.md)). Both editors failed 97 other
assertions and skipped 18; a shared failure means neither satisfied the
upstream assertion, not necessarily that stdout, stderr, and exit status were
identical. Inspect both JSON reports for per-case reasons.

**BusyBox, Toybox, and BSD suites.** BusyBox and Toybox encode expectations
that differ from GNU 4.10, including range starts skipped by `d` or `N`,
`s///x`, and `-z` append terminators. FreeBSD, NetBSD, and OpenBSD test
non-Apple BSD dialects and in-place syntax—for example, OpenBSD's bare `-i` is
**not** the macOS syntax.

**Differential suites.** The 4,000 command cases exercise a bounded common
grammar without arbitrary file writes, shell commands, or unbounded branches.
The separate 1,200-case ERE suite still surfaces real output differences,
especially on repeated nullable alternatives with anchors. GNU 4.10 timed out
on `s/(b{0,2}b*|^(a|b)?$)+/[&]/g`; this is recorded as a reference timeout, not
a candidate pass.

## What does each suite run?

Pass `--only` with one or more suite names from the table below to run a subset
of the matrix.

| `--only` | What runs |
| --- | --- |
| `gnu` | Builds GNU sed 4.10 and runs 75 selected Automake scripts as a control, then swaps in the candidate editor and repeats. Two `init.cfg` helper invocations that normalize test logs continue using the control. Per-script deadlines cover descendants; logs live under `control/` and `gnu/`. `gnu-bsd` breaks `bsd-wrapper.sh` into 88 sections; **do not add them** to the 75. |
| `small` | Runs BusyBox `sed.tests` and Toybox `sed.test`, including `toyonly` and the 1 MiB benchmark. The Bash adapter substitutes Python's timer and SHA-1 for benchmark tooling. |
| `atf` | Runs FreeBSD ATF, TAP legacy, `multi`, and `race` cases alongside NetBSD `t_sed.sh` via a minimal shell compatibility layer. FreeBSD's `bracket_y` tests `echo` rather than the editor and is marked skipped. System dictionary availability can affect results. |
| `openbsd` | Runs all 14 regress targets, including Sierpiński, Hanoi, and math. The adapter uses numbered files to avoid case-insensitive filename collisions. `sedtest` and `substitute` report nested counts. OpenBSD's bare `-i` is **not** macOS syntax. |
| `uutils` | Replays Unix cases via a restricted parser for Rust literals, setup, command chains, and assertions, plus a GNU-generated HTTP fixture check. This is not a Cargo run: Rust-only setup, unsupported assertions, branding, and unsafe paths are skipped with explicit reasons. |
| `differential`, `macos` | Runs the same 2,000 seeded, bounded command sequences per reference, comparing stdout bytes and exit success against GNU 4.10 or `/usr/bin/sed` on Darwin. Excludes arbitrary file writes, shell commands, and unbounded branches. Inspired by the uutils fuzzer, not its Rust fuzz target. |
| `ere` | Runs 1,200 additional seeded GNU ERE substitutions over all 31 binary-alphabet strings of length 0–4. Reference timeouts are tagged separately in case details. |

## How do I run the matrix?

The full matrix targets macOS with Python 3.10+, Xcode command-line tools,
`make`, Perl, `m4`, Bash, `tar`, `curl`, and standard system utilities. No
Rust, ATF, package installation, or persistent `PATH` changes are required.
Run commands from the repository root:

```sh
blood pkg fetch
just compat
just compat --only small openbsd atf
just compat --only uutils --uutils-control
just compat --only differential macos --cases 500 --strict
python3 -B tests/upstream/run.py --editor /usr/bin/sed --mode native --only macos
```

### Dialect modes, cache, and reports

**Dialect selection.** Default `auto` mode selects GNU mode for `gnu`, `small`,
`uutils`, `differential`, and `ere`, and macOS BSD mode for `atf`, `openbsd`,
and `macos`. Pass `--mode posix`, `--mode gnu`, or `--mode bsd` to force one
dialect, or `--mode native` to invoke an executable directly without setting
`BSED_MODE`. The runner exposes the candidate through a temporary command named
`sed` while leaving system utilities available for harness work.

**Cache and rebuilds.** Downloaded archives are cached under `.compat/cache/`
(override with `--cache DIR`). A warm cache avoids network downloads, though
the GNU 4.10 reference is still rebuilt in a fresh temporary directory on each
run.

**Paired uutils control.** `--uutils-control` replays the adapted uutils cases
against the pinned GNU 4.10 binary with fresh fixtures. Each entry in the
candidate's `uutils.json` includes its paired control status, while full
control details are written separately to `uutils-control/uutils.json` rather
than mixed into candidate totals.

**Reports and exit status.** Each run prints its unique report directory under
`.compat/results/` (override with `--reports DIR`). Each adapter writes a JSON
array containing `suite`, `name`, `status`, and optional `detail`;
`summary.json` totals outcomes per suite. By default, a completed matrix exits
`0` even when upstream tests fail. Pass `--strict` to exit nonzero on any
failure, error, or timeout; runner infrastructure failures always exit nonzero.

See [run.py](run.py) for the harness implementation, [README.md](../../README.md)
for dialect options and safety rules, and [PERFORMANCE.md](../../PERFORMANCE.md)
for release throughput and allocation results.
