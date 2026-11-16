#!/bin/sh
set -eu
cd "$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
# GUI-launched terminals may not inherit Homebrew's executable directories.
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if [ -t 1 ]; then printf '\033[8;50;170t'; fi
if ./agent desk "$@"; then
    exit 0
else
    result=$?
    if [ -t 0 ]; then
        printf '\nWorkspace did not open. The error is shown above. Press Enter to close.\n'
        read -r reply || :
    fi
    exit "$result"
fi
