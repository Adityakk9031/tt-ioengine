#!/usr/bin/env python3
"""timing.py <name>: spare time (ns) of a finished build in all three conditions. Negative = too slow."""
import glob, os, sys

work = os.environ.get("TT_WORK", os.path.expanduser("~/tt-work"))
found = glob.glob(f"{work}/build_{sys.argv[1]}/runs/wokwi/*-openroad-stapostpnr/summary.rpt")
if not found:
    sys.exit("no timing yet: the build has not reached step 57 (openroad-stapostpnr)")
bad = False
for line in open(found[0]):
    c = [x.strip() for x in line.split("│")]
    if len(c) > 13:
        # columns: hold worst / violations = 2 / 5, setup worst / violations = 7 / 10
        hold, setup = float(c[2]), float(c[7])
        bad |= hold < 0 or setup < 0
        print(f"{c[1]:22} hold {hold:7.3f} ({c[5]} bad)   setup {setup:7.3f} ({c[10]} bad)")
print("TIMING FAILS" if bad else "timing OK")
sys.exit(bad)
