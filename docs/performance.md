# Performance

All measurements come from source builds compiled with Blood 0.0.19 rather than
prebuilt release downloads: the throughput, short-input, and footprint tables
are 0.1.1-era source measurements, while the fallback tail and allocation
results reflect the current source build.

Across 21 synthetic streaming workloads at 200,000 rows,
`bsed` finished ahead of GNU sed 4.10 on both Apple Silicon macOS
and x86-64 Linux, and ahead of macOS `/usr/bin/sed` on all 17 shared workloads.
`bsed` loses on most short-input launch benchmarks, produces much larger binaries,
and uses more peak RSS on macOS. Synthetic fixtures do not prove universal speed
or dialect conformance; see [the compatibility report](compatibility.md) for
dialect coverage.

## Throughput (MiB/s)

Both machines ran `--rows 200000 --rounds 8`, dividing main-input MiB by median wall time:

- **macOS:** Apple M5 Pro (`arm64`, macOS 27.2.1), native build with `just build`
  flags (`--release --opt 2 --strip-blame --lto full`), compared with GNU sed 4.10
  and `/usr/bin/sed`.
- **Linux:** Native Ryzen 9 6900HX (`x86-64`, Linux 6.12.63, glibc 2.40), running
  a `bsed` binary cross-packaged on Apple Silicon with `just package linux-x86_64`
  (Blood generic CPU target, Zig 0.17.0 linking Blood LLVM IR at `-O2`, trap
  metadata preserved), compared with GNU sed 4.10. Because the Linux binary
  targets a generic CPU without LTO or stripped trap metadata, the macOS and Linux
  `bsed` builds are not identically tuned.

| Workload | Mac bsed | Mac GNU | macOS sed | Linux bsed | Linux GNU |
| --- | ---: | ---: | ---: | ---: | ---: |
| `copy` | 1449.8 | 491.0 | 343.4 | 1199.3 | 620.5 |
| `delete` | 1618.5 | 850.0 | 426.6 | 1614.6 | 1040.3 |
| `sub` | 628.4 | 132.4 | 71.1 | 454.8 | 95.6 |
| `miss` | 786.7 | 394.4 | 174.1 | 646.6 | 409.6 |
| `ere` | 215.1 | 31.7 | 20.9 | 127.9 | 19.5 |
| `ere-alt` | 187.5 | 38.8 | 32.8 | 115.6 | 24.3 |
| `ere-branch` | 54.7 | 37.4 | 35.8 | 26.9 | 23.7 |
| `utf8-ere` | 259.3 | 27.5 | 45.0 | 140.7 | 18.6 |
| `utf8-branch` | 60.1 | 25.4 | 39.4 | 25.3 | 17.2 |
| `backref` | 86.3 | 8.6 | 18.7 | 45.5 | 6.3 |
| `hold` | 618.1 | 217.1 | 147.9 | 487.1 | 170.0 |
| `exchange` | 488.0 | 317.8 | 228.4 | 267.6 | 238.6 |
| `range` | 842.0 | 349.5 | 231.2 | 611.7 | 310.6 |
| `translate` | 1019.3 | 410.5 | 294.3 | 732.4 | 497.1 |
| `ascii-y` | 991.2 | 103.0 | 177.2 | 816.4 | 47.6 |
| `unicode` | 632.5 | 110.8 | 150.7 | 407.8 | 54.4 |
| `long` | 2965.3 | 691.7 | 2572.3 | 3189.5 | 1035.2 |
| `binary` | 284.3 | 63.5 | — | 199.5 | 45.3 |
| `nul` | 633.9 | 134.0 | — | 434.6 | 98.2 |
| `read` | 1029.7 | 325.3 | — | 843.3 | 424.5 |
| `write` | 975.8 | 336.7 | — | 621.1 | 399.3 |

