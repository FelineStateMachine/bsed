#!/bin/sh
# POSIX.1-2024 sed command cases. Columns: name, input, output, editor argv.
# Only the data columns use printf %b escapes; scripts pass through literally.
set -eu
export LC_ALL=C
editor=${1:?usage: posix.sh /path/to/sed}
case $editor in /*) ;; */*) editor=$PWD/$editor ;; esac
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
count=0
failed=0

check() {
    name=$1
    printf '%b' "$2" >input
    printf '%b' "$3" >expected
    shift 3
    count=$((count + 1))
    status=0
    "$editor" "$@" <input >actual 2>err || status=$?
    if [ "$status" -eq 0 ] && cmp -s expected actual; then return; fi
    failed=$((failed + 1))
    {
        printf 'FAIL posix/%s (exit %d)\n' "$name" "$status"
        cat err
        printf 'expected: '; od -An -tc expected
        printf 'actual:   '; od -An -tc actual
        printf '\n'
    } >&2
}

# Addresses select the current pattern space, not necessarily the input line.
lines='a\nb\nc\nd\ne\n'
check blanks "$lines" 'b\n' -n ' ; ; 2  p;;'
check numbers "$lines" '2\n4\n5\n' -n '2=;4=;$='
check blank-line 'a\n\nb\n\n' '2\n4\n' -n '/^$/='
check negate "$lines" 'a\nd\ne\n' -n '2,3 !p'
check not-last "$lines" '1\n2\n3\n4\n' -n '$!{ =; }'
check edited-address "$lines" 'B\n' -n 's/b/B/;/B/p'
check escaped-slash 'a/b\nab\n' 'a/b\n' -n '/a\/b/p'
check other-delimiter 'a:b\na/b\n' 'a:b\n' -n '\:a\:b:p'
check bracket-delimiter '%\na\n' '%\n' -n '\%[%]%p'
check zero-end-range "$lines" 'b\n' -n '2,0p'
check negated-comment "$lines" "$lines" '!# d'
check negated-label 'a\n' 'a\n' -n 'b ok
d
!:ok
p'
check equal-range "$lines" 'b\n' -n '2,2p'
check last-range "$lines" 'c\nd\ne\n' -n '3,$p'
check mixed-start "$lines" 'b\nc\nd\n' -n '2,/d/p'
check mixed-end "$lines" 'b\nc\nd\n' -n '/b/,4p'
check end-before-start 'x\na\nb\na\na\n' 'a\na\na\n' -n '/a/,2p'
check next-match 'a\nb\na\nc\na\n' 'a\nb\na\na\n' -n '/a/,/a/p'
# A range can open only when this instruction sees its first address.
check range-skipped "$lines" '' -n '1d;1,3p'
check rearm 'a\nb\nb\na\nb\na\nc\n' '3\n' -n '/a/,/b/!{ =; }'
check through-end "$lines" 'c\nd\ne\n' -n '/c/,/z/p'
check two-ranges "$lines" 'b\nc\nc\nd\n' -n '/b/,/c/p;/c/,/d/p'
check range-mutates "$lines" 'a\nx\nx\nx\ne\n' '/b/,/d/s/./x/'

