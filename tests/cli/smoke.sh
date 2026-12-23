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

check sequence     'a\n'          'a\nb\n'        -n 'p;s/a/b/;p'
check newline      'a\nb\n'       'x\nb\n'        -n '1s/a/x/
p'
check semi-repl    'oldold\n'     'n;wn;w\n'      -n 's/old/n;w/g;p'
check delete-rest  'a\nb\nc\n'    'a\nc\n'        -n '2d;p'
check quit-rest    'a\nb\nc\n'    'x\nb\n'        '2q
s/a/x/
s/b/y/'
check print-quit   'a\nb\nc\n'    'a\nb\n'        -n 'p;2q'

check range        'a\nb\nc\nd\n' 'b\nc\n'        -n '2,3p'
check range-equal  'a\nb\nc\n'    'b\n'           -n '2,2p'
check range-back   'a\nb\nc\n'    'a\nc\n'        '2,1d'
check range-last   'a\nb\nc\n'    'b\nc\n'        -n '2,$p'
check overlap      'a\na\na\n'    'x\ny\na\n'     '1,2s/a/x/;2,$s/x/y/'

check empty-hold   'a\n'          '\n'            g
check restore      'a\nb\n'       'a\na\n'        '1h;2g'
check hold-append  'a\nb\n'       '\na\nb\n'      -n 'H;$g;$p'
check append-hold  'a\nb\nc\n'    'a\nb\na\nc\na\n' '1h;2,$G'
check exchange     'a\nb\nc\n'    '\na\nb\n'      x
check hold-delete  'a\nb\nc\n'    'b\n'           '1,2h;1,2d;g'
check swap-print   'a\n'          'x\na\n'        'h;s/a/x/;p;x'

check binary       '\0377a\n'     '\0377b\n'      's/a/b/'
check unterminated 'a\nb'         'a\nb'          ''
check final-print  'a\nb'         'b'             -n '$p'

printf '%s: %d/%d passed\n' "$editor" "$((count - failed))" "$count"
[ "$failed" -eq 0 ]
