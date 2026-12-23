# bsed performance

> **Historical report (`c1817c8`).** The timings, allocation tables, and
> compatibility figures below are a historical snapshot recorded at release
> commit `c1817c8` (when `bsed` still called host libc regular expressions).
> They are preserved as provenance, **not** a current speed or compatibility
> claim for the pure-Blood editor. Run `just perf-check` to measure the current
> release, or `just bench` to time it locally.

At release commit `c1817c8` on Apple M5 Pro (macOS 27.2.1, Blood 0.0.19
`#54f5e63e`), `bsed` led GNU sed 4.10 on 15 of 18 measured workloads, tied it
on anchored range printing, and trailed on process startup and general ERE
captures (`24.4` vs. `30.9` MiB/s). It led macOS `/usr/bin/sed` on all 13
common throughput cases, though macOS `sed` started faster and used less RSS.
On the streams tested, **doubling the input caused no additional
Blood heap allocations, allocated bytes, or runtime buffer copies**.

## How fast is bsed against GNU and macOS sed?

All timings below ran on an Apple M5 Pro (arm64) running macOS 27.2.1
(26B131), built with Blood 0.0.19 `#54f5e63e` at release commit `c1817c8`.
Every editor received identical script and input bytes on the same local
filesystem with a warm page cache. Before timing each row, the harness verifies
zero exit status and matching SHA-256 digests on stdout (and any side file),
then runs one untimed warmup against the timed sink. Rounds run in pairs using
a seeded shuffled editor order followed by its reverse.

Medians include process creation, script compilation, I/O, and exit. Timed
stdout goes to `/dev/null`; `write` writes a real new file without `fsync`.
RSS is the median child high-water mark from `wait4`, not the Python harness,
cumulative allocations, or a system-wide peak. There are no timing thresholds,
and small differences can be noise.

The table reports **MiB of main input per second**, except `startup`
(milliseconds for a single 6-byte record). `Speedup` is the pre-optimization baseline (`0faf318`) wall time
divided by `bsed` wall time; the final two columns give `bsed`'s median wall
time and peak RSS. Each throughput row ran eight rounds over 200,000 ordinary
rows (7,550,000 bytes), or 195 long records of 65,543 bytes. Exact fixtures
and flags live in [tests/bench.py](tests/bench.py).

| Workload | `0faf318` | `bsed` | GNU 4.10 | macOS | Speedup | ms | RSS MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `startup` | 2.35 | 2.35 | 2.21 | 1.76 | 1.00× | 2.35 | 2.4 |
| `copy` | 1308.8 | 1388.0 | 478.1 | 328.0 | 1.06× | 5.19 | 2.7 |
| `delete` | 1526.2 | 1595.6 | 818.0 | 467.4 | 1.05× | 4.51 | 2.5 |
| `sub` | 96.2 | 470.1 | 131.1 | 74.7 | 4.89× | 15.32 | 2.7 |
| `miss` | 282.2 | 704.6 | 387.1 | 168.2 | 2.50× | 10.22 | 2.7 |
| `ere` | 24.6 | 24.4 | 30.9 | 21.8 | 0.99× | 295.63 | 2.7 |
| `backref` | 69.1 | 73.0 | 8.3 | 19.2 | 1.06× | 98.66 | 2.7 |
| `hold` | 211.1 | 551.9 | 218.3 | 143.2 | 2.61× | 13.05 | 2.7 |
| `exchange` | 330.3 | 473.8 | 317.0 | 220.8 | 1.43× | 15.20 | 2.7 |
| `range` | 336.7 | 338.7 | 338.1 | 219.6 | 1.01× | 21.26 | 2.7 |
| `translate` | 499.0 | 974.6 | 410.5 | 290.7 | 1.95× | 7.39 | 2.7 |
| `ascii-y` | 169.3 | 933.3 | 109.3 | 177.4 | 5.51× | 7.71 | 2.8 |
| `unicode` | 160.8 | 323.0 | 113.9 | 152.2 | 2.01× | 15.94 | 2.8 |
| `long` | 2887.0 | 2974.4 | 670.2 | 2551.9 | 1.03× | 4.10 | 2.8 |
| `binary` | 55.1 | 216.6 | 62.1 | — | 3.93× | 11.45 | 2.6 |
| `nul` | 95.3 | 494.7 | 129.1 | — | 5.19× | 14.55 | 2.7 |
| `read` | 573.6 | 832.2 | 313.2 | — | 1.45× | 8.65 | 2.7 |
| `write` | 13.6 | 906.5 | 320.2 | — | 66.52× | 7.94 | 2.7 |

