# Build an optimized binary in the repository root.
build:
    blood build --release --strip-blame --opt 2 {{if os() == 'macos' { '--lto full' } else { '' }}} -o bsed

# Run compiler checks, unit tests and black-box CLI tests.
test: build
    blood check
    blood lint bsed
    blood test
    sh tests/cli/smoke.sh ./bsed
    python3 -B tests/cli/portable.py ./bsed
    sh tests/cli/posix.sh ./bsed
    sh tests/cli/files.sh ./bsed
    sh tests/cli/utf8.sh ./bsed
    sh tests/cli/debug.sh ./bsed
    python3 -B tests/cli/modes.py ./bsed
    python3 -B tests/cli/help.py ./bsed
    python3 -B tests/cli/errors.py ./bsed
    python3 -B tests/cli/inspection.py ./bsed
    python3 -B tests/cli/follow.py ./bsed
    python3 -B tests/cli/gnu.py ./bsed
    python3 -B tests/cli/regex_cases.py ./bsed
    python3 -B tests/cli/writebuf.py ./bsed
    python3 -B tests/cli/bsd.py ./bsed
    sh tests/cli/completions.sh
    python3 -B tests/upstream/test_ci.py
    python3 -B tests/test_bench.py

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

# Interleaved release CLI comparison. See docs/performance.md for setup.
[positional-arguments]
bench *args:
    python3 -B tests/bench.py "$@"

# Native zero-budget tests, deterministic seeds and release allocation scaling.
perf-check:
    blood test --release -k steady-state -k 'retry scratch'
    blood test --release -k seeded --seeds 32
    python3 -B tests/perf_check.py

# Build developer archives and checksums without publishing.
[positional-arguments]
package *targets:
    python3 -B tools/package.py "$@"
