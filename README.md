# bsed

`bsed` is a streaming `sed` editor written in [Blood](https://blood-lang.org).
It executes scripts directly and never delegates to another `sed`. By default
it targets POSIX.1-2024, with opt-in modes for GNU and macOS BSD scripts.

You can [download bsed 0.1.0](https://src.rest/cat/bsed/releases/#v0.1.0) as
prebuilt arm64 and x86_64 archives for macOS, Linux (glibc 2.29+), and
experimental Windows.

## Build and try it

From the repository root with [Blood 0.0.19](docs/install.md):

```sh
blood pkg fetch
blood build --release -o bsed
printf 'INFO: ready\nERROR: disk full\n' | ./bsed -n 's/^ERROR: //p'
```

That prints `disk full`. Before running a script on real data, `--explain` shows
how `bsed` parses it and `--check` validates it silently; both read `-f` script
files and compile regexes without processing input data or editing files:

```sh
./bsed --explain -n 's/^ERROR: //p'
```

```text
Program (posix, BRE, LF, quiet):
  s/^ERROR: //p
```

## Dialects

Pass `--mode=posix`, `--mode=gnu`, or `--mode=bsd` as the **first argument**
or set `BSED_MODE` (`posix`, `gnu`, or `bsd`). The flag wins. `bsed` never
auto-detects a dialect or reads a config file.

`bsed` is not a byte-for-byte clone of GNU or macOS `sed`: extended regex
alternation and backreference edge cases can differ, BSD mode omits FreeBSD and
OpenBSD extensions, and `-i` refuses final symlinks by default. See the
[compatibility report](docs/compatibility.md).

## Performance

On `s/abc/xyz/g` over 200,000 lines, a local source build of `bsed` reaches 628.4
MiB/s on an Apple M5 Pro, compared with 132.4 MiB/s for GNU sed 4.10 and 71.1
MiB/s for macOS `/usr/bin/sed`. On a Ryzen 9 6900HX on Linux, a generic-CPU
cross-build of `bsed` reaches 454.8 MiB/s versus 95.6 MiB/s for GNU sed 4.10.

On a single 6-byte line (`-n 1p`), `bsed` starts slower than the system and GNU
binaries: 2.17 ms vs 2.07 ms (GNU) and 1.67 ms (macOS `/usr/bin/sed`) on Apple
Silicon, and 1.21 ms vs 0.90 ms (GNU) on Linux. See
[the benchmarks](docs/performance.md) for all 21 streaming workloads, short-input
timings, memory footprint, allocation checks, and reproduction commands.

## Documentation

See [build and packaging](docs/install.md) for installation, shell completions,
a local `sed` shim, and safety notes on `-i`, GNU `e`, and `--sandbox`. The full
reference is [the manual](man/bsed.1) (`man ./man/bsed.1`).

Windows support is experimental. Both the arm64 and x86_64 PE binaries were
smoke-tested with Windows Python under Wine rather than on native Windows.

[MIT License](LICENSE)
