# Build a development binary in the repository root.
build:
    blood build -o bsed

# Run compiler checks, unit tests and black-box CLI tests.
test: build
    blood check
    blood lint
    blood test
    sh tests/smoke.sh ./bsed
    sh tests/posix.sh ./bsed
    sh tests/files.sh ./bsed
    sh tests/utf8.sh ./bsed
