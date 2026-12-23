# Build a development binary in the repository root.
build:
    blood build -o bsed

# Run compiler checks, unit tests and black-box CLI tests.
test: build
    blood check
    blood lint
    blood test
    sh tests/smoke.sh ./bsed
