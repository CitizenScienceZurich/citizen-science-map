#!/bin/bash
# Installs or updates an instance of the map, with questions in plain words (README § 0).
#   ./deploy.sh                    choose the institution
#   ./deploy.sh <id>               install it (new server) or update it
#   ./deploy.sh <id> server        prepare the server again with the saved settings
#   ./deploy.sh <id> admin add|remove|list [name]
# Needs Python 3.11 or later on this computer: the first one found below (or PYTHON=/path/to/python3).
cd "$(dirname "${BASH_SOURCE[0]}")" || exit 1
for p in "${PYTHON:-}" python3.14 python3.13 python3.12 python3.11 python3; do
  [ -n "$p" ] && command -v "$p" >/dev/null 2>&1 || continue
  if "$p" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
    PYTHON="$(command -v "$p")" exec "$p" deploiement/assistant.py "$@"
  fi
done
echo "Python 3.11 or later is needed on this computer (python3 --version shows yours)."
echo "macOS: install it from https://www.python.org/downloads/ (or: brew install python), then run ./deploy.sh again."
echo "Linux: sudo apt install python3 (Ubuntu 24.04 has 3.12)."
exit 1
