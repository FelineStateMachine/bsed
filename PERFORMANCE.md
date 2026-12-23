# bsed performance report

The largest gains came from avoiding work rather than removing checks. The
editor now compiles translation maps once, searches short literal expressions
in Blood, and batches eligible regular-file writes. On the measured workloads,
**doubling the stream caused no additional Blood allocations, allocated bytes
or buffer copies**. This is about steady state on bounded inputs, not zero
startup cost or all possible scripts.

## Reproduce

Use the pinned Blood 0.0.19, `just`, Python 3.10+, a C compiler and an
`en_US.UTF-8` locale. Run from the repository root with the baseline commit
available locally. The default comparison uses the checksum-verified GNU
sed 4.10 archive from `.compat/cache/gnu/` and, on Darwin, `/usr/bin/sed`.
Prime that cache via the opt-in `just compat --only gnu`, or pass
`--gnu /absolute/path/to/sed-4.10`. The benchmark itself needs no download.

```sh
just test && just perf-check
blood bench --samples 7 --min-ms 45 --warmup-ms 70
just bench --local --only sub miss translate     # no reference build
just bench --rows 200000 --rounds 8
just bench --only startup --rounds 60
just bench --local --variants --rows 100000 --rounds 6
just compat --uutils-control                     # separate, network-capable
```

`just bench` defaults to 100,000 rows and six rounds. It builds both the
working tree and an archive of `0faf318` with `blood build --release`. To
reuse that exact baseline binary pass `--baseline PATH`. Each run writes
`.compat/bench/run-*/results.json` with the revision, dirty flag, toolchain,
platform, binary digests, scripts, input sizes, validation hashes and raw
samples. `--variants` also needs LLVM's `llvm-profdata` via `xcrun` on macOS.

## Release CLI comparison

Apple M5 Pro (arm64), macOS 27.2.1 (26B131), Blood 0.0.19 `#54f5e63e`,
release build at `c1817c8`. Same local filesystem, warm cache. The script
and input bytes are identical across the editors in each row. The harness
first compares SHA-256 of stdout and any output file and requires successful
exits, then runs one untimed warmup with the timed sink. Each pair of rounds
uses a seeded shuffled order and its reverse. Medians include process creation,
script compilation, I/O and exit. Timed stdout goes to `/dev/null`; `W`
actually writes a new file (no fsync). RSS is the median child high-water
mark from `wait4`, not the Python process, total allocations or a machine-wide
peak. No timing thresholds. Small differences can be noise.

The table uses **MiB of main input per second**, except startup (milliseconds
for one six-byte record). Speedup is baseline time divided by new time. The
last columns give new bsed wall time and RSS. Eight rounds, 200,000 ordinary
rows (7,550,000 bytes), or 195 long records of 65,543 bytes. The exact fixtures
and arguments are in [tests/bench.py](tests/bench.py).

| Workload | 0faf318 | bsed | GNU 4.10 | macOS | Speedup | ms | RSS MiB |
|---|---:|---:|---:|---:|---:|---:|---:|
| startup | 2.35 | 2.35 | 2.21 | 1.76 | 1.00× | 2.35 | 2.4 |
| copy | 1308.8 | 1388.0 | 478.1 | 328.0 | 1.06× | 5.19 | 2.7 |
| delete | 1526.2 | 1595.6 | 818.0 | 467.4 | 1.05× | 4.51 | 2.5 |
| sub | 96.2 | 470.1 | 131.1 | 74.7 | 4.89× | 15.32 | 2.7 |
| miss | 282.2 | 704.6 | 387.1 | 168.2 | 2.50× | 10.22 | 2.7 |
| ere | 24.6 | 24.4 | 30.9 | 21.8 | 0.99× | 295.63 | 2.7 |
| backref | 69.1 | 73.0 | 8.3 | 19.2 | 1.06× | 98.66 | 2.7 |
| hold | 211.1 | 551.9 | 218.3 | 143.2 | 2.61× | 13.05 | 2.7 |
| exchange | 330.3 | 473.8 | 317.0 | 220.8 | 1.43× | 15.20 | 2.7 |
| range | 336.7 | 338.7 | 338.1 | 219.6 | 1.01× | 21.26 | 2.7 |
| translate | 499.0 | 974.6 | 410.5 | 290.7 | 1.95× | 7.39 | 2.7 |
| ascii-y | 169.3 | 933.3 | 109.3 | 177.4 | 5.51× | 7.71 | 2.8 |
| unicode | 160.8 | 323.0 | 113.9 | 152.2 | 2.01× | 15.94 | 2.8 |
| long | 2887.0 | 2974.4 | 670.2 | 2551.9 | 1.03× | 4.10 | 2.8 |
| binary | 55.1 | 216.6 | 62.1 | — | 3.93× | 11.45 | 2.6 |
| nul | 95.3 | 494.7 | 129.1 | — | 5.19× | 14.55 | 2.7 |
| read | 573.6 | 832.2 | 313.2 | — | 1.45× | 8.65 | 2.7 |
| write | 13.6 | 906.5 | 320.2 | — | 66.52× | 7.94 | 2.7 |

