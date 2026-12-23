# Compatibility runner

`just test` stays offline. `just compat` downloads SHA-256-pinned sources
and executes upstream test scripts and temporary builds as the current
user. These are **not sandboxed**: GNU-mode test programs can run shell
commands via `e` or `s///e`. The full matrix targets macOS with
Python 3.10+, Xcode command-line tools, make, Perl, m4, Bash, tar, curl and
standard system utilities. No Rust, ATF, package installation or persistent
PATH change is required.

```sh
just compat
just compat --only small openbsd atf
just compat --only uutils --uutils-control
just compat --only differential macos --cases 500 --strict
python3 -B tests/upstream/run.py --editor /usr/bin/sed --mode native --only macos
```

The runner prints its unique report directory under `.compat/results/`.
Use `--cache DIR` and `--reports DIR` for alternative locations. From a
warm `.compat/cache/` downloads aren't needed, but the GNU reference is
rebuilt in a fresh temporary directory. A failed checksum is not a test
failure: discard the damaged cache and re-run. Each adapter produces a
JSON array with suite, name, status and optional detail. `summary.json`
counts outcomes separately. By default a completed matrix exits zero even
if tests fail. `--strict` makes failures, errors and timeouts nonzero;
runner infrastructure failures always exit nonzero.

`--uutils-control` replays the same adapted cases against the pinned GNU
binary with fresh fixtures. The candidate's `uutils.json` includes the
control status for each case. Full control details go in
`uutils-control/uutils.json`, not the candidate totals. A shared failure
means that neither met the upstream assertion, not necessarily that stdout,
stderr and exit status were identical.

Auto mode uses GNU mode for GNU, BusyBox, Toybox, uutils and GNU
comparisons, and macOS BSD mode for all BSDs and macOS comparisons. Use
`--mode posix|gnu|bsd` to force one dialect, or `--mode native` to run
an executable without setting `BSED_MODE`. The subject is invoked through
a temporary command named `sed`; other programs remain available for
harness work. Each test follows its source's assertions: not all upstream
tests check stderr or exit codes. A failure is evidence of a difference,
not automatically a POSIX violation.

| `--only` | What runs |
| --- | --- |
| `gnu` | Build GNU sed 4.10 and run the 75 selected Automake scripts as a control. Swap the editor and repeat. Two `init.cfg` helper invocations for normalizing test logs keep using the control. Per-script deadlines include descendants. See `control/` and `gnu/` logs. `gnu-bsd` breaks down `bsd-wrapper.sh` into 88 sections; **do not add them** to the 75. |
| `small` | BusyBox `sed.tests` and Toybox `sed.test`, including toyonly and the 1 MiB benchmark. Bash adapter substitutes Python's timer and SHA-1 for benchmark tooling. |
| `atf` | FreeBSD ATF, TAP legacy, multi and race cases and NetBSD `t_sed.sh`, with a minimal shell compatibility layer. FreeBSD `bracket_y` checks `echo` rather than the editor and is marked skipped. Dictionary availability can affect results. |
| `openbsd` | All 14 regress targets, including Sierpiński, Hanoi and math. The adapter uses numbered files to avoid case collisions. `sedtest` and `substitute` report nested counts. OpenBSD's bare `-i` is **not** the macOS syntax. |
| `uutils` | Replay Unix cases using a restricted parser for Rust literals, setup, command chains and assertions, plus a GNU-generated HTTP fixture check. Includes Hanoi, math, Mandelbrot and Bach. Not a Cargo run: Rust-only setup, unsupported assertions, branding and unsafe paths are skipped with reasons. |
| `differential`, `macos` | Same 2,000 seeded, bounded command sequences per reference, comparing stdout bytes and success with GNU or `/usr/bin/sed` on Darwin. No arbitrary file writes, shell commands or unbounded branches. Inspired by the uutils fuzzer, not its Rust fuzz target. |
| `ere` | 1,200 additional seeded GNU ERE substitutions on all 31 binary-alphabet strings of length 0–4. Reference timeouts are identified separately in case details. |

The corpora overlap and count different things. In particular, an Automake
script can fail because of a single diagnostic among many successful
assertions, and the BSD projects do not all implement Apple's dialect.

## Dual-mode results (macOS arm64, Blood 0.0.19)

`just compat --uutils-control` with the default seeds and sample sizes.
The first-run column records passes at `7b1ee0f`; the uutils adapter has
since gained coverage, so its pass increase is not all editor changes.

| Corpus | First run | Pass | Fail | Skip | Timeout |
| --- | ---: | ---: | ---: | ---: | ---: |
| GNU 4.10 control | 64 | 64 | 0 | 11 | 0 |
| GNU 4.10 on bsed | 32 | 62 | 2 | 11 | 0 |
| ↳ inherited BSD sections | 88 | 88 | 0 | 0 | 0 |
| BusyBox | 93 | 93 | 3 | 0 | 0 |
| Toybox | 105 | 106 | 5 | 0 | 0 |
| FreeBSD | 160 | 162 | 9 | 1 | 0 |
| NetBSD | 7 | 7 | 2 | 0 | 0 |
| OpenBSD targets | 7 | 9 | 5 | 0 | 0 |
| uutils adaptation, GNU 4.10 control | — | 515 | 97 | 18 | 0 |
| uutils adaptation, bsed | 394 | 513 | 99 | 18 | 0 |
| GNU command differential | 2,000 | 2,000 | 0 | 0 | 0 |
| macOS command differential | 2,000 | 2,000 | 0 | 0 | 0 |
| GNU ERE differential | 1,175 | 1,175 | 24 | 0 | 1 (reference) |

- The two failing GNU scripts are `help-version.sh` (GNU version string)
  and `help.sh` (GNU contact email). bsed deliberately identifies itself.
  The control skipped the same 11 scripts; no skipped script counts as a pass.
- The uutils replay now exercises 59 previously skipped cases. Of the 515
  cases passing on GNU, bsed passed 513. Both additional failures expect
  `-i` to replace a symlink when not following it. bsed refuses that operation;
  `--follow-symlinks` edits the target instead. Both editors failed 97 other
  assertions and skipped 18. See the two JSON reports for exact reasons.
- BusyBox and Toybox include expectations that differ from GNU 4.10, such as
  range starts skipped by `d` or `N`, `s///x` and `-z` append terminators.
  BSD suites also exercise non-Apple dialects and in-place syntax. Do not
  interpret the counts as a POSIX conformance score.
- The 4,000 command cases exercise a bounded common grammar. The separate ERE
  run still finds real output differences, particularly repeated, nullable
  alternatives with anchors. GNU timed out on
  `s/(b{0,2}b*|^(a|b)?$)+/[&]/g`; this is not a candidate pass.
- The GNU binary and dc calculators, Hanoi, Mandelbrot, math, HTTP redaction,
  Sierpiński and the Bach prelude output digest passed.

See [the adversarial review notes](REVIEW.md) for the original findings,
reproductions and decisions about conflicting semantics.
