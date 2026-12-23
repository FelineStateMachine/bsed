# bsed

A small stream editor written in [Blood](https://blood-lang.org). This is an
initial subset of `sed`, not a drop-in replacement.

```sh
blood build -o bsed
printf 'red red\nblue\n' | ./bsed 's/red/green/g'
printf 'first\nlast\n' | ./bsed -n '$p'
printf 'a\nb\nc\n' | ./bsed -n '1h;2,$G;2,$p'
```

## What works

`bsed [-n] SCRIPT` reads standard input. By default it prints each line after
editing. `-n` disables that automatic print. Separate commands with semicolons
or newlines. An empty script makes no edits.

| Command | Effect |
| --- | --- |
| `p` | Print the line explicitly, even under `-n`. |
| `d` | Skip the rest of the cycle, including automatic printing. |
| `q` | Finish this cycle and exit. |
| `h`, `H` | Copy or append pattern space to hold space. |
| `g`, `G` | Copy or append hold space to pattern space. |
| `x` | Exchange pattern and hold spaces. |
| `s/old/new/` | Replace the first literal occurrence; append `g` for all. |

Each line starts in pattern space. Hold space starts empty and persists
between lines. `H` and `G` insert a newline before the appended text.

Prefix a command with a positive line number, `$` (the last line), or an
inclusive range like `2,5` or `3,$`. The `q` command takes at most one
address. For example, `2q` prints at most two lines. Input is handled as
bytes. On unterminated input, printing and quitting follow GNU sed 4.10:
ordinary output preserves the missing newline, but `q` finishes a pending
output line.

Regular expressions, replacement expansions, and file arguments are not
supported yet.

## Development

`package.blood` pins Blood 0.0.19. Run `just test` to build, check, lint and
run the unit and CLI tests. To exercise another implementation, pass its path
to `sh tests/smoke.sh /path/to/sed`. BSD and GNU sed can differ on edge cases;
record those differences rather than assuming one dialect is universal.
