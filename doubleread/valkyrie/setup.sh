#!/bin/bash
# Valkyrie install_cmd: Python deps + the Node renderer (same renderer as the sandbox and the review tool).
set -euo pipefail
cd /bundle/doubleread
python3 -m pip install --quiet anthropic numpy pillow "shapely>=2.0"
command -v node >/dev/null || { apt-get update -qq && apt-get install -y -qq nodejs npm; }
npm install --silent --no-audit --no-fund
