#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
node node_modules/typescript/bin/tsc --noEmit false --outDir private/test-extensions
node --test tests/memory-guard.test.mjs
