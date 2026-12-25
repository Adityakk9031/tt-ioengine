#!/bin/bash
# gate_tests.sh <name> [test files]: run the chip tests on the real gates of a finished build (about 20 minutes).
#   gate_tests.sh try1 test_recorder test      only some test files
source "$(dirname "$0")/env.sh"
N=$(ls "$TT_WORK/build_$1"/runs/wokwi/final/nl/$TOP.nl.v 2>/dev/null) || { echo "no finished build named $1"; exit 1; }
G="$TT_WORK/gates_$1"; mkdir -p "$G"
rsync -a --exclude 'par/' --exclude 'sim_build/' --exclude '*.fst' "$REPO"/{test,src,asm,programs} "$G/"
cp "$N" "$G/test/gate_level_netlist.v"
source "${VENV:-$HOME/.venvs/tt-ioengine}/bin/activate"
export PDK_ROOT="$(pdk_dir)" GATES=yes; cd "$G/test" && ./run_parallel.sh "${@:2}"
