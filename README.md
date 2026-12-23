# bsed

`bsed` is a streaming `sed` editor written entirely in
[Blood](https://blood-lang.org). It executes scripts directly and never
delegates to another `sed`. By default it targets POSIX.1-2024, with opt-in
modes for common GNU and macOS BSD scripts.

## First edit: check, preview, and back up

Building `bsed` requires only Blood 0.0.19, pinned in `package.blood`. Before
the first build, run `blood pkg fetch` to retrieve and verify the locked regex
source, then build `bsed` and try a substitution on a small config file:

```sh
blood pkg fetch
blood build -o bsed
printf 'host=127.0.0.1\nport=8080\n' > server.conf
./bsed 's/^port=8080$/port=9090/' server.conf
```

```text
host=127.0.0.1
port=9090
```

That run previews the change on stdout without touching `server.conf`.
Inspection is separate: `--check` validates syntax and regular expressions
silently, and `--explain` prints the parsed program for reading rather than a
diff of your data. Both read scripts (including `-f -` for stdin), but neither reads data,
modifies files, or catches runtime errors such as unreadable operands:

```sh
./bsed --check 's/^port=8080$/port=9090/' server.conf
./bsed --explain 's/^port=8080$/port=9090/'
```

To edit `server.conf` in place with a `.bak` backup, choose one dialect. GNU
mode attaches the optional suffix to `-i`:

```sh
./bsed --mode=gnu -i.bak 's/^port=8080$/port=9090/' server.conf
```

Or use macOS BSD syntax, which requires a suffix argument (`-i ''` omits the
backup):

```sh
./bsed --mode=bsd -i .bak 's/^port=8080$/port=9090/' server.conf
```

Either alternative writes `server.conf.bak` and updates `server.conf`.

## Dialects and a local `sed` shim

Pass `--mode=posix` (default), `--mode=gnu`, or `--mode=bsd` as the **first**
argument. POSIX mode omits `-i` and shell execution; GNU mode adds GNU flags,
extensions, and `--sandbox`; BSD mode targets Apple's `/usr/bin/sed`.

`bsed` reads no rc, startup, or project config files and never auto-detects a
dialect. Set `BSED_MODE` (`posix`, `gnu`, or `bsd`) for a wrapper or session; a
leading `--mode=...` overrides it.

To test existing scripts against `bsed` as `sed` without touching your system,
create a project-local shim:

```sh
just shim gnu   # or: just shim bsd
PATH="$PWD/.compat/bin/gnu:$PATH" sed -n '1p' server.conf
```

## Safety

**In-place editing.** Targets must be regular files. By default `bsed` refuses
a final symlink instead of replacing it; GNU `--follow-symlinks` edits the
resolved target, leaves the link intact, and applies any backup suffix to the
target. Combining `-n` with `-i` and no explicit print can empty a file.

**GNU shell execution and `--sandbox`.** Only GNU mode supports `e` and
`s///e`; both run `/bin/sh -c` with your privileges and can execute text
derived from input, so trust both script and data. Passing
`--mode=gnu --sandbox` rejects scripts using shell commands or file read/write
commands before execution, even in unreachable branches. It is a script
restriction, not OS isolation: it does not limit `-f`, file operands, `-i`, or
CPU and memory.

## Install, completions, and removal

Install a release binary and manual page under a prefix you control without
replacing `sed` or editing `PATH`:

```sh
prefix="$HOME/.local"
blood pkg fetch           # or: blood pkg fetch --offline
blood build --release -o bsed
mkdir -p "$prefix/bin" "$prefix/share/man/man1"
install -m 755 bsed "$prefix/bin/bsed"
install -m 644 man/bsed.1 "$prefix/share/man/man1/bsed.1"
```

Remove both files with:

```sh
rm "$prefix/bin/bsed" "$prefix/share/man/man1/bsed.1"
```

Opt-in, mode-aware completions live in `completions/`—pick the line for your
shell:

```sh
source completions/bsed.bash                                          # Bash 3.2+
fpath=("$PWD/completions" $fpath); autoload -Uz compinit && compinit  # Zsh
source completions/bsed.fish                                          # Fish
```

## Reference

Run `./bsed --help` for the selected dialect or `just test` for the offline suite.

Exit codes: `0` success, `1` usage/script/sandbox/regex error, `2` I/O or
commit failure, `4` refused in-place edit or fatal GNU regex error (GNU `q`/`Q`
can exit with a status mod 256).

See the [manual page](man/bsed.1) (`mandoc man/bsed.1`) for command syntax,
options, environment variables, and full exit-status details, the
[compatibility guide](tests/upstream/README.md) for upstream suites and vendor
differences, and the [performance report](PERFORMANCE.md) for historical
benchmark numbers, methodology, and allocation scaling.
