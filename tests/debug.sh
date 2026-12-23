#!/bin/sh
# GNU --debug program dump and cycle tracing. No external sed is used.
set -eu
export LC_ALL=C
editor=${1:?usage: debug.sh /path/to/sed}
case "$editor" in /*) ;; *) editor=$PWD/$editor ;; esac
tmp=$(mktemp -d)
cd "$tmp"
trap 'rm -rf "$tmp"' EXIT
count=0
failed=0

check() {
    name=$1
    input=$2
    expected=$3
    shift 3
    printf '%b' "$input" > "$tmp/in"
    printf '%s' "$expected" > "$tmp/expected"
    count=$((count + 1))
    if LC_ALL=C BSED_MODE=gnu "$editor" "$@" < "$tmp/in" > "$tmp/actual" 2> "$tmp/err"; then :; else
        echo "FAIL debug/$name (exit)" >&2
        cat "$tmp/err" >&2
        failed=$((failed + 1))
        return
    fi
    if ! cmp -s "$tmp/expected" "$tmp/actual"; then
        echo "FAIL debug/$name" >&2
        diff -u "$tmp/expected" "$tmp/actual" >&2 || true
        failed=$((failed + 1))
    fi
}

check dump-empty '' 'SED PROGRAM:
  =
' --debug '='

check dump-complex '' 'SED PROGRAM:
  0,/a\/b/I! {
    h
    s/a/b/igp3wout
    y/ab/cd/
    a\X

  }
  :done
  b done
  T
  q 5
  l 3
  Wout
' --debug '0,/a\/b/I!{h;s/a/b/igp3wout
;y/ab/cd/;a\
X
};:done
b done;T;q5;l3;W out'

check parse-only-empty '' 'SED PROGRAM:
  s/a/b/imgp5
  :x
' --debug 's/a/b/iMg5p;:x'

check cycle-cycle 'a\nb\n' "SED PROGRAM:
  1 {
    h
    d
  }
  /b/ {
    x
    p
  }
INPUT:   'STDIN' line 1
PATTERN: a
COMMAND: 1 {
COMMAND:   h
HOLD:    a
COMMAND:   d
END-OF-CYCLE:
INPUT:   'STDIN' line 2
PATTERN: b
COMMAND: 1 {
COMMAND: }
COMMAND: /b/ {
COMMAND:   x
PATTERN: a
HOLD:    b
COMMAND:   p
a
COMMAND: }
END-OF-CYCLE:
" --debug -n '1{h;d};/b/{x;p}'

check cycle-N-D 'a\nb\n' 'SED PROGRAM:
  N
  P
  D
INPUT:   '"'"'STDIN'"'"' line 1
PATTERN: a
COMMAND: N
PATTERN: a\nb
COMMAND: P
a
COMMAND: D
PATTERN: b
COMMAND: N
END-OF-CYCLE:
' --debug -n 'N;P;D'

check cycle-hold 'a\n' 'SED PROGRAM:
  h
  g
  G
  x
INPUT:   '"'"'STDIN'"'"' line 1
PATTERN: a
COMMAND: h
HOLD:    a
COMMAND: g
PATTERN: a
COMMAND: G
PATTERN: a\na
COMMAND: x
PATTERN: a
HOLD:    a\na
END-OF-CYCLE:
' --debug -n 'h;g;G;x'

check cycle-subst 'a\n' 'SED PROGRAM:
  s/[a-z]/&/igp
INPUT:   '"'"'STDIN'"'"' line 1
PATTERN: a
COMMAND: s/[a-z]/&/igp
a
PATTERN: a
END-OF-CYCLE:
' --debug -n 's/[a-z]/&/igp'

check cycle-escape 'a\tb\n' 'SED PROGRAM:
  s/\t/X/
INPUT:   '"'"'STDIN'"'"' line 1
PATTERN: a\tb
COMMAND: s/\t/X/
PATTERN: aXb
END-OF-CYCLE:
' --debug -n 's/\t/X/'

check cycle-y-z 'a\n' 'SED PROGRAM:
  y/a/b/
  z
INPUT:   '"'"'STDIN'"'"' line 1
PATTERN: a
COMMAND: y/a/b/
PATTERN: b
COMMAND: z
PATTERN:'" "'
END-OF-CYCLE:
' --debug -n 'y/a/b/;z'

check cycle-quit 'a\nb\n' 'SED PROGRAM:
  q
INPUT:   '"'"'STDIN'"'"' line 1
PATTERN: a
COMMAND: q
a
' --debug 'q'

check cycle-delete 'a\n' 'SED PROGRAM:
  d
INPUT:   '"'"'STDIN'"'"' line 1
PATTERN: a
COMMAND: d
END-OF-CYCLE:
' --debug 'd'

check cycle-next-eof 'a\n' 'SED PROGRAM:
  n
INPUT:   '"'"'STDIN'"'"' line 1
PATTERN: a
COMMAND: n
END-OF-CYCLE:
' --debug -n 'n'

# GNU debug-label.sh: label names survive a script file regardless of option order.
printf ':label\n' > "$tmp/prog"
count=$((count + 1))
if ! BSED_MODE=gnu "$editor" -f "$tmp/prog" --debug < /dev/null > "$tmp/out" ||
   ! grep '^SED PROGRAM:' "$tmp/out" > /dev/null; then
    echo 'FAIL debug/label-after-f' >&2
    failed=$((failed + 1))
fi
count=$((count + 1))
if ! BSED_MODE=gnu "$editor" --debug -f "$tmp/prog" < /dev/null > "$tmp/out2" ||
   ! grep ':label' "$tmp/out2" > /dev/null; then
    echo 'FAIL debug/label-before-f' >&2
    failed=$((failed + 1))
fi

# Other dialects must reject the GNU-only long option.
for mode in posix bsd; do
    count=$((count + 1))
    if BSED_MODE=$mode "$editor" --debug p < /dev/null > "$tmp/out" 2> "$tmp/err"; then
        echo "FAIL debug/$mode-accepts" >&2
        failed=$((failed + 1))
    fi
done

# In-place edits keep trace on stdout and only edited data in the file.
printf 'a\n' > "$tmp/file"
count=$((count + 1))
if ! BSED_MODE=gnu "$editor" --debug -i 's/a/b/' "$tmp/file" > "$tmp/out" ||
   [ "$(cat "$tmp/file")" != b ] || ! grep -q "PATTERN: b" "$tmp/out"; then
    echo 'FAIL debug/inplace' >&2
    failed=$((failed + 1))
fi

# Broad debug.pl-style script corpus: every script must dump and exit cleanly.
count=$((count + 1))
for script in '=' ':FOO' '{=}' 'aFOO' 'b' 'bx;:x' 'cFOO' 'D' 'd' 'F' 'G' 'g' 'H' 'h' 'iFOO' 'l' 'l3' 'N' 'n' 'P' 'p' 'Q' 'q' 'Rx' 'rx' 's/x//' 'T' 'Tx;:x' 't' 'tx;:x' 'Wx' 'wx' 'x' 'y/x/y/' 'z' '1,2!=' '1~3=' '/foo/= ' '\@foo@=' '1,+10=' '/foo/,~10=' 's/a/b/iMg5p' 's/\(a\)/\1/' 's/a/\Ua/' 's/a/&/' 'n;N;D'; do
    printf '' | BSED_MODE=gnu "$editor" --debug "$script" > /dev/null || {
        echo "FAIL debug/corpus $script" >&2
        failed=$((failed + 1))
    }
done
for script in '=' 'p' 's/a/b/' 'h;g;x' 'N;P;D' 's/a/b/;t x;s/.*/NO/;:x;T y;p;:y' 'n;n' '1,2p'; do
    printf '1\n2\n3\n4\n' | BSED_MODE=gnu "$editor" --debug "$script" > /dev/null || {
        echo "FAIL debug/trace-corpus $script" >&2
        failed=$((failed + 1))
    }
done

printf '%s: %d/%d passed\n' "$editor" "$((count - failed))" "$count"
[ "$failed" -eq 0 ]
