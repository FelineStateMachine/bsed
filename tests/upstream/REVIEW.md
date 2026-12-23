# Compatibility review of 1a0c732

`agy` Neon reviewed the original editor, input, output, address, BRE,
regex and main sources. These are the findings **after** checking them
against the program, POSIX.1-2024 and both vendor editors. The reviewer
rated all three high; two are primarily dialect disagreements.

1. **Wrong matching after an empty case-insensitive substitution.** On
   `FOO`, `-n '/foo/p; s//FOO/i; //p'` printed `FOO`: the flag leaked
   into the last address. Scope the extra flag to that substitution in
   POSIX mode. Apple's editor prints nothing; GNU rejects the modifier
   on an empty expression. Both outcomes have CLI regressions.
2. **`q` ordering and final LF.** For input `a` plus LF, an `a` command
   scheduling `X` followed by `q` printed `X` before `a`. The review's
   claim that this violates POSIX was incorrect: [Editing Commands in
   sed](https://pubs.opengroup.org/onlinepubs/9799919799/utilities/sed.html)
   specifies “just before executing the q command”. Keep this default;
   both vendor modes print `a` first. On unterminated input GNU finishes
   the line on `q`, whereas Apple preserves the missing terminator.
3. **Two-address `c` at EOF.** On three lines, `2,5c` with replacement
   `X` retained only line one. GNU agrees; Apple emits `X` as well.
   The BSD mode now emits at EOF. The review's other example (`2N`
   followed by `1,2c`) skips the closing line; GNU likewise does not
   emit the replacement. Do not synthesize an output at a skipped PC.

Separate local probes found three high-impact issues, also covered in
`tests/modes.py`:

- With stdin still open, `-n p` on `first\nsec` stalled until more bytes
  arrived. A partial next record no longer prevents flushing the first
  before a blocking refill. The probes include `n`, `N` and `$`.
- Darwin's BRE workaround exhausted its work budget for `s/\(a*\)\1b/X/`
  on 768 `a` bytes with no `b`. Required literals and a check ahead of a
  backreference now reject impossible matches cheaply. This keeps a finite
  backtracking budget and reports its exhaustion separately.
- A regex error discarded buffered output from earlier records. With
  `2s//X/` on `good\nbad\n`, line one is now visible before the error;
  the same failure in `-i` mode aborts the file's staged edit instead.
