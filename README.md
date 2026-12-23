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

## Usage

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

## Compatibility notes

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
  supported. GNU/BSD extensions such as in-place editing are not the target.
- Regular expressions use the host libc via `regex.c` (`REG_STARTEND` is
  required). On macOS, `bre.blood` handles a subset of backreferences that
  Darwin matches incorrectly, with a work limit for pathological backtracking.
  Complex nested or repeated anchored alternatives and some multibyte
  backreferences can still vary by libc. This is not a conformance claim.

## Development

`package.blood` pins Blood 0.0.19. Building also needs a C compiler and system
headers. `just test` builds the CLI, runs compiler checks, lint and unit tests,
then compares output bytes in `tests/smoke.sh`, `tests/posix.sh`,
`tests/files.sh` and `tests/utf8.sh`. The UTF-8 suite skips if no suitable
locale is installed. Each script accepts a path to another editor for
comparison, for example `sh tests/posix.sh /usr/bin/sed`. Vendor dialects
are useful references, not interchangeable test oracles.