### What each workload tests

The first 14 rows run in `bsed`'s default POSIX mode. `sub` replaces two `abc`
literals per line, while `miss` searches for a literal that never occurs. `ere`
rearranges two word/number capture pairs under `-E`, and `backref` exercises
greedy BRE retries. `hold` combines a substitution with `G`; `exchange` runs 20
`x` commands before printing; `range` prints lines matching anchored regex
addresses. `translate` maps ASCII bytes in the `C` locale, `ascii-y` runs the
same map under `en_US.UTF-8`, and `unicode` translates multibyte scalars.
`long` searches for a literal near the end of each 65,543-byte record.

The last four rows compare GNU mode only, because vendor dialects are not
interchangeable: `binary` processes embedded NUL and high bytes in the `C`
locale, `nul` uses `-z` NUL record separators, `read` runs `R` from a second
file of the same size (reported throughput excludes the side-file bytes), and
`write` writes matching first lines to a regular file via `W`.

### Reading the results fairly

**Startup, RSS, and binary size.** A dedicated 60-round `startup` run measured
**2.25 / 2.27 / 2.15 / 1.78 ms** (`0faf318` / `bsed` / GNU 4.10 / macOS).
Across all cases, median peak RSS stayed within 2.38–2.80 MiB for `0faf318`,
2.42–2.83 MiB for `bsed`, 1.97–2.90 MiB for GNU 4.10, and 1.23–1.75 MiB for
macOS. The release binary grew from 604,837 to 637,956 bytes, so `bsed` is not
the smallest editor. If minimal launch latency and memory footprint matter most
and its dialect fits, macOS `/usr/bin/sed` is the lighter choice.

