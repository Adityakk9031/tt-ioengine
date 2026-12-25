#!/bin/bash
# precheck.sh <name>: run the official Tiny Tapeout precheck on a finished build (10-30 minutes).
source "$(dirname "$0")/env.sh"
B="$TT_WORK/build_$1"; [ -d "$B/runs/wokwi/final" ] || { echo "no finished build in $B"; exit 1; }
export TMPDIR="$TT_WORK/tmp"; mkdir -p "$TMPDIR" "$TT_WORK/bin"
# The precheck calls klayout and magic. These small wrappers run them from the Docker image.
for t in klayout magic; do
  printf '#!/bin/bash\nexec docker run --rm -i -v "%s:%s" -w "$PWD" -e PDK_ROOT -e PDK -e PDKPATH -e QT_QPA_PLATFORM=offscreen %s %s "$@"\n' \
    "$TT_WORK" "$TT_WORK" "$IMAGE" "$t" > "$TT_WORK/bin/$t"; chmod +x "$TT_WORK/bin/$t"
done
export PDK_ROOT="$(pdk_dir)"; PDK_ROOT="${PDK_ROOT%/}"
( source "$TT_WORK/gdsvenv/bin/activate"; cd "$B" && python tt/tt_tool.py --create-tt-submission --pdk $PDK ) || exit 1
cp "$B/info.yaml" "$B/tt_submission/"
source "$TT_WORK/prevenv/bin/activate"; export PATH="$TT_WORK/bin:$PATH"
cd "$B/tt/precheck" && python precheck.py --gds "$B/tt_submission/$TOP.oas" --tech $PDK
code=$?; cat reports/results.md; echo "PRECHECK EXIT $code"; exit $code
