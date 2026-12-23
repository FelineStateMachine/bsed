# bsed

A small stream editor written in [Blood](https://blood-lang.org). This is an
initial subset of `sed`, not a drop-in replacement.

```sh
blood build -o bsed
printf 'red red\nblue\n' | ./bsed 's/red/green/g'
printf 'first\nlast\n' | ./bsed -n '$p'
```

## What works

`bsed [-n] SCRIPT` reads standard input. By default it prints each line after
editing. `-n` disables that automatic print. A script is currently empty (no
edits) or a single command:

| Command | Effect |
| --- | --- |
| `p` | Print the line explicitly, even under `-n`. |
| `d` | Skip the rest of the cycle, including automatic printing. |
| `q` | Finish this cycle and exit. |
| `s/old/new/` | Replace the first literal occurrence; append `g` for all. |

Prefix a command with a positive line number or `$` for the last line.
For example, `2q` prints at most two lines. Input is handled as bytes, and
an unterminated final line stays unterminated on automatic output.

Regular expressions, replacement expansions, ranges, multiple commands, and
file arguments are not supported yet.

## Development

`package.blood` pins Blood 0.0.19. Run `just test` to build, check, lint and
run the unit and CLI tests. To exercise another implementation, pass its path
to `sh tests/smoke.sh /path/to/sed`. BSD and GNU sed can differ on edge cases;
record those differences rather than assuming one dialect is universal.
