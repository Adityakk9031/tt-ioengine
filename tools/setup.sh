#!/bin/bash
# setup.sh: prepare the local Tiny Tapeout tools once. Needs git, uv and a running Docker.
set -e
source "$(dirname "$0")/env.sh"
mkdir -p "$TT_WORK" "$PDK_ROOT" && cd "$TT_WORK"
[ -d tt ] || git clone --depth 1 https://github.com/TinyTapeout/tt-support-tools.git tt
[ -d "$GDSVENV" ] || { uv venv -q --python 3.11 --seed "$GDSVENV"; uv pip install -q --python "$GDSVENV/bin/python" -r tt/requirements.txt "librelane==$LIBRELANE"; }
[ -d prevenv ] || { uv venv -q --python 3.11 --seed prevenv; uv pip install -q --python prevenv/bin/python -r tt/precheck/requirements.txt; }
echo "ready: $TT_WORK (the first build also downloads the chip process files, about 1 GB)"