Common rows use bsed's default POSIX mode. `sub` replaces two `abc` literals
per line, `miss` finds none. `ere` rearranges two word/number capture pairs;
`backref` exercises greedy BRE retries. `hold` includes a substitution and
`G`; `exchange` runs 20 `x` commands then prints. `range` uses anchored regex
addresses. `translate` uses the C locale; `ascii-y` uses the same map in UTF-8;
`unicode` translates multibyte scalars. `long` places a literal near the end
of each record. The last four rows compare GNU mode only: embedded NUL and
high bytes in the C locale, NUL record separators, `R` from a second file
of the same size, and `W` to a regular file. These are not interchangeable
vendor dialects. Read throughput excludes the additional side-file bytes.

The 60-round startup repeat gave **2.25 / 2.27 / 2.15 / 1.78 ms** in table
order. Choose macOS sed for low launch overhead and memory if its semantics
fit. Median peak RSS across cases ranged from 2.38–2.80 MiB for the baseline,
2.42–2.83 for bsed, 1.97–2.90 for GNU, and 1.23–1.75 for macOS. The release
binary grew from 604,837 to 637,956 bytes. bsed is not the smallest editor.

The biggest win, `W` (66.52×), depends on many consecutive short writes to
one regular file. Do not extrapolate it to devices, durability-sensitive
workloads or all sed scripts. General ERE capture/substitution still depends
on libc and remains the main measured throughput gap: 24.4 vs GNU's 30.9
MiB/s, about 1% below baseline and above macOS's 21.8. The range workload
is effectively tied with GNU. Literal and translation gains do not imply a
faster general regex engine. For further work, profile capture-heavy patterns
and multibyte matching separately before considering engine changes; retain
libc as the semantics reference and keep adversarial work bounds.

## Allocation evidence

`just perf-check` builds one release executable and uses `blood profile --bin
… --alloc --json` in a fresh process for each input. It checks successful
completion, exact equality of all three counters at 65,536 and 131,072 fixture
rows, and ceilings of 96 heap allocations, 4 MiB cumulative heap bytes and
one runtime buffer copy. The smaller stream is intentionally long enough to
warm the buffers through varying delimiter/refill alignments. Shorter streams
sometimes stop before the output buffer grows to its final capacity. The long
case uses 64 and 128 records. To reproduce the historical observation without
applying the new limits to old code:

```sh
base=$(mktemp -d)
git archive 0faf318 | tar -x -C "$base"
python3 -B tests/perf_check.py --observe "$base"
```

Representative whole-process counts below include startup, parsing and growth.
Absolute counts can vary with temp path length. Both versions reported **one**
Blood buffer copy for every case at both sizes. That's a runtime ownership
counter, not a count of memcpy operations, bytes moved or kernel copies.
Neither counter includes allocations by libc regex or external processes.

