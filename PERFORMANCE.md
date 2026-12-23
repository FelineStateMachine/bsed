# bsed performance

At revision `9de824c` on an Apple M5 Pro (`arm64`, macOS 27.2.1 `26B131`, Blood
0.0.19 `#54f5e63e`), the all-Blood `bsed` led GNU sed 4.10 on all 19 throughput
workloads and led macOS `/usr/bin/sed` on all 15 common throughput workloads.
Compared with `34ff70a` (the last C-backed revision, rebuilt in the same run),
`bsed` was much faster on straight-line byte regular expressions (`4.65×` on
`ere`, `2.57×` on `range`) and modestly faster on `ere-alt` (`1.20×`), while
trailing by up to 5.9% on 12 of the 19 throughput workloads. Its
main tradeoffs are slower process startup than GNU and macOS `sed`, higher peak
RSS (`2.75–3.50 MiB`), a larger binary (`1,563,350` bytes), and higher whole-process
allocation counts on general `pkg/regex` capture scripts. Across all 19
throughput workloads, doubling the input caused no additional Blood heap
allocations, cumulative heap bytes, or runtime buffer copies.

## Throughput and launch latency

Every editor received identical script and input bytes on a local filesystem
with a warm page cache. Before timing each row, [tests/bench.py](tests/bench.py)
verifies exit status `0` and identical SHA-256 digests on stdout (and the side
file for `write`), then runs one untimed warmup against the timed sink. Rounds
run in pairs using a seeded shuffled editor order followed by its reverse.

Each throughput row ran eight rounds; `ms` is the median wall time (the mean of
the two middle samples for an even round count) and includes process creation,
script compilation, I/O, and exit. Timed stdout goes to `/dev/null`; `write`
creates a real file without `fsync`. Reported rates are **MiB of main input per
second** (`1 MiB = 2^20` bytes, computed from median wall time), except
`startup`, which reports **milliseconds** for a single 6-byte record. The
vs. `34ff70a` column is `34ff70a` median wall time divided by `bsed` median wall
time (values above `1.00×` mean `bsed` is faster). `bsed RSS MiB` is the median
child high-water mark from `wait4`, not the Python harness, cumulative
allocations, or a system-wide peak. There are no timing pass/fail thresholds,
and differences of a few percent on short runs can be noise.

| Workload | `34ff70a` | `bsed` | GNU 4.10 | macOS | vs. `34ff70a` | `bsed` ms | `bsed` RSS MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `startup` | 2.39 | 2.29 | 2.18 | 1.79 | 1.04× | 2.29 | 2.75 |
| `copy` | 1413.5 | 1397.5 | 487.8 | 332.2 | 0.99× | 5.15 | 2.92 |
| `delete` | 1618.3 | 1608.6 | 857.8 | 476.1 | 0.99× | 4.48 | 2.75 |
| `sub` | 498.7 | 486.3 | 133.6 | 72.4 | 0.98× | 14.81 | 2.97 |
| `miss` | 750.0 | 745.0 | 396.6 | 157.1 | 0.99× | 9.67 | 2.97 |
| `ere` | 21.8 | 101.0 | 32.3 | 16.4 | 4.65× | 71.26 | 3.08 |
| `ere-alt` | 38.1 | 45.8 | 38.8 | 29.8 | 1.20× | 157.18 | 3.47 |
| `utf8-ere` | 53.8 | 52.4 | 28.0 | 42.3 | 0.98× | 98.20 | 3.50 |
| `backref` | 79.3 | 83.7 | 8.5 | 17.7 | 1.06× | 86.01 | 3.03 |
| `hold` | 595.8 | 584.0 | 220.7 | 132.5 | 0.98× | 12.33 | 2.97 |
| `exchange` | 471.2 | 473.7 | 335.0 | 211.7 | 1.01× | 15.20 | 2.98 |
| `range` | 347.9 | 895.6 | 348.9 | 196.8 | 2.57× | 8.04 | 2.98 |
| `translate` | 1046.3 | 1042.7 | 435.4 | 305.3 | 1.00× | 6.91 | 3.00 |
| `ascii-y` | 1031.4 | 1032.8 | 98.3 | 157.0 | 1.00× | 6.97 | 3.00 |
| `unicode` | 340.1 | 339.8 | 102.5 | 123.9 | 1.00× | 15.15 | 3.03 |
| `long` | 3019.8 | 2989.2 | 698.9 | 2583.7 | 0.99× | 4.08 | 3.09 |
| `binary` | 228.8 | 219.6 | 63.2 | — | 0.96× | 11.29 | 2.98 |
| `nul` | 529.9 | 498.8 | 132.9 | — | 0.94× | 14.44 | 3.00 |
| `read` | 915.2 | 910.9 | 336.3 | — | 1.00× | 7.90 | 3.09 |
| `write` | 959.9 | 992.9 | 340.0 | — | 1.03× | 7.25 | 3.02 |