Where patterns fall off the specialized matchers, throughput drops steeply.
Replacing literal branches with variable-length alternation reduces `ere-alt` to
`ere-branch` (187.5 to 54.7 MiB/s on macOS; 115.6 to 26.9 MiB/s on Linux) and
`utf8-ere` to `utf8-branch` (259.3 to 60.1 MiB/s on macOS; 140.7 to 25.3 MiB/s on
Linux). On Linux, `ere-branch` (26.9 vs 23.7 MiB/s) and `exchange` (267.6 vs 238.6
MiB/s) are close enough to treat as modest edges rather than decisive wins; the
same holds for `long` against macOS `/usr/bin/sed` (2965.3 vs 2572.3 MiB/s).

## Short-input latency (ms) and footprint

Short-input latency measures 60 rounds at 16 rows plus `startup` (`-n 1p` on a
6-byte `alpha\n` file) for the six launch and ERE cases:

| Workload | Mac bsed | Mac GNU | macOS sed | Linux bsed | Linux GNU |
| --- | ---: | ---: | ---: | ---: | ---: |
| `startup` | 2.17 | 2.07 | 1.67 | 1.21 | 0.90 |
| `ere` | 2.21 | 2.17 | 1.75 | 1.25 | 1.05 |
| `ere-alt` | 2.25 | 2.15 | 1.75 | 1.18 | 1.01 |
| `ere-branch` | 2.30 | 2.20 | 1.77 | 1.35 | 1.02 |
| `utf8-ere` | 2.30 | 2.33 | 1.92 | 1.30 | 2.00 |
| `utf8-branch` | 2.30 | 2.32 | 1.87 | 1.55 | 2.03 |

- **macOS:** `/usr/bin/sed` leads every short-input case by 0.38–0.53 ms. GNU sed
  4.10 leads `bsed` on `startup`, `ere-alt`, and `ere-branch` by 0.10 ms and on
  `ere` by 0.04 ms; `utf8-ere` (2.30 vs 2.33 ms) and `utf8-branch` (2.30 vs 2.32
  ms) are effective ties between `bsed` and GNU sed.
- **Linux:** GNU sed 4.10 leads `startup` and the three C-locale ERE cases (`ere`,
  `ere-alt`, `ere-branch`) by 0.17–0.33 ms. `bsed` finishes ahead on the two UTF-8
  ERE short-input cases (`utf8-ere`: 1.30 vs 2.00 ms; `utf8-branch`: 1.55 vs 2.03
  ms).

Footprint also favors the smaller C binaries:

- **macOS binary size:** `bsed` is 1.13 MiB (1,179,750 bytes) vs 265 KiB (271,616
  bytes) for GNU sed 4.10 and 262 KiB (268,256 bytes) for macOS `/usr/bin/sed`.
- **macOS peak RSS:** Across the 22 workloads (18 for `/usr/bin/sed`), `wait4`
  median peak RSS is 2.52–3.28 MiB for `bsed`, 1.97–2.91 MiB for GNU sed 4.10, and
  1.23–1.75 MiB for macOS `/usr/bin/sed`.
- **Linux binary size:** The cross-packaged `bsed` binary is 1.46 MiB (1,529,200
  bytes) vs 215 KiB (220,520 bytes) for GNU sed 4.10.
- **Linux RSS:** Omitted because `wait4` peak RSS on Linux can include the Python
  launcher's high-water mark, making per-child RSS unreliable.

## Fallback tail latency (p95 ms)

Real inputs mix ordinary lines with occasional malformed UTF-8, non-ASCII text,
or long near-misses. This suite checks whether an early outlier slows the rest
of a file, using the same native hosts and candidate build methods as the
throughput section (not identical revisions) with no vendor runs.

Each case runs 24,000 rows for 200 interleaved process invocations per binary,
with separate SHA-256 output parity against the published `bsed` 0.1.1 binary
on each platform. Values are nearest-rank p95 whole-process wall times (190th
sorted run, covering launch and I/O, not per-line times; p95 needs at least 100
rounds):

