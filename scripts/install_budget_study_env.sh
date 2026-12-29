#!/usr/bin/env bash
# Install the exact CPU research environment in a fresh virtual environment.
set -euo pipefail

if [[ $# -ne 1 || -z "${1:-}" || -e "${1:-}" || -L "${1:-}" ]]; then
    echo "Usage: $0 NEW_VENV_PATH (must not exist)" >&2
    exit 2
fi
if [[ "$(python -c 'import platform; print(platform.python_version())')" != "3.12.16" ]]; then
    echo "Budget study requires Python 3.12.16" >&2
    exit 2
fi

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
lock="$repo_root/requirements-budget-study.txt"
python -m venv "$1"
venv_python="$1/bin/python"

# Install only the CPU torch wheel from its dedicated index; install the
# remaining exact pins from PyPI. Do not resolve unpinned dependencies.
torch_pin="$(grep '^torch==' "$lock")"
"$venv_python" -m pip install --no-deps --index-url https://download.pytorch.org/whl/cpu "$torch_pin"
"$venv_python" -m pip install --no-deps --index-url https://pypi.org/simple -r "$lock"
"$venv_python" -m pip check
diff -u "$lock" <("$venv_python" -m pip freeze)