### Key workloads and fixtures

The first 16 rows run in `bsed`'s default POSIX mode (`BSED_MODE` and
`POSIXLY_CORRECT` unset). Ordinary rows repeat four tagged lines
(`start`/`middle`/`end`/`other` plus `alpha abc abc beta:123 alpha:42\n`),
yielding 200,000 rows (`7,550,000` bytes). Exact scripts and flags live in
[tests/bench.py](tests/bench.py):

- **Launch and streaming basics:** `startup` (`-n 1p` on a 6-byte `alpha\n`
  file), `copy` (`''`), and `delete` (`d`).
- **Literal and hold-space edits:** `sub` (`s/abc/xyz/g`), `miss`
  (`s/missing/xyz/g`), `hold` (`h;s/alpha/A/;x;G`), `exchange` (`-n` with 20
  `x` commands before `p`), and `long` (`s/needle/hit/g` on 195 records of
  65,543 bytes, `12,780,885` bytes total).
- **Regular expressions:** `ere` (`-E 's/([a-z]+):([0-9]+)/\2=\1/g'`),
  `ere-alt` (`-E 's/(alpha|beta):([0-9]+)/\2=\1/g'`, same output as `ere` but
  with alternation), `utf8-ere` (`-E 's/(é|β)(.)/\2\1/g'` under `en_US.UTF-8`
  on 200,000 27-byte UTF-8 rows, `5,400,000` bytes), `backref`
  (`s/\(a.*\)\1/z/`), and `range` (`-n '/^start/,/^end/p'`).
- **Character translation:** `translate` (`y/abc/ABC/` in `C`), `ascii-y` (the
  same map in `en_US.UTF-8`), and `unicode` (`y/éaβ/αBç/` in `en_US.UTF-8` on
  the `5,400,000`-byte UTF-8 fixture).
- **GNU-mode cases (last 4 rows, `BSED_MODE=gnu`):** macOS `/usr/bin/sed` is
  omitted because these GNU extensions are not portable across dialects.
  `binary` runs `s/abc/q/g` on 200,000 13-byte records with embedded NUL and
  high bytes (`2,600,000` bytes); `nul` runs `-z 's/abc/q/g'` on 200,000
  NUL-terminated records (`7,550,000` bytes); `read` runs `-n 'R extra'` from
  an identical `7,550,000`-byte side file (excluded from reported MiB/s); and
  `write` writes all lines to a new regular file with `-n 'W result'`.

### Tradeoffs: where bsed trails

**Process startup (60-round launch measurement).** Eight rounds are noisy at
~2 ms: in the main table `bsed` looks slightly faster than `34ff70a` (`2.29`
vs. `2.39 ms`). A dedicated 60-round launch run
(`just bench --only startup --rounds 60`) measured medians of **2.23 / 2.23 /
2.13 / 1.75 ms** (`34ff70a` / `bsed` / GNU 4.10 / macOS).

**Short inputs: median wall time in milliseconds** (`--rows 16 --rounds 60`,
same binary SHA-256 digests as the throughput series).

| Workload | `34ff70a` | `bsed` | GNU 4.10 | macOS |
| --- | ---: | ---: | ---: | ---: |
| `ere` | 2.27 | 2.24 | 2.17 | 1.77 |
| `ere-alt` | 2.24 | 2.26 | 2.14 | 1.72 |
| `utf8-ere` | 2.35 | 2.29 | 2.22 | 1.86 |

**Peak RSS and binary size.** In the main series, median
peak child RSS ranged across **2.75–3.50 MiB** for `bsed`, compared with
**2.48–2.91 MiB** for `34ff70a`, **1.97–2.94 MiB** for GNU 4.10, and
**1.23–1.75 MiB** for macOS `/usr/bin/sed`. `bsed` used more RSS than every
comparison editor on each shared workload, peaking on `utf8-ere` (`3.50 MiB`) and
`ere-alt` (`3.47 MiB`). Binary size more than doubled: `bsed` is **1,563,350 bytes** (~1.49 MiB),
versus **704,229 bytes** for `34ff70a`, **271,616 bytes** for GNU 4.10, and
**268,256 bytes** for macOS `/usr/bin/sed`. When minimal startup latency,
memory footprint, or binary size matters most and its dialect suffices, macOS
`/usr/bin/sed` is the lighter choice.

