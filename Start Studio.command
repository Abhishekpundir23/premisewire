#!/bin/zsh
set -eu
cd -- "${0:A:h}"
if ! python3 -c 'import sys; sys.exit(sys.version_info < (3,11))'; then
  echo 'PremiseWire Studio needs Python 3.11 or newer.'
  exit 1
fi
export PYTHONPATH="$PWD/src"
exec python3 -m premisewire studio --port 0 --open
