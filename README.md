# bsed

A streaming [sed](https://pubs.opengroup.org/onlinepubs/9799919799/utilities/sed.html)
implementation in [Blood](https://blood-lang.org), targeting POSIX.1-2024.
It runs scripts itself; it does not invoke another `sed`.

```sh
blood build -o bsed
printf 'red red\nblue\n' | ./bsed 's/red/green/g'
printf 'a:1\nb:22\n' | ./bsed -En 's/^([^:]+):([0-9]+)$/\2=\1/p'
printf 'first\nmiddle\nlast\n' | ./bsed -n '1h;$ { G;p; }'
printf 'a\nb\nc\n' | ./bsed -n '$!N;P;D'
```

## Trying it as `sed`

POSIX is the default. Select **one dialect per invocation** with a leading
`--mode=gnu`, `--mode=bsd` (macOS), or `--mode=posix`. The flag overrides
`BSED_MODE`. The modes support common scripts, not every vendor extension.

```sh
just shim gnu
PATH="$PWD/.compat/bin/gnu:$PATH" sed -n '0,/^end$/p' input
just shim bsd
PATH="$PWD/.compat/bin/bsd:$PATH" sh ./my-script.sh
```

`just shim` builds `bsed` and writes a local launcher named `sed`. The PATH
assignment affects only that command and its children; absolute calls to
`/usr/bin/sed` still use Apple's editor. Nothing is installed system-wide.
Test scripts on disposable data before using them to change real files.

| | GNU mode | macOS BSD mode |
| --- | --- | --- |
| Edit without backup | `./bsed --mode=gnu -i 's/a/b/' file` | `./bsed --mode=bsd -i '' 's/a/b/' file` |
| Keep a backup | `-i.bak` or `--in-place=.bak` | `-i .bak` or `-i.bak` |
| Other common options | `-r -s -u -z -b -l N`, long option names | `-r -a -l -u` |
| At EOF on `N` | Auto-print unless `-n` or `POSIXLY_CORRECT` | Don't auto-print |
| At `q` | Print first, then pending text | Print first; preserve missing final LF |

GNU mode also supports stepped and relative addresses, `0,/RE/`, `0r`,
`F Q R T W v z`, numeric quit statuses, `M`, `l N`, and replacement case
conversion. GNU `--posix` requests GNU's stricter script syntax and warnings;
it is not the same as bsed's default POSIX mode. GNU `--debug` prints the
parsed program and traces input, commands and editing cycles to stdout.
macOS mode uses Darwin's non-enhanced regex syntax on macOS, BSD script
separators, `,+N`, `COLUMNS` for `l`, lazy `w` opens with `-a`, and BSD
range and unterminated-line behavior. `-s` and both forms of `-i` restart numbering,
ranges, and hold space for each operand.

**GNU command execution.** Only GNU mode supports `e` and `s///e`. These
run `/bin/sh -c` with your privileges. A bare `e` executes the pattern space;
`s///e` can execute text derived from input. Trust both the script and any
input used to form commands. Embedded NUL in a command is rejected.
`--sandbox` rejects the entire program before editing if it contains `e`,
`r`, `R`, `w`, `W`, `s///e` or `s///w`, even in an unreachable branch.
This is a script restriction, not OS isolation: it does not block `-f`,
input operands, `-i` or resource exhaustion.

**In-place safety.** The input must be a regular file. By default bsed refuses
a final symlink instead of replacing it as GNU sed does. In GNU mode,
`--follow-symlinks` resolves the target, leaving the link intact and applying
any backup suffix to the target path. The editor writes a temporary file in the same directory, checks and closes it,
then renames it over the input. A requested backup uses a hard link and may
replace an existing backup. GNU suffixes can interpolate `*`. Errors can
leave earlier files edited or a backup updated; the whole command is not a
transaction. Hard links to the input continue to name the original data.
Ownership and ordinary permission bits are retained, not set-ID bits, ACLs
or extended attributes. A crash can leave a temporary file. As with sed,
`-n -i` without an explicit print can empty a file; `w` destinations are
separate writes, not protected by the in-place transaction.

**Remaining differences.** `--version` identifies bsed, not GNU sed. The
trace is not identical to GNU's (notably, it lacks regex register dumps).
Error text, option parsing, malformed encodings, regex behavior and some
exit statuses differ. On Darwin, a bounded byte matcher handles a subset
of GNU intervals above libc's repeat limit on ASCII data. It does not cover
all group, case-folding or multibyte combinations. BSD mode targets macOS,
not FreeBSD `-I` or OpenBSD's bare `-i`. See [compatibility testing](tests/upstream/README.md).

## POSIX usage

```text
bsed [-En] [--] SCRIPT [FILE ...]
bsed [-En] (-e SCRIPT | -f SCRIPT_FILE) ... [--] [FILE ...]
```

`-n` suppresses automatic printing, as does `#n` at the start of the script.
`-E` selects extended rather than basic regular expressions. Repeated `-e`
and `-f` options form one script in argument order, with a newline inserted
between additions when the preceding one was `-e`.

With no file operands, input comes from stdin. `-` also names stdin. Files
share line numbers, address ranges, hold space and the last regular expression.
`$` selects the last line across all operands, including trailing empty files.
Input is read on demand, so `1q` can exit while the writer is still connected.

Commands accept line numbers, `$`, `/RE/`, alternate delimiters such as
`\%RE%`, inclusive address pairs and `!` negation where applicable. Separate
commands with newlines or, when allowed, semicolons. A filename after `r`,
`w` or `s///w` extends to the end of its script line.

| Commands | Purpose |
| --- | --- |
| `p P = l` | Print pattern space, its first line, the line number or an escaped listing. |
| `d D n N q` | Delete, restart, read, append the next line or quit. |
| `h H g G x` | Copy, append or exchange pattern and hold spaces. |
| `s y` | Substitute matches or translate characters. |
| `a i c r w` | Append, insert, change, read or write text. |
| `{ } : b t #` | Group commands, label, branch, test substitutions or comment. |

`s/RE/replacement/` supports `&`, `\1` through `\9`, an occurrence number,
`g`, `i`, `p` and `w file`. An empty RE reuses the last expression actually
executed, even if it did not match. Use `\n` in an RE to match an embedded
newline. In a replacement or `a`, `i`, `c` text, escape an actual newline
with a backslash to continue onto another line.

## Default-mode compatibility notes

- `N` at EOF exits **without** automatically printing the old pattern space.
  Queued `a` and `r` output is written before `q`, but after automatic
  printing at normal script end. `l` marks each line with `$`.
- A range starts when its instruction sees a matching pattern space. A
  numeric start skipped by a branch, deletion or input read is not applied
  retroactively. GNU sed differs in some of these cases.
- POSIX specifies text inputs. As an extension, ordinary output preserves a
  missing final newline; `q` finishes a pending output line. Use `LC_ALL=C`
  for arbitrary bytes. UTF-8 locales support multibyte characters in scripts,
  delimiters, translations and listings. Other multibyte encodings are not
  supported. Use a vendor mode for in-place editing.
- Regular expressions use the host libc via `regex.c` (`REG_STARTEND` is
  required). On macOS, `bre.blood` handles a subset of backreferences that
  Darwin matches incorrectly, with a work limit for pathological backtracking.
  Complex nested or repeated anchored alternatives and some multibyte
  backreferences can still vary by libc. This is not a conformance claim.

## Development

`package.blood` pins Blood 0.0.19. Building also needs a C compiler and system
headers. `just test` builds the CLI, runs compiler checks, lint and unit tests,
then runs the offline shell and Python 3 suites for POSIX, files, UTF-8,
streaming, GNU commands, tracing, symlinks and macOS behavior. The UTF-8
suite skips if no suitable locale is installed. For reference comparisons,
try `sh tests/posix.sh /usr/bin/sed` or `python3 tests/bsd.py /usr/bin/sed`.
Vendor dialects are useful references, not interchangeable test oracles.

`just compat` is a **separate, opt-in** networked compatibility run. It
builds a pinned GNU reference and runs seven upstream sources plus seeded
GNU/macOS comparisons. See [the runner guide](tests/upstream/README.md)
for prerequisites, coverage, report format and limitations.

For an optimized binary, use `blood build --release -o bsed`. `just perf-check`
checks warmed allocation budgets and release CLI allocation scaling offline.
`just bench --local` compares release builds against `0faf318`; `just bench`
also uses GNU sed 4.10 and, on Darwin, macOS sed. See the
[performance report](PERFORMANCE.md) for setup, measurements, compiler
experiments and limitations. Ordinary regular-file `w` writes may be batched;
use GNU mode `-u` when another process needs immediate visibility.