**Slight throughput regressions against `34ff70a`.** Moving off libc regex
brought gains on `ere` (`4.65×`), `range` (`2.57×`), and `ere-alt`
(`1.20×`), but `bsed` was slower than `34ff70a` on 12 of the 19 throughput
cases. The clearest gaps were `nul` (`0.94×`, `498.8` vs. `529.9 MiB/s`) and
`binary` (`0.96×`, `219.6` vs. `228.8 MiB/s`), followed by `sub` (`0.98×`),
`utf8-ere` (`0.98×`, `52.4` vs. `53.8 MiB/s`), and `hold` (`0.98×`). The
remaining gaps were under 1.2%.

## What the regex and I/O cases exercise

`bsed` dispatches each compiled pattern to one of four matching paths:

- **Short ASCII literals (`sub`, `miss`, `long`, `binary`, `nul`, `hold`):**
  Case-sensitive, single-line patterns of 1–64 ASCII non-NUL bytes with no
  regex operators search eligible input directly with `std.bytes.find`.
- **Straight-line byte VM (`ere`, `range`):** Case-sensitive, single-line,
  single-byte (`C`-locale) patterns without alternation, backreferences,
  repeated groups, locale classes, or ambiguous adjacent variable-length terms
  can compile to a straight-line byte VM. It pre-scans mandatory literal bytes and
  returns the match span and subgroup captures in one pass under a work budget,
  promoting the expression once to `pkg/regex`'s linear engine if a
  pathological near-miss exhausts that budget.
- **`pkg/regex` linear engine + second-pass Pike captures (`ere-alt`,
  `utf8-ere`):** Alternation (`(alpha|beta)`) and UTF-8 matching exclude the
  straight-line byte VM. Instead, `pkg/regex`'s linear matcher finds the
  leftmost-longest match span first; only when a replacement references
  subgroups (`\1`–`\9`) does `bsed` run a second pass with an end-anchored
  ordered Pike VM (`(?:...)\z`) over that span to extract capture offsets.
- **Bounded backreference VM (`backref`):** Straight-line single-byte patterns
  with backreferences run in a budgeted backtracking byte VM that reuses a
  per-matcher retry vector, pre-scans mandatory literals, and advances byte
  dots in bulk (`83.7 MiB/s`, `9.8×` GNU 4.10). Non-ASCII UTF-8 lines and
  backreference patterns outside that subset (such as alternation with
  backreferences) fall back to `pkg/regex`'s bounded `PcreMatcher`, which is
  not directly exercised by the 20 benchmark cases above.

Outside regex matching, `y` pre-compiles translation maps once per script and
edits byte/ASCII maps in place. For `write`, a single reusable side buffer
batches consecutive short writes to one regular file and flushes on destination
switch, buffer threshold, before blocking refills or lookahead, before side
reads or shell execution, at EOF, and on error paths. That batching does not
apply to pipes, devices, stdio aliases, `-u` unbuffered mode, BSD lazy-open
mode, large writes, or alternating destinations. Because regular-file writes
are buffered and not `fsync`ed, another process observing the file mid-stream
will not see every line immediately (pass `-u` in GNU mode when immediate
visibility is required), and `-i` in-place transactions do not cover side
files.

## Memory scaling, allocations, and microbenchmarks

`just perf-check` compiles one release binary and runs
[tests/perf_check.py](tests/perf_check.py), which profiles each of the 19
throughput cases (omitting `startup`) in a fresh process via `blood profile
--bin … --json --alloc --runs 1 --warmup 0` at **65,536** and **131,072** rows
(**64** and **128** records for `long`). It enforces exit status `0`, exact
equality of all three counters across the 2× input increase, and whole-process
ceilings of **96 heap allocations**, **4 MiB** cumulative heap bytes, and **1
runtime buffer copy** on 17 cases. The two `pkg/regex` capture cases have
higher whole-process ceilings—**416 allocations / 48 buffer copies** for
`ere-alt` and **272 allocations / 16 buffer copies** for `utf8-ere`—with the
same **4 MiB** cumulative byte limit and the same flat-scaling requirement.

