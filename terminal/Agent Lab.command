#!/bin/sh
set -eu
# Compatibility for existing terminal profiles.
exec /bin/sh "$(dirname -- "$0")/Agent Workspace.command" "$@"
