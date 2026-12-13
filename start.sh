#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

PY=""
for candidate in python3.12 python3.11 python3 python; do
    if command -v "$candidate" &>/dev/null; then
        if "$candidate" -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" &>/dev/null; then
            PY="$candidate"
            break
        fi
    fi
done

if [ -z "$PY" ]; then
    echo "❌ Error: Python 3.9+ was not found on this system."
    echo "Use the standalone macOS .dmg installer or install Python 3.12 from https://www.python.org/downloads/"
    exit 1
fi

if [ ! -x ".venv/bin/python" ]; then
    echo "📦 Setting up isolated Python environment..."
    "$PY" -m venv .venv
fi

if [ ! -f ".venv/.deps_installed_v2" ]; then
    echo "📦 Installing / verifying dependencies..."
    ./.venv/bin/python -m pip install --quiet --upgrade pip
    ./.venv/bin/python -m pip install --quiet -r requirements.txt
    touch ".venv/.deps_installed_v2"
    echo "✅ Environment ready!"
fi

exec ./.venv/bin/python desktop_app.py "$@"