| Workload | macOS p95 (ms) | Linux p95 (ms) |
| --- | ---: | ---: |
| `scalar-first` | 4.52 | 7.02 |
| `scalar-last` | 4.42 | 6.85 |
| `scalar-burst` | 4.46 | 6.88 |
| `suffix-first` | 7.46 | 12.07 |
| `suffix-last` | 7.48 | 12.15 |
| `suffix-burst` | 7.46 | 12.06 |
| `choice-first` | 4.58 | 6.14 |
| `choice-last` | 4.21 | 6.31 |
| `choice-burst` | 20.17 | 43.51 |
| `mixed` | 5.38 | 7.80 |
| `mixed-alt` | 5.26 | 7.89 |

- `scalar-*` runs `utf8-ere` with a malformed `0xff` byte; `suffix-*`
  (`-E 's/([a-z]+)ing:/<\1>/g'`) and `choice-*`
  (`-E 's/(user|service).*:([0-9])/\2=\1/g'`) run `C`-locale captures whose long
  near-misses exhaust the VM budget. `*-first` and `*-last` reorder the same
  bytes; `*-burst` replaces row 1 and every 256th row after (not a same-size
  file).
- `mixed` and `mixed-alt` run `ere` and `ere-alt` under `en_US.UTF-8`, swapping
  `café` for `event` every 100 rows from row 1.

`*-first` and `*-last` stay close here, while repeated `choice` near-misses
remain expensive even when the fast path recovers. On Linux, substitute
`python3 -B tests/bench.py --candidate /path/to/bsed` for `just bench`:

```sh
just bench --local --tail --baseline /path/to/bsed-0.1.1 --rows 24000 --rounds 200
```

## Workloads and fixtures

`startup` and the first 17 throughput workloads run in POSIX mode (`BSED_MODE` and
`POSIXLY_CORRECT` unset). Ordinary rows repeat four tagged lines
(`start`/`middle`/`end`/`other` plus `alpha abc abc beta:123 alpha:42\n`),
yielding 200,000 rows (`7,550,000` bytes). Exact scripts and flags live in
[tests/bench.py](../tests/bench.py):

- **Launch and streaming basics:** `startup` (`-n 1p` on a 6-byte `alpha\n` file),
  `copy` (`''`), and `delete` (`d`).
- **Literal and hold-space edits:** `sub` (`s/abc/xyz/g`), `miss`
  (`s/missing/xyz/g`), `hold` (`h;s/alpha/A/;x;G`), `exchange` (`-n` with 20 `x`
  commands before `p`), and `long` (`s/needle/hit/g` on 195 records of 65,543
  bytes, `12,780,885` bytes total).
- **Regular expressions:** `ere` (`-E 's/([a-z]+):([0-9]+)/\2=\1/g'`), `ere-alt`
  (`-E 's/(alpha|beta):([0-9]+)/\2=\1/g'`, same output as `ere` with literal
  alternation), `ere-branch` (`-E 's/(alpha|be[a-z]+):([0-9]+)/\2=\1/g'`,
  replacing the second alternative with a variable-length branch), `utf8-ere`
  (`-E 's/(é|β)(.)/\2\1/g'` under `en_US.UTF-8` on 200,000 27-byte UTF-8 rows,
  `5,400,000` bytes), `utf8-branch` (`-E 's/(é|β+)(.)/\2\1/g'` under `en_US.UTF-8`
  on the same `5,400,000`-byte fixture), `backref` (`s/\(a.*\)\1/z/`), and `range`
  (`-n '/^start/,/^end/p'`).
- **Character translation:** `translate` (`y/abc/ABC/` in `C`), `ascii-y` (the
  same map in `en_US.UTF-8`), and `unicode` (`y/éaβ/αBç/` in `en_US.UTF-8` on the
  `5,400,000`-byte UTF-8 fixture).
- **GNU-mode cases (last 4 rows, `BSED_MODE=gnu`):** macOS `/usr/bin/sed` is
  omitted because these GNU extensions are not portable across dialects. `binary`
  runs `s/abc/q/g` on 200,000 13-byte records with embedded NUL and high bytes
  (`2,600,000` bytes); `nul` runs `-z 's/abc/q/g'` on 200,000 NUL-terminated
  records (`7,550,000` bytes); `read` runs `-n 'R extra'` from an identical
  `7,550,000`-byte side file (excluded from reported MiB/s); and `write` writes
  all lines to a new regular file with `-n 'W result'`.

