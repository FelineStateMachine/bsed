# Compatibility runner

`just test` stays offline. `just compat` downloads SHA-256-pinned sources
and executes upstream test scripts and temporary builds as the current
user. These are **not sandboxed**. The full matrix targets macOS with
Python 3.10+, Xcode command-line tools, make, Perl, m4, Bash, tar, curl and
standard system utilities. No Rust, ATF, package installation or persistent
PATH change is required.

```sh
just compat
just compat --only small openbsd atf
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
| `uutils` | Replay literal Unix cases and fixture assertions extracted from the pinned Rust source, plus a GNU-generated HTTP fixture check. Includes Hanoi, math, Mandelbrot and Bach. Not a Cargo run: Rust-only setup, unsupported assertions, branding and unsafe paths are skipped with reasons. |
| `differential`, `macos` | Same 2,000 seeded, bounded command sequences per reference, comparing stdout bytes and success with GNU or `/usr/bin/sed` on Darwin. No arbitrary file writes, shell commands or unbounded branches. Inspired by the uutils fuzzer, not its Rust fuzz target. |
| `ere` | 1,200 additional seeded GNU ERE substitutions on all 31 binary-alphabet strings of length 0–4. Reference timeouts are identified separately in case details. |

The corpora overlap and count different things. In particular, an Automake
script can fail because of a single diagnostic among many successful
assertions, and the BSD projects do not all implement Apple's dialect.

## First dual-mode run (macOS arm64, Blood 0.0.19)

| Corpus | Pass | Fail | Skip | Timeout |
| --- | ---: | ---: | ---: | ---: |
| GNU 4.10 control | 64 | 0 | 11 | 0 |
| GNU 4.10 on bsed | 32 | 32 | 11 | 0 |
| ↳ inherited BSD sections | 88 | 0 | 0 | 0 |
| BusyBox | 93 | 3 | 0 | 0 |
| Toybox | 105 | 6 | 0 | 0 |
| FreeBSD | 160 | 11 | 1 | 0 |
| NetBSD | 7 | 2 | 0 | 0 |
| OpenBSD targets | 7 | 7 | 0 | 0 |
| uutils adaptation | 394 | 159 | 77 | 0 |
| GNU command differential | 2,000 | 0 | 0 | 0 |
| macOS command differential | 2,000 | 0 | 0 | 0 |
| GNU ERE differential | 1,175 | 24 | 0 | 1 (reference) |

The seeded command tests exercise a narrow common grammar. The wider
suites still catch real differences, including repeated anchored EREs,
nonportable escapes, vendor-only commands and exact diagnostics. For
example, GNU's `cmd-0r.sh` and `cmd-l.sh` differed on diagnostics, while
`backref-anchor.sh` differed on output. The GNU control timed out on one
generated ERE, `s/(b{0,2}b*|^(a|b)?$)+/[&]/g`; it is not counted as a
candidate success. The GNU binary and dc calculators, Hanoi, Mandelbrot,
math, HTTP redaction and Sierpiński ran successfully. Bach did not.

See [the adversarial review notes](REVIEW.md) for the original findings,
reproductions and decisions about conflicting semantics.