| Workload | Old allocs, small → large | New, both sizes | Old bytes, large | New bytes, both |
|---|---:|---:|---:|---:|
| copy | 66 → 104 | 27 | 337,096 | 329,088 |
| sub | 76 → 114 | 36 | 338,808 | 330,728 |
| ERE | 81 → 119 | 41 | 339,096 | 331,016 |
| backref | 65,614 → 131,188 | 39 | 18,033,984 | 200,248 |
| hold | 79 → 117 | 39 | 273,712 | 265,632 |
| translate | 131,143 → 262,253 | 33 | 8,726,728 | 331,576 |
| ASCII map, UTF-8 | 327,703 → 655,383 | 22 | 38,078,096 | 330,760 |
| Unicode map | 327,703 → 655,383 | 29 | 38,078,096 | 331,256 |
| GNU R | 196,729 → 393,413 | 45 | 37,113,424 | 397,712 |
| GNU W | 65,605 → 131,179 | 41 | 9,514,120 | 331,032 |

In a separate three-run RSS check, increasing a 32-byte row repeated 65,536
times to 2,097,152 times (32×) left bsed at 2.66 MiB for copying and 2.67 MiB
for both C translation and global substitution. These programs have bounded
records and state. A longer record, a growing pattern or hold space, many
operands or `R` cursors, queued output and more complex programs can all need
more capacity. Intentional accumulation with `H` or `N` is not constant-space.

## Engineering decisions

- **First wave.** `Script` owns `y` maps outside the instruction array. A byte
  table or sorted scalar map replaces per-record decoding and map construction.
  Invalid bytes remain distinct from Unicode scalars. The original operands
  are available for debug output. `Matcher` retains its retry vector, including
  across global substitutions; the VM still charges its work budget. Each `R`
  cursor owns reusable scratch and an operand vector. `W` borrows the first
  line. Refill only handles path strings on open or error. A cached delimiter
  lets the flush probe and reader share one SIMD search, invalidated on consume
  or refill. Dispatch updates range state in place and skips it entirely for
  single-address steps. Isolated 100k-row release probes: 20 exchanges plus
  print fell from 11.13 to 9.38 ms; cache reuse alone was near neutral on `p`.
- **Second wave.** The release comparison showed remaining costs in literal
  matching and two system calls per `W` record. After normal regex validation,
  short case-sensitive ASCII literals use `std.bytes.find` on eligible byte
  input. The 64-byte cap bounds worst-case repeated comparisons; non-ASCII
  UTF-8 subjects, folded searches and general regexes keep the existing paths.
  The 100k-row `-n` literal substitution probe fell from 38.15 to 8.82 ms.
  Byte and ASCII-only translations now edit a mutable slice in place; UTF-8
  ASCII `y` plus print fell from 13.17 to 5.63 ms versus the first-wave map.
  A first comparison showed slightly slower BRE retries despite the allocation
  win. Advancing byte-VM dots in bulk, charging the same budget, took the
  retry probe from 53.88 to 48.87 ms. Updating the top retry frame instead
  of pop/push did not help and was dropped.
- **Writes.** One reusable side buffer batches small writes to regular files.
  Flush on destination switch, threshold, before a potentially blocking refill
  or lookahead, side reads, shell execution, stream completion and error paths.
  Never replay a failed partial write. Unbuffered and BSD lazy-open modes,
  pipes, devices, stdio aliases and large writes stay direct. Alternating
  destinations get little batching. This changes when another process can
  observe ordinary regular-file writes within a buffered block; use `-u` in
  GNU mode for immediate writes. In-place transactions do not cover side files.
- **Blood boundaries.** Typed start outcomes and in-place failure stages replace
  integer sentinels; the output sink distinguishes stdout from a descriptor
  borrowed until transaction finish. Match errno, not error text. Linear `Fd`
  transfers stay explicit at open/close; raw numbers remain in persistent
  input and destination state. Embedding an owning `Fd` would make nested
  readers, inputs and vectors linear, requiring consuming cleanup on every
  exit; a partial conversion was rejected. No new C or broader shell access.
  Existing `needs`/`fails` separate effectful paths from pure kernels.