# BRE and ERE, longest match, backreferences, and the last RE actually used.
check bre-literals 'a+(b)?|c\n' 'ok\n' 's/^a+(b)?|c$/ok/'
check bre-bounds 'a aa aaa aaaa\n' 'a * * *a\n' 's/a\{2,3\}/*/g'
check bre-min 'a aa aaaa\n' 'a X X\n' 's/a\{2,\}/X/g'
check bre-pair 'ababc xyxy\n' 'abc xy\n' 's/\([a-z]\{2\}\)\1/\1/g'
check bre-empty-ref 'bb\nabbaa\naabaa\n' 'X\nabbaa\nX\n' 's/^\(a*\)b*\1$/X/'
check bre-longest-ref 'aaaa\n' '[aa][]\n' 's/\(a*\)\(a*\)\1/[\1][\2]/'
check bre-reuse-ref 'abab\nxy\n' 'ab\n' -n '/^\(..\)\1$/s//\1/p'
check bre-nested '1234\n' '12:34:1234\n' 's/\(\(..\)\(..\)\)/\2:\3:\1/'
check bre-repeat 'ababab!\n' 'ab!\n' 's/\(ab\)*/\1/'
check classes '09:A z\n' '09:! z\n' 's/[[:upper:]]/!/g'
check negated 'a0-9B\n' '_0_9_\n' 's/[^0-9]/_/g'
check bracket-first 'a]b-c\n' 'aXbXc\n' 's/[]-]/X/g'
check delimiter-range 'a1b23\n' 'ab\n' 's-[0-9]--g'
check bracket-backslash 'a3\\/\n' 'aXXX\n' 's/[\[:digit:]/]/X/g'
check bracket-slash '\\/\n' 'XX\n' 's/[\/]/X/g'
check bracket-n 'n\\a\n' 'XXa\n' 's/[\n]/X/g'
check bracket-equal 'ab\n' 'Xb\n' 's/[[=a=]]/X/'
check bracket-collating 'a/b\n' 'XXb\n' 's/[[.a.]/]/X/g'
check ere-boundaries 'a\nab\n\n' '_a_\n_ab_\n_\n' -E 's/^|$/_/g'
check ere-reversed 'abc\n' '_abc_\n' -E 's/$|^/_/g'
check ere-null-branch 'xaax\n' '!x!x!\n' -E 's/^|a*/!/g'
check ere-anchor-class '^$a\n' '_^$a_\n' -E 's/^|([$^]+)|$/_\1/g'
check ere-longest 'abab\n' '[ab][ab]\n' -E 's/a|ab/[&]/g'
check ere-leftmost 'abbc\n' 'Xc\n' -E 's/ab+|bbc/X/'
check ere-address 'dog\ncats\ncatfish\n' 'dog\ncats\n' -E -n '/^(cat|dog)s?$/p'
check ere-interval '12/3456\n' '12/[345]6\n' -E 's/[0-9]{3}/[&]/'
check ere-capture 'a:1 bb:22\n' '1=a 22=bb\n' -E 's/([a-z]+):([0-9]+)/\2=\1/g'
check ere-optional 'a ab\n' '<> <b>\n' -E 's/a(b)?/<\1>/g'
check last-address 'cat cat\nrat\n' 'X X\nrat\n' '/cat/s//X/g'
check last-sub 'ab\nac\n' 'ab\n' -n 's/b/b/;//p'
check last-across-cycles 'ab\nba\n' 'ab\nbX\n' -n '1{ /a/p; }
2s//X/p'
check last-failed 'ax\n' 'ax\n' -n '/a/p
s/z/Q/
s//Y/p'
check last-skipped 'ax\n' 'Xx\n' '/a/{
2s/x/Q/
s//X/
}'

