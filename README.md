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

On an Apple M5 Pro, `bsed` ran `s/abc/xyz/g` on 200,000 lines at
483.6 MiB/s compared with 133.6 MiB/s for GNU sed 4.10 and 79.6 MiB/s for
macOS `/usr/bin/sed`.
On a single line, median startup took 2.26 ms versus 2.13 ms for GNU sed and
1.74 ms for macOS `sed`. See the [benchmarks](docs/performance.md) for all
19 streaming workloads and memory use.

## Documentation

See [build and packaging](docs/install.md) for installation, shell completions,
a local `sed` shim, and safety notes on `-i`, GNU `e`, and `--sandbox`. The full
reference is [the manual](man/bsed.1) (`man ./man/bsed.1`).

Windows support is experimental. Both the arm64 and x86_64 PE binaries were
smoke-tested with Windows Python under Wine rather than on native Windows.

[MIT License](LICENSE)
