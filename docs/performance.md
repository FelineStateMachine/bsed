# Performance

On an Apple M5 Pro, `bsed` led GNU sed 4.10 on all 19 throughput workloads and
macOS `/usr/bin/sed` on all 15 common throughput workloads. Both started
faster than `bsed` on a single line. These synthetic workloads do not prove
universal speed or conformance; see [the compatibility
report](compatibility.md) for dialect coverage.

## Throughput (MiB/s)

Apple M5 Pro (`arm64`, macOS 27.2.1), Blood 0.0.19 (`blood build --release`),
`--rows 200000 --rounds 8`. Rates divide main-input MiB by median wall time.

| Workload | bsed | GNU sed 4.10 | macOS sed |
| --- | ---: | ---: | ---: |
| `copy` | 1468.5 | 480.6 | 324.7 |
| `delete` | 1613.3 | 860.2 | 439.7 |
| `sub` | 483.6 | 133.6 | 79.6 |
| `miss` | 739.0 | 402.7 | 167.4 |
| `ere` | 101.7 | 31.8 | 22.3 |
| `ere-alt` | 45.7 | 39.0 | 33.6 |
| `utf8-ere` | 53.7 | 27.7 | 42.9 |
| `backref` | 84.1 | 8.6 | 17.9 |
| `hold` | 591.6 | 225.2 | 138.5 |
| `exchange` | 487.2 | 333.0 | 213.5 |
| `range` | 907.1 | 349.9 | 220.2 |
| `translate` | 1030.5 | 436.3 | 299.7 |
| `ascii-y` | 1026.1 | 95.4 | 166.5 |
| `unicode` | 335.9 | 116.6 | 149.8 |
| `long` | 2960.8 | 704.1 | 2617.9 |
| `binary` | 223.2 | 63.8 | — |
| `nul` | 515.8 | 133.3 | — |
| `read` | 875.9 | 333.5 | — |
| `write` | 1002.5 | 347.1 | — |

## Launch cost (ms) and footprint

Over 60 rounds at 16 rows plus `startup` (`-n 1p` on a 6-byte `alpha` line),
macOS `/usr/bin/sed` led `bsed` by about half a millisecond:

| Workload | bsed | GNU sed 4.10 | macOS sed |
| --- | ---: | ---: | ---: |
| `startup` | 2.26 | 2.13 | 1.74 |
| `ere` | 2.28 | 2.19 | 1.81 |
| `ere-alt` | 2.34 | 2.19 | 1.76 |
| `utf8-ere` | 2.32 | 2.32 | 1.87 |

The `bsed` binary was larger (1.49 MiB vs 265 KiB GNU, 262 KiB macOS) with
higher `wait4` median peak RSS across all 20 workloads (2.73–3.50 MiB vs
1.97–2.93 MiB GNU, 1.23–1.75 MiB macOS).

## Workloads and fixtures

`startup` and the first 15 throughput rows run in POSIX mode
(`BSED_MODE` and `POSIXLY_CORRECT` unset). Ordinary rows repeat four tagged lines
(`start`/`middle`/`end`/`other` plus `alpha abc abc beta:123 alpha:42\n`),
yielding 200,000 rows (`7,550,000` bytes). Exact scripts and flags live in
[tests/bench.py](../tests/bench.py):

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

### What the regex cases exercise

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
  dots in bulk (`84.1 MiB/s`). Non-ASCII UTF-8 lines and
  backreference patterns outside that subset (such as alternation with
  backreferences) fall back to `pkg/regex`'s bounded `PcreMatcher`, which is
  not directly exercised by the 20 benchmark cases.

## Allocation scaling

The [allocation checks](../tests/perf_check.py) count whole-process Blood heap
allocations, cumulative heap bytes, and runtime buffer copies at 65,536 and
131,072 rows (`long`: 64 and 128):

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

Every case reports the exact same triple at both sizes. That does not
guarantee constant memory universally: longer records, accumulating commands
(`H`, `N`), or other regexes still grow buffers.

## Reproducing the measurements

The [harness](../tests/bench.py) verifies exit status and SHA-256 parity on
stdout and side files, runs one warmup, and takes median wall time (startup,
compilation, I/O, exit) on warm local files. Rounds run in pairs using a
seeded shuffled editor order followed by its reverse. Timed stdout goes to
`/dev/null` (`write` creates a regular file without `fsync`).

After [setup](install.md), run from the repository root with an `en_US.UTF-8`
locale and an existing GNU sed 4.10 binary:

```sh
just bench --gnu /path/to/sed-4.10 --rows 200000 --rounds 8
just bench --gnu /path/to/sed-4.10 --only startup ere ere-alt utf8-ere --rows 16 --rounds 60
just perf-check
```

Pass `--local` to skip vendor binaries or `--baseline PATH` for another
`bsed`. Omitting `--gnu` builds from `.compat/cache/gnu/sed-4.10.tar.xz`
(`just compat --only gnu` downloads and executes upstream code); macOS adds
`/usr/bin/sed` automatically. Results write to
`.compat/bench/run-*/results.json`. Use `just bench --local --variants` for
compiler flags (including PGO trained on these same tasks, requiring
`llvm-profdata`) and `blood bench` for internal kernels.