### Execution paths behind the numbers

Compiled regexes dispatch to one of five matching paths, alongside fast paths for `y` and `R`:

- **Short ASCII literals (`sub`, `miss`, `long`, `binary`, `nul`, `hold`):**
  Case-sensitive, single-line patterns of 1–64 ASCII non-NUL bytes with no regex
  operators search eligible input directly with `std.bytes.find`.
- **Straight-line byte VM (`ere`, `ere-alt`, `range`):** Case-sensitive,
  single-line, single-byte (`C`-locale) patterns without backreferences,
  repeated groups, locale classes, or ambiguous adjacent variable-length terms
  can compile to a straight-line byte VM. It handles plain sequences (`ere`,
  `range`) and patterns starting with captured literal alternatives (up to 8
  branches) followed by a straight-line suffix (`ere-alt`), resolving earliest
  start, longest end, and branch order on ties under a shared work budget to
  extract match spans and subgroup captures in one pass. Under UTF-8, eligible
  case-sensitive ASCII ERE patterns that need capture extraction (plain
  sequences or leading literal choices, without backreferences, as in `mixed`
  and `mixed-alt`) can use this byte VM on all-ASCII subjects while retaining a
  general Unicode matcher for others. After a work-budget overrun, the VM
  retains its fast plan, caches the `pkg/regex` linear fallback, retries from
  the original offset, and stays linear for the remainder of that substitution;
  per pattern, it defers new fast-path probes for the next 256 subjects of at
  least half the triggering length (rounded down), while shorter subjects can
  still use the fast path without decrementing that count.
- **UTF-8 scalar matcher (`utf8-ere`):** Valid UTF-8 records matched against a
  narrow subset of flat, equal-scalar-width ERE groups built from literals,
  dots, and alternation run through a single capture pass after UTF-8
  validation. Malformed UTF-8 falls back to the general matcher only on the
  affected subject, leaving subsequent valid subjects on the scalar path.
- **`pkg/regex` linear engine + anchored second-pass captures (`ere-branch`,
  `utf8-branch`):** These variable-length alternatives use `pkg/regex`'s general
  linear matcher to find the leftmost-longest match span. If a script never
  references a subgroup (`\1`–`\9`), `bsed` can skip compiling the capture machine. When subgroups are
  referenced, `bsed` runs an anchored second pass to extract subgroup offsets,
  slicing at the chosen match start when left context is not needed.
- **Bounded backreference VM (`backref`):** Straight-line single-byte patterns
  with backreferences run in a budgeted backtracking byte VM that reuses a
  per-matcher retry vector, pre-scans mandatory literals, and advances byte dots
  in bulk. Non-ASCII UTF-8 lines and backreference patterns outside that subset
  (such as alternation with backreferences) fall back to `pkg/regex`'s bounded
  `PcreMatcher`, which is not exercised by these 21 cases.
- **In-place Unicode `y` and direct `R` (`unicode`, `read`):** Unicode `y`
  translates in place when every mapped pair preserves UTF-8 encoded byte width
  (as in `y/éaβ/αBç/`) and uses a scratch buffer only when byte widths change. `R`
  transfers lines from the side file directly without allocating an extra
  per-record scratch buffer.

## Allocation scaling

The [allocation checks](../tests/perf_check.py) run on macOS (`just perf-check`)
and count whole-process Blood heap allocations, cumulative heap bytes, and runtime
buffer copies at 65,536 and 131,072 rows (`long`: 64 and 128 records):