- **Native tests.** [perf.blood](perf.blood) uses private `@budget` wrappers
  with zero heap allocations and zero buffer copies after reservation, plus
  contracts and seeded tests of substitutions, transfers, selection and scans.
  `just perf-check` runs 32 seeds per property and release retry checks. Blood
  0.0.19 requires effect-free benchmark entries: the five native benchmarks
  measure parsing, scanning and hold transfers, **not** full regex execution.
  Use CLI profiles for the latter. On this host the native medians were about
  4 ns per transfer pair, 6 ns per address parse, 93 ns per substitution parse,
  58 ns per field scan and 3 ns per three-line scan. Treat these small fixed
  fixtures as diagnostics, not predictions of CLI latency.
- **SIMD.** Blood's `find_byte` already emits NEON. In a separate native probe
  scanning 64 KiB buffers with 64-byte records, standard and hand-written
  32-byte SIMD both took about 1.4 ns per hit. With 1,024-byte records the
  latter improved 12.25 to 10.02 ns, but on a standalone 24-byte scan it lost
  0.70 to 2.51 ns. Retain the standard implementation. Neither mmap, parallel
  execution nor an arena is justified by these results or the streaming model.

## Build experiments

`--variants` timed the default release and five alternatives, six rounds
on 100,000 rows. The geometric means of default time divided by variant
time across all 18 cases were **1.017×** (`--opt 2`), **0.997×** (`--opt 3`),
**1.019×** (thin LTO), **1.025×** (full LTO) and **1.106×** (PGO). These give
each case equal weight, not an estimate of any particular production mix.
All variants passed the same per-workload output checks.

Keep the ordinary release build as default. LTO was mixed (full LTO improved
Unicode translation but slowed startup and `R`). PGO is promising for fixed
workloads: 1.30× on retries, 1.16× on literal substitution, no benefit on
long records. The harness merges profiles from all scripts on a separate
8,192-row fixture. This tests a different size, **not** unseen scripts. Blood
reported zero stale functions but 1,189 live functions unprofiled across 41/46
units. Train on representative real scripts and repeat correctness checks
before distributing a profile-guided build; no training data is required for
normal use. Hardware performance counters were unavailable, so no cycles or
cache-miss claims are made.

## Correctness and limitations

`just test`: 648 passing cases (85 native, 563 CLI), up from 599. The full
native and CLI suites also passed with ASan and UBSan. Restricted-PATH tests
produced symbolizer warnings, not sanitizer errors. `blood check`, `blood lint`,
`clang -Wall -Wextra -Werror -fsyntax-only regex.c inplace.c` and
`shellcheck -S warning tests/*.sh` passed. Regressions include partial pipe
reads, file aliases and FIFOs, failed in-place edits, malformed UTF-8, NUL,
unterminated records, empty expression reuse and retry exhaustion.

`just compat --uutils-control` was rerun on the final editor. Compared by
suite and test name with the `0faf318` reports, all case statuses and paired
controls matched, **not** all cases passed. The inherited 88 BSD sections in
the GNU suite all pass and are not additive.

| Suite | Pass | Fail | Skip | Timeout |
|---|---:|---:|---:|---:|
| GNU 4.10 control | 64 | 0 | 11 | 0 |
| GNU 4.10 suite | 62 | 2 | 11 | 0 |
| BusyBox | 93 | 3 | 0 | 0 |
| Toybox | 106 | 5 | 0 | 0 |
| FreeBSD | 162 | 9 | 1 | 0 |
| NetBSD | 7 | 2 | 0 | 0 |
| OpenBSD | 9 | 5 | 0 | 0 |
| uutils on GNU 4.10 | 515 | 97 | 18 | 0 |
| uutils on bsed | 513 | 99 | 18 | 0 |
| GNU command differential | 2,000 | 0 | 0 | 0 |
| macOS command differential | 2,000 | 0 | 0 | 0 |
| GNU ERE differential | 1,175 | 24 | 0 | 1 |

The two GNU suite failures require GNU branding/help text. The two additional
uutils failures concern intentional symlink safety. Complex repeated nullable
and anchored ERE alternatives remain a portability gap. The timeout was GNU
reference case `seed490/424`. See [the matrix guide](tests/upstream/README.md)
for the vendor differences and reproduction details.
