# Shared settings for the local chip-build scripts. Loaded by the others, not run by itself.
# TT_WORK = working folder outside the repo (about 2 GB + 0.5 GB per build). No spaces in the path.
TT_WORK="${TT_WORK:-$HOME/tt-work}"
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
export PDK=ihp-sg13cmos5l PDK_ROOT="$TT_WORK/pdk"
LIBRELANE=3.1.0                                      # same version as the ttihp27a GitHub action (since Dec 23, 2026)
GDSVENV="$TT_WORK/gdsvenv-$LIBRELANE"                # one Python environment per tool version
IMAGE="ghcr.io/librelane/librelane:$LIBRELANE"
TOP=tt_um_adityakk9031_ioengine
export DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib  # macOS: lets Python find cairo
pdk_dir() { ls -d "$PDK_ROOT"/ciel/ihp-sg13/versions/*/ | head -1; }
