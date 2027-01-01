#!/bin/bash
# Double-click on a Mac, or run ./start.command on Linux.
cd "$(dirname "$0")" || exit 1
for python in python3.14 python3.13 python3.12 python3; do
  if command -v "$python" >/dev/null && "$python" -c 'import sys; sys.exit(sys.version_info < (3, 12))'; then
    exec "$python" scripts/start.py
  fi
done
echo "Fantasy Board needs Python 3.12 or newer: https://www.python.org/downloads/"
read -r -p "Press Enter to close."
