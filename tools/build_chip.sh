#!/bin/bash
# build_chip.sh <name> [last step]: build the chip layout from a copy of the repo, like GitHub does.
#   build_chip.sh try1                             full build, about 1 hour
#   build_chip.sh try1 OpenROAD.GlobalPlacement    stop early, to compare settings quickly
# Result: $TT_WORK/build_<name>/runs/wokwi
source "$(dirname "$0")/env.sh"
[ -n "$1" ] || { sed -n 2,5p "$0"; exit 1; }
B="$TT_WORK/build_$1"
[ -e "$B" ] && { echo "$B exists already: pick another name or delete it"; exit 1; }
mkdir -p "$B" && rsync -a --exclude 'par/' --exclude 'sim_build/' --exclude '*.fst' "$REPO/" "$B/" && cp -R "$TT_WORK/tt" "$B/tt" || exit 1
source "$TT_WORK/gdsvenv/bin/activate"; export CI=1; cd "$B" || exit 1
python tt/tt_tool.py --create-user-config --pdk $PDK || exit 1
if [ -z "$2" ]; then
  python tt/tt_tool.py --harden --pdk $PDK
else
  mkdir -p runs/wokwi && python -m librelane --pdk-root "$PDK_ROOT" --docker-no-tty --dockerized --pdk $PDK \
    --run-tag wokwi --force-run-dir runs/wokwi --hide-progress-bar --to "$2" src/config_merged.json
fi
code=$?; echo "BUILD EXIT $code"; exit $code
