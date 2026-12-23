# Build a development binary in the repository root.
build:
    blood build -o bsed

# Run compiler checks, unit tests and black-box CLI tests.
test: build
    blood check
    blood lint bsed
    blood test
    sh tests/smoke.sh ./bsed
    sh tests/posix.sh ./bsed
    sh tests/files.sh ./bsed
    sh tests/utf8.sh ./bsed
    sh tests/debug.sh ./bsed
    python3 tests/modes.py ./bsed
    python3 tests/help.py ./bsed
    python3 tests/errors.py ./bsed
    python3 tests/inspection.py ./bsed
    python3 tests/follow.py ./bsed
    python3 tests/gnu.py ./bsed
    python3 tests/regex_cases.py ./bsed
    python3 tests/writebuf.py ./bsed
    python3 tests/bsd.py ./bsed
    sh tests/completions.sh

# Opt-in vendor compatibility matrix (downloads pinned upstream sources).
[positional-arguments]
compat *args: build
    python3 -B tests/upstream/run.py "$@"

# Create a project-local sed command, without touching the system PATH.
shim mode: build
    #!/bin/sh
    set -eu
    mode={{quote(mode)}}
    case "$mode" in gnu|bsd|posix) ;; *) echo 'use gnu, bsd or posix' >&2; exit 1;; esac
    dir=.compat/bin/$mode
    mkdir -p "$dir"
    printf '%s\n' '#!/bin/sh' "export BSED_MODE=$mode" 'exec "$(dirname "$0")/../../../bsed" "$@"' > "$dir/sed"
    chmod 755 "$dir/sed"
    echo "$PWD/$dir/sed"

# Interleaved release CLI comparison. See PERFORMANCE.md for setup.
[positional-arguments]
bench *args:
    python3 -B tests/bench.py "$@"

# Native zero-budget tests, deterministic seeds and release allocation scaling.
perf-check:
    blood test --release -k steady-state -k 'retry scratch'
    blood test --release -k seeded --seeds 32
    python3 -B tests/perf_check.py