| Workload | Heap allocations | Cumulative bytes | Buffer copies |
| --- | ---: | ---: | ---: |
| `copy` | 27 | 329,088 | 1 |
| `delete` | 18 | 67,792 | 1 |
| `sub` | 37 | 330,920 | 1 |
| `miss` | 36 | 330,848 | 1 |
| `ere` | 48 | 332,768 | 1 |
| `ere-alt` | 373 | 424,568 | 45 |
| `utf8-ere` | 246 | 418,060 | 12 |
| `backref` | 41 | 200,624 | 1 |
| `hold` | 40 | 265,824 | 1 |
| `exchange` | 38 | 340,520 | 1 |
| `range` | 43 | 200,616 | 1 |
| `translate` | 33 | 331,576 | 1 |
| `ascii-y` | 28 | 331,344 | 1 |
| `unicode` | 35 | 331,840 | 1 |
| `long` | 29 | 658,481 | 1 |
| `binary` | 40 | 199,968 | 1 |
| `nul` | 40 | 199,768 | 1 |
| `read` | 45 | 397,712 | 1 |
| `write` | 41 | 331,032 | 1 |

Every row reported identical counts at 65,536 and 131,072 rows. These are
whole-process figures that include startup, script parsing, regex compilation,
and initial buffer growth; absolute counts can shift slightly with temporary
path length. The 65,536-row baseline is large enough to cross 64 KiB I/O buffer
boundaries (very short inputs can finish before buffers reach their steady
capacity). "Buffer copies" tracks Blood runtime buffer-ownership copies, not
`memcpy` calls, bytes moved, or kernel copies. Because `bsed` is written
entirely in Blood, regex compilation and matching allocations are included in
these counters; external child processes spawned by GNU `e` or `s///e` remain
outside them. These results are specific to the tested scripts and inputs. Longer
records, intentional accumulation (`H`, `N`), many operands or `R` cursors,
queued output, or larger scripts all require more memory.

### Separate 32× RSS scaling experiment

In a separate three-run RSS experiment using a 32-byte row (`foo abc bar abc
123456789012345\n`), scaling the input 32× from 65,536 rows (`2 MiB`) to
2,097,152 rows (`64 MiB`) kept median child peak RSS (`wait4`) flat at
**2.91 MiB** for `copy`, **2.95 MiB** for `sub`, and **2.98 MiB** for
`translate` (`C` locale) at both sizes. This experiment probed only those three
bounded-line workloads and did not cover general `pkg/regex` capture scripts or
state-accumulating commands.

### Steady-state kernel budgets and native microbenchmarks

[perf.blood](perf.blood) wraps isolated post-reservation kernels (substitution,
hold transfer, regex address selection, field scanning, byte scanning, and
pre-compiled translation) in `@budget(max_heap_allocs: 0, max_buffer_copies:
0)` tests. `just perf-check` runs those release budget checks, retry-scratch
reuse tests, and four 32-seed property tests before running
[tests/perf_check.py](tests/perf_check.py).

Running `blood bench --samples 7 --min-ms 45 --warmup-ms 70` (`-O3`, peak RSS
`2.1 MiB` across all five targets) measured the five fixed-fixture, effect-free
kernels in [perf.blood](perf.blood):

| Benchmark | Median (ns/iter) | p95 (ns/iter) | Fixture |
| --- | ---: | ---: | --- |
| `bench_hold_transfer` | 3.75 | 3.93 | overwrite + append pair on a 65-byte line |
| `bench_parse_address` | 5.92 | 6.05 | GNU step address `12~3` |
| `bench_parse_substitution` | 88.21 | 89.94 | `s/[a-z]+/<&>/g;` |
| `bench_scan_field` | 55.31 | 57.55 | `[a-z/]+\n/tail` up to `/` |
| `bench_scan_line` | 3.26 | 4.12 | three lines scanned with `std.bytes.find_byte` |

These microbenchmarks exclude regex execution and CLI I/O; treat them as local
kernel diagnostics rather than predictions of end-to-end CLI latency.

## Compiler flags and PGO

`just bench --local --variants --rows 100000 --rounds 6` compared the default
`blood build --release` build against five compiler configurations across all
20 workloads. Every variant passed identical per-workload output SHA-256
checks.

