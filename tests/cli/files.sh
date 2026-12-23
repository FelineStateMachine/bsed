#!/bin/sh
# POSIX.1-2024 sed options, file operands, output scheduling and diagnostics.
set -eu
export LC_ALL=C
editor=${1:?usage: files.sh /path/to/sed}
case $editor in /*) ;; */*) editor=$PWD/$editor ;; esac
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
count=0
failed=0

bytes() {
    printf '%b' "$2" >expected
    if [ -f "$1" ] && cmp -s expected "$1"; then return; fi
    failed=$((failed + 1))
    {
        printf 'FAIL files/%s: %s\n' "$name" "$1"
        printf 'expected: '; od -An -tc expected
        if [ -f "$1" ]; then
            printf 'actual:   '; od -An -tc "$1"
            printf '\n'
        else
            printf 'missing file\n'
        fi
    } >&2
}

# Each invocation gets the same stdin, even in cases with file operands.
run() {
    name=$1
    shift
    count=$((count + 1))
    status=0
    "$editor" "$@" <stdin >stdout 2>stderr || status=$?
}

# name, expected stdout (%b), editor argv...
check() {
    label=$1
    out=$2
    shift 2
    run "$label" "$@"
    if [ "$status" -ne 0 ]; then
        printf 'FAIL files/%s: exit %d\n' "$name" "$status" >&2
        cat stderr >&2
        failed=$((failed + 1))
    else
        bytes stdout "$out"
    fi
}

# Count file contents as separate assertions, including zero-byte outputs.
written() {
    count=$((count + 1))
    bytes "$1" "$2"
}

reject() {
    run "$@"
    if [ "$status" -gt 0 ] && [ "$status" -lt 126 ] && [ -s stderr ]; then return; fi
    printf 'FAIL files/%s: expected error and diagnostic, exit %d\n' "$name" "$status" >&2
    cat stderr >&2
    failed=$((failed + 1))
}

printf 'a\nb\n' >stdin
printf 'c\nd\n' >second
printf 'e\n' >'third file'
printf 'x\n' >./-x
: >empty
printf 's/a/A/\n' >first.sed
printf 's/A/AA/\n' >second.sed
printf '#n silent\n2p\n' >quiet.sed
printf '/a/{\n' >open.sed
printf 'p\n}\n' >close.sed

# Option order builds one script, even across an unfinished group or label.
check script 'a\nb\n' ''
check attached 'b\n' -ne '2p'
check attached-script 'a\n' -n -e1p
check attached-file 'A\nb\n' -ffirst.sed
check clustered 'a\nb\n' -En '/^(a|b)$/p'
check options-end 'a\nb\n' -- ''
check empty-script-file 'a\nb\n' -f empty
check script-files 'AA\nb\n' -f first.sed -f second.sed
check interleave 'X\nY\n' -e 's/b/aB/' -f first.sed -e 's/AB/Y/' -f second.sed -e 's/AA/X/'
check split-group 'A\n' -n -f open.sed -e 's/a/A/' -f close.sed
check split-label 'b\n' -n -e '1b skip' -e p -e ':skip'
check split-text 'a\nhello\nb\n' -e '1a\' -e hello
check comment-ends 'a\n' -n -e '# ignore ;2p' -e 1p
check hash-n 'a\n' '#n quiet
1p'
check hash-file 'b\n' -f quiet.sed
check hash-later 'a\nb\n' -e '# normal' -e '#n'
check comment-only 'a\nb\n' '# p;d'

# Cumulative addresses, state and reads over file boundaries.
check dash-operand 'c\nd\na\nb\ne\n' '' second - 'third file'
check dash-repeat 'a\nb\nc\nd\n' '' - second -
check named-only 'c\nd\ne\n' '' second empty 'third file'
check name-like-option 'x\n' -e p -n -- -x
check repeated-file 'c\nd\nc\nd\n' '' second second
check file-numbers '1\n2\n3\n4\n' -n = stdin empty second
check file-range 'b\nc\n' -n '2,3p' stdin empty second
check file-regex-range 'b\nc\nd\n' -n '/b/,/d/p' stdin second
check file-last 'd\n' -n '$p' stdin second empty empty
check no-lines '' -n '$p' empty empty
check file-next 'c\n' -n '2{ n;p; }' stdin empty second
check file-join 'b:c\n' -n '2{ N;s/\n/:/p; }' stdin empty second
check file-hold 'b\n' -n '2h;3{ g;p; }' stdin second
check first-quit 'e\n' '1,${ q; }' 'third file' absent.input
check file-quit 'a\n' '1q' stdin second

