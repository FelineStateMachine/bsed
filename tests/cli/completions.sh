#!/bin/sh
# Check completion helpers offline. No shell configuration is read or installed.
set -eu
unset BSED_MODE POSIXLY_CORRECT
if command -v bash >/dev/null; then
    bash -n completions/bsed.bash
    bash --noprofile --norc <<'BASH'
set -e
source completions/bsed.bash
check() {
    local want=$1
    shift
    COMP_WORDS=(bsed "$@")
    COMP_CWORD=$(($#))
    _bsed
    if [[ ${COMPREPLY[*]} != "$want" ]]; then
        printf 'bash bsed %s: got <%s>, expected <%s>\n' "$*" "${COMPREPLY[*]}" "$want" >&2
        exit 1
    fi
}
check --mode=gnu --mode=g
check gnu --mode = g
check --sandbox --mode = gnu --sand
POSIXLY_CORRECT=1 check --sandbox --mode = gnu --sand
check --check --ch
check '' --sand
check '' --mode=bsd --sand
check --explain --mode=bsd -i .bak --ex
check '' --mode=bsd -i --ex
check '' --mode=gnu -e --ex
check --debug --mode=gnu -e -- --deb
check --sandbox --mode=gnu -i --sand
check '' -n --mode
check '' -- --chec
check '' p --chec
(
    dir=$(mktemp -d)
    dir=$(cd "$dir" && pwd)
    trap 'rm -f "$dir/options.sed"; rmdir "$dir"' EXIT
    : > "$dir/options.sed"
    cd "$dir"
    check options.sed -f opt
    check options.sed --mode=gnu --file opt
    check options.sed --mode=bsd -e p opt
)
BSED_MODE=gnu check --sandbox --sand
BSED_MODE=gnu check '' --mode=posix --sand
BSED_MODE=bsd check -a -a
BASH
    echo 'bash: completion checks passed'
else echo 'bash: skipped (not installed)'; fi
if command -v zsh >/dev/null; then
    zsh -fn completions/_bsed
    zsh -f <<'ZSH'
set -e
# Capture _arguments specifications without starting an interactive line editor.
fpath=($PWD/completions $fpath)
autoload -Uz _bsed
_arguments() { specs="$*"; }
check() {
    local -a words=(bsed "$@" -)
    local -i CURRENT=$#words
    _bsed
    [[ $specs == *--explain* && $specs == *--check* ]]
}
check
[[ $specs == *--mode=* && $specs != *--sandbox* ]]
check --mode=gnu
[[ $specs == *--sandbox* && $specs != *--mode=* ]]
check --mode=bsd
[[ $specs == *'-a['* && $specs != *--sandbox* ]]
BSED_MODE=gnu check --mode=posix
[[ $specs != *--sandbox* ]]
ZSH
    echo 'zsh: completion checks passed'
else echo 'zsh: skipped (not installed)'; fi
if command -v fish >/dev/null; then
    fish -n completions/bsed.fish
    fish --no-config -c '
        source completions/bsed.fish
        complete -C "bsed --ch" | string match -q -- "--check*"; or exit 1
        complete -C "bsed --mode=gnu --sand" | string match -q -- "--sandbox*"; or exit 1
        complete -C "bsed --mode=bsd --sand" | string match -q -- "--sandbox*"; and exit 1
        exit 0'
    echo 'fish: completion checks passed'
else echo 'fish: skipped (not installed)'; fi