**Where `bsed` trailed or tied at `c1817c8`.** General ERE capture and
substitution (`ere`) was the main throughput gap at 24.4 vs. GNU's 30.9 MiB/s
(~1% below `0faf318` at 24.6, above macOS's 21.8), while `range` was effectively
tied with GNU (338.7 vs. 338.1 MiB/s).

**Batched regular-file writes.** The 66.52× speedup on `write` depends on many
consecutive short writes to a single regular file. It does not apply to pipes,
devices, alternating destinations, or durability-sensitive workloads.

## Does memory stay constant as input grows?

It did on these workloads, which bound record lengths and retained state. `just perf-check` compiles
one release binary and runs `blood profile --bin … --alloc --json` in a fresh
process for each input size. It enforces zero exit status, exact equality of
all three runtime counters between 65,536 and 131,072 rows (64 and 128 records
for `long`), and ceilings of 96 heap allocations, 4 MiB cumulative heap bytes,
and 1 runtime buffer copy. The smaller size is large enough to warm buffers
across delimiter and refill alignments; shorter streams can finish before the
output buffer reaches its final capacity.

| Workload | `0faf318` allocs (small → large) | `bsed` allocs (both) | `0faf318` bytes (large) | `bsed` bytes (both) |
| --- | ---: | ---: | ---: | ---: |
| `copy` | 66 → 104 | 27 | 337,096 | 329,088 |
| `sub` | 76 → 114 | 36 | 338,808 | 330,728 |
| `ere` | 81 → 119 | 41 | 339,096 | 331,016 |
| `backref` | 65,614 → 131,188 | 39 | 18,033,984 | 200,248 |
| `hold` | 79 → 117 | 39 | 273,712 | 265,632 |
| `translate` | 131,143 → 262,253 | 33 | 8,726,728 | 331,576 |
| `ascii-y` | 327,703 → 655,383 | 22 | 38,078,096 | 330,760 |
| `unicode` | 327,703 → 655,383 | 29 | 38,078,096 | 331,256 |
| GNU `R` | 196,729 → 393,413 | 45 | 37,113,424 | 397,712 |
| GNU `W` | 65,605 → 131,179 | 41 | 9,514,120 | 331,032 |

These whole-process figures from `c1817c8` include startup, parsing, and
initial buffer growth; absolute counts can vary slightly with temporary path
length. Both versions reported **one** Blood buffer copy on every case at both
sizes—that counter tracks Blood runtime buffer ownership, not `memcpy` calls,
bytes moved, or kernel copies. The exclusion of libc regex allocations in that
snapshot is historical: `c1817c8` used host libc regex, whereas the current
editor is written entirely in Blood and does not call libc regex (external
child processes remain outside Blood's runtime counters). Run `just perf-check`
to measure the current release.

In a separate three-run RSS check, scaling a 32-byte row 32× (from 65,536 to
2,097,152 rows) kept `bsed` at **2.66 MiB** for copying and **2.67 MiB** for
both `C`-locale translation and global substitution. Longer records, growing
pattern or hold spaces (such as intentional accumulation with `H` or `N`), many
operands or `R` cursors, queued output, and more complex scripts can all need
more memory.

### Native steady-state budgets and microbenchmarks

[perf.blood](perf.blood) wraps hot kernels in private `@budget` functions that
enforce zero heap allocations and zero buffer copies after reservation, along
with contracts and seeded property tests of substitutions, transfers, address
selection, and scans. `just perf-check` runs 32 seeds per property and release
retry checks.

Because Blood 0.0.19 requires effect-free benchmark entries, the five native
`blood bench` targets measure parsing, scanning, and hold transfers rather than
full regex execution (use CLI profiles for regex work). On this host, native
medians were roughly 4 ns per transfer pair, 6 ns per address parse, 93 ns per
substitution parse, 58 ns per field scan, and 3 ns per three-line scan. Treat
these fixed fixtures as local diagnostics, not predictions of CLI latency.

## Why did `c1817c8` perform this way?

Most of the gains measured at `c1817c8` came from avoiding repeated per-record
work rather than removing checks.

**Pre-compiled translations and in-place ASCII edits.** `Script` stores `y`
translation maps outside the instruction array as a byte table or sorted scalar
map instead of decoding operands and rebuilding maps on every line. Invalid
bytes stay distinct from Unicode scalars, and the original operands remain
available for `--debug`. Byte and ASCII-only maps edit a mutable slice in
place; on an isolated 100k-row UTF-8 ASCII `y` plus print probe, in-place
editing cut wall time from 13.17 to 5.63 ms compared to an out-of-place
pre-compiled map.

**Short literal search.** After standard regex validation, case-sensitive ASCII
literals up to 64 bytes search eligible byte input via `std.bytes.find`. The
64-byte cap bounds worst-case repeated comparisons, while non-ASCII UTF-8
subjects, case-folded searches, and general regexes stay on the existing paths.
In a 100k-row `-n` literal substitution probe, this reduced runtime from 38.15
to 8.82 ms.

**Reusable runtime state and dispatch.** `Matcher` retains its retry vector
across global substitutions while charging the same VM work budget, and
advances byte-VM dots in bulk under that budget—bringing a 100k-row BRE retry
probe from 53.88 to 48.87 ms. Each `R` cursor owns reusable scratch and an operand
vector, `W` borrows the first line, and input refills only build path strings
on open or error. A cached delimiter lets the flush probe and reader share one
SIMD scan (invalidated on consume or refill), and command dispatch updates
range state in place while skipping range checks for single-address commands.
In 100k-row release probes, 20 `x` exchanges plus `p` fell from 11.13 to
9.38 ms; delimiter-cache reuse alone was near neutral on `p`.

**Batched regular-file side writes.** A single reusable side buffer batches
small writes to regular files and flushes on destination switch, buffer
threshold, before a potentially blocking refill or lookahead, before side reads
or shell execution, at stream completion, and on error paths. Failed partial
writes are never replayed. Unbuffered mode (`-u`), BSD lazy-open mode, pipes,
devices, stdio aliases, and large writes bypass the buffer, and alternating
destinations see little batching. Because ordinary regular-file writes are
buffered into blocks, another process observing the file mid-stream will not
see every line immediately; pass `-u` in GNU mode when immediate visibility is
required. In-place transactions do not cover side files.

**SIMD scanning.** Blood's `std.bytes.find_byte` already lowers to
NEON on arm64. In a standalone native probe over 64 KiB buffers, hand-written
32-byte SIMD matched the standard scan at ~1.4 ns per hit on 64-byte records,
improved 1,024-byte records from 12.25 to 10.02 ns, and regressed a 24-byte
scan from 0.70 to 2.51 ns, so the standard implementation was kept.

## Do compiler flags or PGO help?

At `c1817c8`, `just bench --local --variants --rows 100000 --rounds 6` compared
the default release build against five alternatives across all 18 workloads.
Every variant passed identical per-workload output checks.

| Build variant | Geometric mean speedup vs. default |
| --- | ---: |
| `--opt 2` | 1.017× |
| `--opt 3` | 0.997× |
| Thin LTO (`--lto thin`) | 1.019× |
| Full LTO (`--lto full`) | 1.025× |
| Profile-guided (`--pgo`) | 1.106× |

Keep the default `blood build --release` configuration. These geometric means
weight all 18 cases equally and do not represent any specific production mix.
LTO results were mixed: full LTO sped up Unicode translation but slowed startup
and `R`.

PGO is useful for fixed workloads—yielding 1.30× on BRE retries and 1.16× on
literal substitution, with no gain on long records—but the harness trains by
merging profiles across all benchmark scripts on a separate 8,192-row fixture.
That tests a different input size, **not** unseen scripts. Blood reported zero
stale functions and 1,189 live unprofiled functions across 41 of 46 units. Before
distributing a PGO binary, train on representative production scripts and
re-run correctness checks; ordinary builds require no training data. Hardware
performance counters were unavailable on this host, so no cycle or cache-miss
claims are made.

## How do I measure the current release or reproduce comparisons?

Building the current `bsed` requires only the pinned Blood 0.0.19 toolchain,
with no separate C compilation steps or other dependency installations. Before
the first build, run `blood pkg fetch` to fetch and verify the locked
first-party Blood regex source (`blood pkg fetch --offline` verifies an
existing cache).

Running the benchmark and check scripts also requires `just`, Python 3.10+, and
an `en_US.UTF-8` locale. Historical `git archive` comparisons (such as
`0faf318` or `c1817c8`) and GNU control builds still need their own toolchains,
including a C compiler, along with a local git checkout containing the baseline
commit. Running `--variants` also requires LLVM's `llvm-profdata` (via `xcrun`
on macOS).

`just bench` itself makes **no network downloads**. By default it uses the
checksum-verified GNU sed 4.10 archive in `.compat/cache/gnu/` (and
`/usr/bin/sed` on Darwin). Either prime that cache first with the opt-in,
network-capable `just compat --only gnu`, pass `--gnu /absolute/path/to/sed-4.10`,
or pass `--local` to compare only `0faf318` and the working tree.

```sh
blood pkg fetch                                  # or: blood pkg fetch --offline
just test && just perf-check
blood bench --samples 7 --min-ms 45 --warmup-ms 70
just bench --local --only sub miss translate     # no reference build
just bench --rows 200000 --rounds 8
just bench --only startup --rounds 60
just bench --local --variants --rows 100000 --rounds 6
just compat --uutils-control                     # opt-in; downloads and runs upstream code
```

`just bench` defaults to 100,000 rows and six rounds, building both the working
tree and a `git archive` of `0faf318` with `blood build --release` (pass
`--baseline PATH` to reuse an existing baseline binary). Each run writes
`.compat/bench/run-*/results.json` with revision, dirty state, toolchain,
platform, binary digests, scripts, input sizes, validation hashes, and raw
samples.

To observe historical `0faf318` allocation counts without applying the new
ceilings to old code:

```sh
base=$(mktemp -d)
git archive 0faf318 | tar -x -C "$base"
python3 -B tests/perf_check.py --observe "$base"
```

## Were semantics preserved at `c1817c8`?

At `c1817c8`, `just test` passed 648 cases (85 native, 563 CLI), also
under ASan and UBSan.

The opt-in `just compat --uutils-control` matrix on that build
matched every case status and paired control from `0faf318` when compared by
suite and test name—meaning no regressions against `0faf318`, **not** that
every upstream case passed.

In that `c1817c8` run, the two GNU suite failures required GNU branding and
help text, and the two additional uutils failures compared to GNU 4.10
reflected intentional symlink safety on `-i`. Complex repeated nullable and
anchored ERE alternatives were a portability gap (24 mismatches); the single
timeout was the GNU reference on case `seed490/424`. See
[the compatibility report](tests/upstream/README.md) for vendor differences,
execution warnings, and reproduction details.
