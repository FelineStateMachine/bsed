#!/bin/sh
# Keep trailing newlines and arbitrary bytes intact: no command substitution for data.
set -eu
export LC_ALL=C
editor=${1:?usage: smoke.sh /path/to/sed}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
count=0
failed=0

check() {
    name=$1
    printf '%b' "$2" > "$tmp/input"
    printf '%b' "$3" > "$tmp/expected"
    shift 3
    count=$((count + 1))
    if "$editor" "$@" < "$tmp/input" > "$tmp/actual" && cmp "$tmp/expected" "$tmp/actual"; then
        return
    fi
    echo "FAIL: $name" >&2
    failed=$((failed + 1))
}

check empty        ''             ''              p
check identity     'a\n\nb\n'     'a\n\nb\n'      ''
check quiet        'a\n'          ''              -n ''
check duplicate    'a\n'          'a\na\n'        p
check explicit     'a\n\nb\n'     'a\n\nb\n'      -n p
check delete       'a\nb\n'       ''              d
check skip         'a\nb\nc\n'    'a\nc\n'        2d
check numbered     'a\nb\nc\n'    'b\n'           -n 2p
check past-end     'a\n'          ''              -n 2p
check last         'a\nb\n'       'b\n'           -n '$p'
check last-empty   'a\n\n'        '\n'            -n '$p'
check drop-last    'a\nb\n'       'a\n'           '$d'
check quit         'a\nb\n'       'a\n'           q
check quiet-quit   'a\nb\n'       ''              -n q
check quit-at      'a\nb\nc\n'    'a\nb\n'        2q
check first        'aa\naa\n'     'xa\nxa\n'      's/a/x/'
check global       'aaaaa\n'      'bba\n'         's/aa/b/g'
check remove       'abc\n'        'ac\n'          's/b//'
check no-recursion 'ab\n'         'aab\n'         's/a/aa/g'
check selected     'aa\naa\n'     'aa\nxx\n'      '$s/a/x/g'
check binary       '\0377a\n'     '\0377b\n'      's/a/b/'
check unterminated 'a\nb'         'a\nb'          ''
check final-print  'a\nb'         'b'             -n '$p'

printf '%s: %d/%d passed\n' "$editor" "$((count - failed))" "$count"
[ "$failed" -eq 0 ]
