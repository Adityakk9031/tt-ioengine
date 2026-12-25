#!/bin/bash
# build_voice_chip.sh <name> [density]: trial layout of the DEMO chip with the voice block inside.
# The repo is not changed: a copy is made in $TT_WORK/build_<name>, and only there the voice files are
# put into src/ and the top module gets the voice block (as voice/rtl/voice_chip.v, under the chip's name).
#   build_voice_chip.sh voice1 60       placement density 60% (the voice chip has 1.6 times the logic)
source "$(dirname "$0")/env.sh"
[ -n "$1" ] || { sed -n 2,5p "$0"; exit 1; }
B="$TT_WORK/build_$1"; D="${2:-60}"
[ -e "$B" ] && { echo "$B exists already: pick another name or delete it"; exit 1; }
mkdir -p "$B" && rsync -a --exclude 'par/' --exclude 'sim_build/' --exclude '*.fst' "$REPO/" "$B/" && cp -R "$TT_WORK/tt" "$B/tt" || exit 1
cd "$B" || exit 1
cp voice/rtl/voice_block.v voice/rtl/voice_features.v voice/rtl/voice_net.v voice/rtl/voice_rom.v src/
# The top module: voice_chip.v with the chip's name.
sed "s/^module voice_chip/module $TOP/" voice/rtl/voice_chip.v > src/project.v
sed -i.bak 's/    - "sram_bb.v"/    - "sram_bb.v"\n    - "voice_block.v"\n    - "voice_features.v"\n    - "voice_net.v"\n    - "voice_rom.v"/' info.yaml
sed -i.bak "s/\"PL_TARGET_DENSITY_PCT\": [0-9]*/\"PL_TARGET_DENSITY_PCT\": $D/" src/config.json
grep -q voice_rom.v info.yaml && grep -q "\"PL_TARGET_DENSITY_PCT\": $D" src/config.json || { echo "could not prepare the copy"; exit 1; }
source "$GDSVENV/bin/activate"; export CI=1
python tt/tt_tool.py --create-user-config --pdk $PDK || exit 1
python tt/tt_tool.py --harden --pdk $PDK
code=$?; echo "BUILD EXIT $code"; exit $code