# Early q rewinds any buffered lookahead on seekable stdin.
name=stdin-position
count=$((count + 1))
{ "$editor" -n '1q'; cat; } <stdin >remaining
bytes remaining 'b\n'

# Named outputs are opened before the first cycle, shared, and not truncated
# on subsequent writes. Spaces and semicolons belong to the filename.
check create-unselected '' -n '9w unselected'
written unselected ''
printf 'old\n' >stale
check truncate-empty '' 'w stale' empty
written stale ''
check substitute-unselected '' -n 's/z/Z/w unmatched'
written unmatched ''
check alias-path '' -n '1w alias
2w ./alias'
written alias 'a\nb\n'
check shared-path '' -n 'w shared
s/a/A/w shared
2w shared'
written shared 'a\nA\nb\nb\n'
check file-name '' -n 'w   out file;p'
written 'out file;p' 'a\nb\n'
check multiline-write '' -n 'N;w joined'
written joined 'a\nb\n'
check substitute-write 'A\n' -n 's/a/A/pw changed'
written changed 'A\n'
check identical-write '' -n 's/b/&/w same'
written same 'b\n'
check multi-write 'X\nX\n' -n 's/[ab]/X/gpw copies'
written copies 'X\nX\n'
check ten-outputs '' -n '1w w1
1w w2
1w w3
1w w4
1w w5
1w w6
1w w7
1w w8
1w w9
1w w10'
for path in w1 w2 w3 w4 w5 w6 w7 w8 w9 w10; do written "$path" 'a\n'; done

# a and r enqueue in script order; i, p, = and c write immediately.
printf 'R\nS\n' >insert
printf 'T\n' >'more text'
printf 'tail' >fragment
check read-fragment 'tail' -n '$r fragment'
check read-absent 'a\nb\n' 'r missing'
check read-empty 'a\nb\n' 'r empty'
check read-repeated 'R\nS\nR\nS\n' -n 'r insert'
check read-selected 'a\nb\nT\n' '$r more text'
check read-order 'a\nA\nR\nS\nB\nT\nb\n' '1{
a\
A
r insert
a\
B
r more text
}'
check queue-immediate 'I\n1\na\nR\nS\n' -n '1{
r insert
i\
I
=;p
}'
check queue-delete 'R\nS\nb\n' '1r insert
1d'
check queue-change 'C\nR\nS\nb\n' '1r insert
1c\
C'
# POSIX.1-2024: r is drained before executing q (GNU prints the pattern first).
check queue-quit 'R\nS\na\n' 'r insert
q'
check append-quit 'A\na\n' -e 'a\' -e A -e q
check queue-quiet-quit 'A\n' -n 'a\
A
q'
check queue-next 'a\nR\nS\nB\n' 'r insert
n;s/b/B/'
check queue-join 'R\nS\na\nb\n' 'r insert
N'
check queue-join-eof 'a\nR\nS\n' '2{
r insert
N
}'
check queue-delete-first 'e\nR\nS\n' -n 'p
r insert
D' 'third file'
check queue-restart 'b\nR\nS\n' -n '1{
N
r insert
D
}
p'

# Errors: require nonzero status and a diagnostic, not vendor-specific wording.
reject no-script
reject missing-e -e
reject missing-f -f
reject bad-option -Z
reject missing-script -f absent.sed
reject missing-input p absent.input
reject bad-write 'w missing-dir/output'
reject bad-sub-write 's/a/A/w missing-dir/output'
reject no-previous-re 's//x/'
reject capture-out-of-range 's/\(a\)/\2/'
reject address-overflow '1,18446744073709551616p'
reject unknown-command '@'
reject unclosed-group '1{ p;'
reject extra-brace '}'
reject unknown-label 'b nowhere'
reject unterminated-address '/abc'
reject unterminated-sub 's/a/b'
reject invalid-bre 's/\(a/b/'
reject invalid-ere -E 's/(a/b/'
reject invalid-bracket '/[abc/p'
reject too-many-addresses '1,2q'

printf 'files: %d/%d passed (%s)\n' "$((count - failed))" "$count" "$editor"
[ "$failed" -eq 0 ]
