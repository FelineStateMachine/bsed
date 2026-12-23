#!/bin/sh
set -eu
editor=${1:?usage: utf8.sh /path/to/sed}
# Pick an available UTF-8 locale; GNU sed and libc both use LC_CTYPE.
locale_name=$(locale -a | grep -Ei '^(en_US|C)\.utf-?8$' | head -n 1)
if [ -z "$locale_name" ]; then echo 'utf8: skipped (no UTF-8 locale)'; exit 0; fi
export LC_ALL=$locale_name
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
count=0
check() {
    count=$((count+1))
    printf '%b' "$1" >"$tmp/in"
    printf '%b' "$2" >"$tmp/want"
    shift 2
    "$editor" "$@" <"$tmp/in" >"$tmp/got"
    cmp "$tmp/want" "$tmp/got"
}
check 'éé😀😀aa\nxéé\nåbåb' '[é][😀][a]\nx[é]\nåbåb' 's/\(.\)\1/[\1]/g'
check 'éé😀😀aa\nxéé\nåbåb' 'éé[😀]aa\nxéé\nåbåb' 's/\(.\)\1/[\1]/2'
check 'xéé\nxé\n' 'xX\n' -n '/\(.\)\1$/s//X/p'
check 'éé😀😀bbxx' '😀:é x:b ' 's/\(.\)\1\(.\)\2/\2:\1 /g'
check 'åbåb\nxéé\n' 'åb\nxéé\n' 's/\(..\)\1/\1/g'
check 'éé😀😀' '[é][😀]' -E 's/(.)\1/[\1]/g'
check 'é\né!\n' '[é]!\n' 'N;s/\(.\)\n\1/[\1]/'
check 'ééxx\n' '!xx\n' 's/^\(.\)\1/!/g'
check 'ééaa\n' 'éé!\n' 's/\(.\)\1$/!/g'
check 'éé\000😀😀' '[é]\000[😀]' 's/\(.\)\1/[\1]/g'
check 'bb\naabaa\n' '[]\n[aa]\n' 's/^\(a*\)b*\1$/[\1]/'
check 'éÉAa\n' '[é][A]\n' 's/\(.\)\1/[\1]/ig'
check 'éÉAa\n' 'XÉXa\n' 's/./X/1;s/./X/3'
check 'é😀a\n' '😀aé\n' 'y/é😀a/😀aé/'
check 'a\n' 'b\n' 'y/aa/bc/'
check 'é\n' 'a\n' 'y/éé/ab/'
check 'é😀a\n' 'É😀a\n' 's🥚é🥚É🥚'
check 'é😀a\n' '_é_😀_a_\n' 's/z*/_/g'
check 'éa\n' 'éa$\n' -n l
check 'x\302\255\342\200\213\342\200\256\357\273\277\n' 'x\\302\\255\\342\\200\\213\\342\\200\\256\\357\\273\\277$\n' -n l
# GNU mode treats malformed input as raw bytes between valid characters.
export BSED_MODE=gnu
check 'a\0320b\n' 'X\0320X\n' 's/./X/g'
check 'a\0320b\n' 'X\0320Y\n' 'y/ab/XY/'
check 'a\0320b\n' '[a]\0320[b]\n' 's/.*/[&]/g'
printf 's/\316/X/' >"$tmp/script"
check 'a\0316b\n' 'aXb\n' -f "$tmp/script"
printf 'y/\316é/a\246/' >"$tmp/script"
check '\0316é\n' 'a\0246\n' -f "$tmp/script"
printf 's\246a\246b\246' >"$tmp/script"
check 'a' 'b' -f "$tmp/script"
printf 's\316a\316b\316' >"$tmp/script"
if "$editor" -f "$tmp/script" </dev/null >"$tmp/got" 2>"$tmp/err"; then exit 1; fi
grep -q 'delimiter character is not a single-byte character' "$tmp/err"
count=$((count + 1))
printf 'utf8: %d/%d passed (%s)\n' "$count" "$count" "$editor"
