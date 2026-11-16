# Source this file in zsh on the Docker host. No persistent dotfile edits are made.
typeset -g _INTERROGATION_ENTRY="${${(%):-%x}:A:h:h}/scripts/interrogation.py"

interrogation() {
  python3 "$_INTERROGATION_ENTRY" "$@"
}

_interrogation_complete() {
  local context state state_descr line
  typeset -A opt_args
  _arguments -s \
    '--list[List running agent stacks]' \
    '--prepare[Attach the sidecar without opening Zellij]' \
    '--session[Select an agent conversation]:session:' \
    '1:running agent stack:->stacks'
  if [[ $state == stacks ]]; then
    local -a stacks
    stacks=("${(@f)$(interrogation --names 2>/dev/null)}")
    compadd -- "${stacks[@]}"
  fi
}

if (( ! $+functions[compdef] )); then
  autoload -Uz compinit
  compinit -i
fi
compdef _interrogation_complete interrogation
