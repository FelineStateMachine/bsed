# Source in Bash 3.2+. No bash-completion library required.
_bsed() {
    local cur=${COMP_WORDS[COMP_CWORD]} mode=${BSED_MODE:-posix}
    local i first=1 word pending='' files='' item
    local flags='-n -E -e -f --help --version --check --explain --'
    local modes='--mode=posix --mode=gnu --mode=bsd'
    COMPREPLY=()
    if (( COMP_CWORD == 1 )); then
        flags="$flags $modes"
    elif [[ ${COMP_WORDS[1]} == --mode && ${COMP_WORDS[2]} == = ]]; then
        # Readline normally splits --mode=gnu into three words.
        if (( COMP_CWORD <= 3 )); then
            [[ $cur == = ]] && cur=''
            for item in posix gnu bsd; do
                if [[ $item == "$cur"* ]]; then COMPREPLY+=("$item"); fi
            done
            return 0
        fi
        mode=${COMP_WORDS[3]}
        first=4
    elif [[ ${COMP_WORDS[1]} == --mode=* ]]; then
        mode=${COMP_WORDS[1]#--mode=}
    fi
    case $mode in
        gnu)
            flags="$flags -r -i -u -s -z -l -b --silent --quiet --regexp-extended"
            flags="$flags --expression --file --separate --in-place --unbuffered --line-length"
            flags="$flags --null-data --zero-terminated --binary --follow-symlinks --sandbox --debug --posix" ;;
        bsd) flags="$flags -r -i -u -a -l" ;;
    esac
    for ((i=first; i<COMP_CWORD; i++)); do
        word=${COMP_WORDS[i]}
        if [[ -n $pending ]]; then pending=''; continue; fi
        case $word in
            --) files=yes; break ;;
            -f|--file) pending='file' ;;
            -e|--expression|--line-length) pending=value ;;
            -i) if [[ $mode == bsd ]]; then pending=value; fi ;;
            -l) if [[ $mode == gnu ]]; then pending=value; fi ;;
            -?*) ;;
            *) if [[ $mode != gnu || ${POSIXLY_CORRECT+x} ]]; then files=yes; break; fi ;;
        esac
    done
    [[ $pending == value ]] && return 0
    if [[ -z $files && -z $pending && $cur == -* ]]; then
        for item in $flags; do
            if [[ $item == "$cur"* ]]; then COMPREPLY+=("$item"); fi
        done
    else
        while IFS= read -r item; do COMPREPLY+=("$item"); done < <(compgen -f -- "$cur")
    fi
    return 0
}
complete -o filenames -F _bsed bsed