# Substitution scanning and replacement decoding.
check nth 'aaaaa\n' 'aaXa\n' 's/aa/X/2'
check nth-miss 'a\naa\n' 'aX\n' -n 's/a/X/2p'
check nth-double 'abcdefghijk\n' 'abcdefghiXk\n' 's/./X/10'
check print-once 'aa\nb\n' 'xx\n' -n 's/a/x/gp'
check print-identical 'ab\n' 'ab\n' -n 's/a/&/p'
check insensitive 'Ab aB AB\n' '<Ab> <aB> <AB>\n' 's/ab/<&>/ig'
check insensitive-nth 'Ab aB AB\n' 'Ab X AB\n' -n 's/ab/X/2ip'
check insensitive-reuse 'A\n' 'X\n' 's/a/a/;s//X/i'
check insensitive-miss 'ABBA\n' '[A]BB[A]\n' 's/\(a\)/-/;/x/b
s/\(a\)/-/;s//[\1]/ig'
check insensitive-reference 'aA Bb AA\n' '[a] [B] [A]\n' 's/\(.\)\1/[\1]/ig'
check insensitive-capture 'ABC\n' 'CBA\n' 's/\(a\)\(b\)\(c\)/\3\2\1/i'
check ninth-group 'abcdefghi\n' 'ia\n' -E 's/(.)(.)(.)(.)(.)(.)(.)(.)(.)/\9\1/'
check ampersands 'cat\n' 'c&aaat\n' 's/a/\&&&&/'
check literal-ref 'ab\n' '\\1-a-b\n' 's/\(.\)/\\1-\1-/'
check escaped-delim 'a:b\n' 'c:d\n' 's:a\:b:c\:d:'
check split 'ab:cd:ef\n' 'ab\ncd\nef\n' 's/:/\
/g'
check empty-pattern-space '\n' '<>\n' 's/^$/<&>/'
check zero-start 'abc\n' '-abc\n' 's/^/-/g'
check zero-end 'abc\n' 'abc-\n' 's/$/-/g'
check zero-all 'ab\n\n' '-a-b-\n-\n' 's/x*/-/g'
check zero-adjacent 'aaba\n' '-b-\n' 's/a*/-/g'
check zero-nth 'ab\n' 'a-b\n' 's/x*/-/2'
check zero-tail 'abb\n' '-b-b-\n' 's/a*/-/g'
check greedy-dot 'abc\n\n' '[abc]\n[]\n' 's/.*/[&]/g'

# Text, change ranges, immediate vs scheduled output.
check insert 'a\nb\n' 'before\nb\n' -n '2i\
before
2p'
check append 'a\nb\n' 'a\nafter\nb\n' '1a\
after'
check text-literal 'a\n' '  ;#&\\\nnext\na\n' 'i\
  ;#&\\\
next'
check empty-text 'a\n' 'a\n\n' 'a\

'
check text-order 'a\n' 'I\na\nA\nB\n' -n 'a\
A
i\
I
a\
B
p'
check change-all 'a\nb\n' 'X\nX\n' -n 'c\
X
p'
check change-one "$lines" 'a\nb\nX\nY\nd\ne\n' '3c\
X\
Y'
check change-range "$lines" 'a\nX\ne\n' '2,4c\
X'
check change-repeat 'a\nb\nc\na\nb\n' 'X\nc\nX\n' '/a/,/b/c\
X'
check change-last "$lines" 'a\nX\n' '2,$c\
X'
check change-negated "$lines" 'X\nb\nc\nX\nX\n' '2,3!c\
X'
check change-reversed "$lines" 'a\nb\nX\nd\ne\n' '3,2c\
X'
check append-change 'a\n' 'C\nA\n' 'a\
A
c\
C'

# Multiline pattern space, new reads and restarts.
check next "$lines" 'a\nB\nc\nD\ne\n' 'n;y/bd/BD/'
check next-quiet "$lines" '2\nb\n4\nd\n' -n 'n;=;p'
check next-eof 'a\n' '' -n 'n;p'
check join-eof 'a\nb\nc\n' 'a\nb\n' 'N'
check join-number "$lines" '2\n4\n' -n 'N;='
check join-last 'a\nb\n' 'a\nb\n' -n 'N;$p'
check first-part 'a\nb\n' 'a\n' -n 'N;P'
check first-empty '\nb\n' '\n' -n 'N;P'
check delete-simple "$lines" '' 'D;p'
check slide "$lines" 'a\nb\nc\nd\ne\n' -n '$!N;P;D'
check restart 'a\nb\nc\n' '2\nb\n3\nc\n' -n '/^a/{
N;D
}
=;p'
check join-address 'a\nb\n' 'a\nb\n' -n 'N;/^a\nb$/p'
check join-sub 'a\nb\nc\n' 'a:b:c\n' 'N;N;s/\n/:/g'
check join-dot 'a\nb\n' 'X\n' 'N;s/^a.b$/X/'
check join-anchors 'a\nb\n' 'a\nb\n' 'N;s/^b/X/;s/a$/Y/'
check translate 'abba\n' 'baab\n' 'y/ab/ba/'
check translate-delim 'a:b\n' 'x:y\n' 'y:a\:b:x\:y:'
check translate-backslash 'a\\b\n' 'a/b\n' 'y|\\|/|'
check translate-newline 'a:b\nc\n' 'a\nb:c\n' 'N;y/:\n/\n:/'
check translate-duplicate 'a\n' 'c\n' 'y/aa/bc/'
check list-empty '\n' '$\n' -n l
check list-backslash '\\\n' '\\\\$\n' -n l
check list-controls '\a\b\f\r\t\v\n' '\\a\\b\\f\\r\\t\\v$\n' -n l
check list-multiline 'a\nb\n' 'a$\nb$\n' -n 'N;l'
check list-octal '\001\0177\n' '\\001\\177$\n' -n l