| Workload | Heap allocations | Cumulative bytes | Buffer copies |
| --- | ---: | ---: | ---: |
| `copy` | 26 | 329,024 | 0 |
| `delete` | 17 | 67,728 | 0 |
| `sub` | 36 | 330,856 | 0 |
| `miss` | 35 | 330,784 | 0 |
| `ere` | 46 | 333,152 | 0 |
| `ere-alt` | 53 | 335,560 | 0 |
| `ere-branch` | 350 | 423,298 | 49 |
| `utf8-ere` | 40 | 333,136 | 0 |
| `utf8-branch` | 234 | 421,808 | 15 |
| `backref` | 40 | 200,816 | 0 |
| `hold` | 39 | 265,760 | 0 |
| `exchange` | 36 | 340,392 | 0 |
| `range` | 43 | 201,200 | 0 |
| `translate` | 32 | 331,512 | 0 |
| `ascii-y` | 26 | 331,136 | 0 |
| `unicode` | 32 | 331,560 | 0 |
| `long` | 28 | 658,417 | 0 |
| `binary` | 39 | 199,904 | 0 |
| `nul` | 39 | 199,704 | 0 |
| `read` | 42 | 397,216 | 0 |
| `write` | 39 | 330,864 | 0 |
| `scalar-burst` | 219 | 418,588 | 11 |
| `suffix-burst` | 218 | 279,402 | 22 |
| `choice-burst` | 274 | 308,352 | 26 |
| `mixed` | 221 | 399,402 | 14 |
| `mixed-alt` | 340 | 425,288 | 44 |

All 26 cases—the original 21 workloads plus the three `*-burst` cases, `mixed`,
and `mixed-alt`—report the exact same
`(allocations, cumulative bytes, buffer copies)` triple when doubling the row
count. Nineteen workloads report zero buffer copies; the remaining seven
(`ere-branch`, `utf8-branch`, the three `*-burst` cases, `mixed`, and
`mixed-alt`) compile general `pkg/regex` machines, which accounts for their
one-time allocations and buffer copies. Identical triples across two row counts
do not guarantee constant memory universally: longer individual records,
accumulating commands (`H`, `N`), or other patterns still grow buffers.

## Reproducing the measurements

The [harness](../tests/bench.py) verifies exit status and SHA-256 parity on
stdout and side files, runs one warmup, and records median wall time (startup,
script compilation, I/O, and exit) on warm local files, adding nearest-rank p95
when run with at least 100 rounds. Rounds execute in pairs using a seeded
shuffled order across the configured binaries followed by its reverse. Timed
stdout goes to `/dev/null` (`write` creates a regular file without `fsync`).
The 0.1.1-era throughput and short-input runs above also passed
`--baseline PATH` as an extra `bsed` control omitted from those tables, while
the tail suite runs with `--local` and no vendor editors.

On macOS, after [setup](install.md), run from the repository root with an
`en_US.UTF-8` locale and an existing GNU sed 4.10 binary:

```sh
just bench --gnu /path/to/sed-4.10 --rows 200000 --rounds 8
just bench --gnu /path/to/sed-4.10 --only startup ere ere-alt ere-branch utf8-ere utf8-branch --rows 16 --rounds 60
just perf-check
```

To reproduce the Linux x86-64 setup, package the Linux binary on Apple Silicon
with `just package linux-x86_64`, extract it on the Linux host, and invoke the
harness directly:

```sh
python3 -B tests/bench.py --candidate /path/to/bsed --gnu /path/to/sed-4.10 --rows 200000 --rounds 8
python3 -B tests/bench.py --candidate /path/to/bsed --gnu /path/to/sed-4.10 --only startup ere ere-alt ere-branch utf8-ere utf8-branch --rows 16 --rounds 60
```

Pass `--local` to skip vendor binaries or `--baseline PATH` to compare against
another `bsed` binary. Omitting `--gnu` builds from
`.compat/cache/gnu/sed-4.10.tar.xz` (`just compat --only gnu` downloads and
executes upstream build code); macOS adds `/usr/bin/sed` automatically. Runs write
raw JSON to `.compat/bench/run-*/results.json`. Use
`just bench --local --variants` to compare compiler flags (including PGO trained
on these same tasks, which requires `llvm-profdata`) and `blood bench` for
internal kernels.
