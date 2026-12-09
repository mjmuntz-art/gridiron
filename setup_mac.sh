#!/bin/bash
# Gridiron setup for macOS. Run once from inside the unzipped gridiron folder:
#     bash setup_mac.sh
# Creates its own Python environment in .venv (your old ~/NFL-Forecasting is not touched),
# installs the four packages, downloads ~300 MB of public nflverse data, and runs a self-check.
set -e
cd "$(dirname "$0")"
PY=$(command -v python3.13 || command -v python3.12 || command -v python3.11 || command -v python3 || true)
if [ -z "$PY" ]; then echo "Python not found. Install Python 3.13 from python.org first."; exit 1; fi
if ! $PY -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'; then
  echo "Found $($PY --version), but Gridiron needs Python 3.10 or newer. Install 3.13 from python.org and rerun."; exit 1
fi
echo "Using $($PY --version) at $PY"
if [ ! -d .venv ]; then $PY -m venv .venv; fi
source .venv/bin/activate
python -m pip install --quiet --upgrade pip
python -m pip install --quiet -r requirements.txt
echo "Downloading data (a few minutes)..."
python scripts/fetch_data.py
echo "Building tables..."
python -m gridiron.prep > /dev/null
python -m gridiron.sim_data 2025 > /dev/null
python -m gridiron.sim_data 2026 > /dev/null
python scripts/check_setup.py