| Build variant | Geometric mean vs. default | Min / max across 20 cases |
| --- | ---: | --- |
| `--opt 2` | 1.004× | 0.94× (`read`) – 1.06× (`startup`) |
| `--opt 3` | 0.998× | 0.97× (`miss`) – 1.03× (`copy`) |
| Thin LTO (`--lto thin`) | 1.020× | 0.96× (`read`) – 1.17× (`unicode`) |
| Full LTO (`--lto full`) | 1.022× | 0.96× (`long`) – 1.16× (`unicode`) |
| Profile-guided (`--pgo`) | 1.105× | 1.01× (`translate`) – 1.29× (`exchange`) |

Keep the default `blood build --release` configuration. The
geometric means weight all 20 cases equally and do not reflect any specific
production mix. LTO results were mixed: both Thin and Full LTO sped up
`unicode` by 16–17% while slowing `read`, `long`, or `startup`.

PGO improved every benchmark row (`1.29×` on `exchange`, `1.21×` on `nul`,
`1.19×` on `unicode`, `1.18×` on `sub`, `1.17×` on `backref`), **but**
[tests/bench.py](tests/bench.py) trains by merging profiles from all 20
benchmark scripts on a separate 8,192-row fixture. That varies input size,
**not** unseen scripts. During the PGO build, Blood reported `0` stale
functions and `1,895` live unprofiled functions across 73 of 78 compilation
units. Before distributing a PGO binary, train on representative production
scripts and re-run correctness checks.

## Scope and limits of these measurements

- **Single environment:** All numbers come from one Apple M5 Pro running macOS
  27.2.1 with warm local-filesystem page cache. Other CPUs, operating systems,
  cold caches, pipes, and slow disks will shift both absolute rates and
  relative margins.
- **Bounded synthetic fixtures:** The 20 CLI cases test single-file streaming
  with fixed short or 64 KiB records. They do not measure unbounded line or
  hold-space growth, multi-file invocations, complex nested alternations,
  case-folded Unicode regexes, or `PcreMatcher` backreference fallbacks.
- **Not a conformance or vendor-parity claim:** Matching SHA-256 digests on
  these 20 scripts proves agreement only on these inputs. For upstream test
  suites, dialect differences, and known mismatches, see
  [the compatibility report](tests/upstream/README.md).

## Reproducing these measurements

Building `bsed` requires only the pinned Blood 0.0.19 toolchain. On a fresh
clone, fetch and verify the locked first-party Blood regex package before the
first build (`blood pkg fetch --offline` verifies an existing cache).

Running the checks and benchmarks also requires `just`, Python 3.10+, and an
`en_US.UTF-8` locale. Rebuilding the C-backed `34ff70a` baseline via `git
archive` (the default) requires a local git checkout containing `34ff70a` and a
C compiler/linker; pass `--baseline PATH` to reuse an existing binary instead.
Running `--variants` also requires `llvm-profdata` (`xcrun llvm-profdata` on
macOS).

`just bench` itself makes **no network downloads**. By default it builds GNU
sed 4.10 from the checksum-verified archive in `.compat/cache/gnu/sed-4.10.tar.xz`
(and uses `/usr/bin/sed` on macOS). Choose one of three setups:

1. **Local only (no GNU build or cache):** pass `--local` to compare only
   `34ff70a` and the working tree.
2. **Existing GNU sed 4.10 binary (offline):** pass
   `--gnu /absolute/path/to/sed-4.10`.
3. **Cached GNU source build (opt-in network step once):** prime
   `.compat/cache/gnu/` with `just compat --only gnu` (downloads and builds
   upstream GNU sed 4.10; see [the compatibility report](tests/upstream/README.md)
   for download and execution notes), then run `just bench`.

```sh
blood pkg fetch                                  # or: blood pkg fetch --offline
just test && just perf-check
blood bench --samples 7 --min-ms 45 --warmup-ms 70
just bench --local --only sub miss translate     # no GNU build or cache
just bench --rows 200000 --rounds 8
just bench --only startup --rounds 60
just bench --only ere ere-alt utf8-ere --rows 16 --rounds 60
just bench --local --variants --rows 100000 --rounds 6
```

Without flags, `just bench` uses 100,000 rows and 6 rounds. Each run writes
`.compat/bench/run-*/results.json` containing revision, dirty status, Blood
toolchain, platform, binary SHA-256 digests and sizes, scripts, input sizes,
validation digests, and raw per-round samples.