# Single-byte locales must handle bytes which are not UTF-8 in scripts too.
high=$(printf '\377')
check raw-replace 'a\n' '\0377\n' "s/a/$high/"
check raw-pattern '\0377\n' 'X\n' "s/$high/X/"
check raw-translate '\0377\n' 'X\n' "y/$high/X/"
check raw-delimiter 'a\n' 'b\n' "s${high}a${high}b${high}"
check raw-text 'a\n' 'a\n\0377\n' -e 'a\' -e "$high"
printf 'y/\377/x/\n' >raw.sed
check raw-file '\0377\n' 'x\n' -f raw.sed

# Hold space lifetime and copy vs exchange.
check hold-empty 'a\n' 'a\n\n' G
check hold-leading 'a\n' '\na\n' 'H;g'
check hold-copy 'a\n' 'X\na\n' 'h;s/a/X/;G'
check hold-reverse "$lines" 'e\nd\nc\nb\na\n' -n '1!G;h;$p'
check hold-join 'a\nb\nc\n' 'c\na\nb\n' -n 'N;h;n;G;p'
check hold-survives 'a\nb\nc\n' 'b\na\nc\nb\n' '1{ h;d; }
p;x;p;x;h;d'
check hold-swap 'a\nb\nc\n' 'a\nb\nc\n' -n '1h;1!H;$x;$p'

# Nine short input lines fill exactly 8192 bytes (eight embedded LFs).
chunk=$(printf '%01023d' 0)
pair="$chunk\n$chunk\n"
full="$pair$pair$pair${pair}x\n"
check capacity "$full" "$full" -n '1h;1!H;$g;$p'

# Group entry is tested once. Branch targets and t's reset rules.
check group-once 'a\nb\n' 'X\n' -n '/a/{ s/a/X/;p; }'
check group-nested "$lines" 'b\nD\n' -n '2,4{
/c/!{
s/d/D/;p
}
}'
check branch-end 'a\nb\n' 'a\nX\n' '1b
s/./X/'
check branch-forward 'a\nb\n' 'a\n' -n '/a/b keep
d
:keep
p'
check branch-labels 'a\nb\n' 'b\n' -n '1b abcdefg1
b abcdefg2
:abcdefg1
d
:abcdefg2
p'
check test-end 'a\nb\n' 'X\nY\n' 's/a/X/
t
s/./Y/'
check test-loop 'aaaaa\nbaab\n' 'a\nbab\n' ':again
s/aa/a/
t again'
check test-identical 'a\nb\n' 'b\n' -n 's/a/a/
t
p'
check test-sticky 'a\n' 'X\n' -n 's/a/X/;s/z/Z/
t print
d
:print
p'
check test-consumed 'a\n' 'X\n' -n 's/a/X/
t used
:used
t
p'
check test-next 'a\nb\n' 'b\n' -n 's/a/X/;n
t
p'
check test-join 'a\nb\n' 'X\nb\n' -n 's/a/X/;N
t
p'
check quit-group "$lines" 'a\n2\nb\n' '2{ =;q; }
3d'

printf 'posix: %d/%d passed (%s)\n' "$((count - failed))" "$count" "$editor"
[ "$failed" -eq 0 ]
