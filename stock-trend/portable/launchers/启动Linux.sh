#!/bin/sh
set -eu
cd "$(dirname "$0")"
unset NODE_OPTIONS NODE_PATH
chmod u+x runtime/node
exec ./runtime/node --disable-warning=ExperimentalWarning service/server.cjs "$@"
