# Install as bsed.fish in a Fish completions directory.
function __bsed_mode_is
    set -l args (commandline -opc)
    set -l mode posix
    if set -q BSED_MODE
        set mode "$BSED_MODE"
    end
    if set -q args[2]; and string match -q -- '--mode=*' "$args[2]"
        set mode (string replace -- '--mode=' '' "$args[2]")
    end
    contains -- "$mode" $argv
end

complete -c bsed -n 'test (count (commandline -opc)) -eq 1' -f -a '--mode=posix --mode=gnu --mode=bsd' -d 'Select dialect'
complete -c bsed -s n -d 'Suppress automatic printing'
complete -c bsed -s E -d 'Use extended regular expressions'
complete -c bsed -s e -x -d 'Append an expression'
complete -c bsed -s f -r -F -d 'Read commands from a file'
complete -c bsed -l help -d 'Show help for this mode'
complete -c bsed -l version -d 'Show bsed version'
complete -c bsed -l check -d 'Validate without editing'
complete -c bsed -l explain -d 'Print the program without executing it'
complete -c bsed -n '__bsed_mode_is gnu bsd' -s r -d 'Use extended regular expressions'
complete -c bsed -n '__bsed_mode_is gnu bsd' -s u -d 'Minimize buffering'
complete -c bsed -n '__bsed_mode_is bsd' -s i -x -d 'Edit in place; supply a backup suffix'
complete -c bsed -n '__bsed_mode_is bsd' -s a -d 'Open write files lazily'
complete -c bsed -n '__bsed_mode_is bsd' -s l -d 'Minimize buffering'
complete -c bsed -n '__bsed_mode_is gnu' -s i -l in-place -d 'Edit in place; attach optional backup suffix'
complete -c bsed -n '__bsed_mode_is gnu' -s l -l line-length -x -d 'Set l wrap width'
complete -c bsed -n '__bsed_mode_is gnu' -s s -l separate -d 'Treat files separately'
complete -c bsed -n '__bsed_mode_is gnu' -s z -l null-data -l zero-terminated -d 'Use NUL records'
complete -c bsed -n '__bsed_mode_is gnu' -s b -l binary -d 'Use binary I/O'
complete -c bsed -n '__bsed_mode_is gnu' -l file -r -F -d 'Read commands from a file'
complete -c bsed -n '__bsed_mode_is gnu' -l expression -x -d 'Append an expression'
complete -c bsed -n '__bsed_mode_is gnu' -l quiet -l silent -d 'Suppress automatic printing'
complete -c bsed -n '__bsed_mode_is gnu' -l regexp-extended -d 'Use extended regular expressions'
complete -c bsed -n '__bsed_mode_is gnu' -l unbuffered -d 'Minimize buffering'
complete -c bsed -n '__bsed_mode_is gnu' -l follow-symlinks -d 'Resolve symbolic links'
complete -c bsed -n '__bsed_mode_is gnu' -l sandbox -d 'Reject shell and script file commands'
complete -c bsed -n '__bsed_mode_is gnu' -l debug -d 'Run and trace the program'
complete -c bsed -n '__bsed_mode_is gnu' -l posix -d 'Use stricter GNU script syntax'
