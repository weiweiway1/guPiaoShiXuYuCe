#!/bin/bash
set -eu
cd "$(dirname "$0")"
unset NODE_OPTIONS NODE_PATH
case "$(uname -m)" in
  arm64) node=runtime/node-mac-arm64 ;;
  x86_64) node=runtime/node-mac-x64 ;;
  *) echo '请直接打开同目录的 HTML 文件'; exit 1 ;;
esac
chmod u+x "$node"
exec "./$node" --disable-warning=ExperimentalWarning service/server.cjs "$@"
