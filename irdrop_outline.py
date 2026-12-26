# SPDX-License-Identifier: Apache-2.0
"""Step 1 of our IR drop report: write a corrected copy of a macro's outline file (LEF).

    python3 irdrop_outline.py <macro.lef> <macro.gds> <copy.lef>

The outline marks some Metal4 areas as "blocked". This script looks into the macro's real layout (GDS)
and leaves out only the blocked areas that hold no metal at all. An area with even a tiny piece of metal
stays blocked. Pins are never changed. The macro in the copy is called <name>_CHECK, so nobody can
mix it up with the real one. Used by librelane_plugin_irdrop.py.
"""
import re
import sys

import klayout.db as db

lef_file, gds_file, out_file = sys.argv[1:4]
METAL4 = 50  # GDS layer number of Metal4 (the layer of our power stripes); all datatypes are checked

lef = open(lef_file).read()
name = re.search(r"^MACRO (\S+)", lef, re.M).group(1)

layout = db.Layout()
layout.read(gds_file)
metal = db.Region()
for index in layout.layer_indexes():
    if layout.get_info(index).layer == METAL4:
        metal += db.Region(layout.cell(name).begin_shapes_rec(index))
metal.merge()

layer, in_obs, out = None, False, []
n_pins = n_bad_pins = n_blocked = n_empty = 0
for line in lef.splitlines():
    w = line.split()
    if w[:1] == ["OBS"]:
        in_obs, layer = True, None
    elif w[:1] == ["LAYER"]:
        layer = w[1]
    elif w[:1] == ["RECT"] and layer == "Metal4":
        area = db.Region(db.DBox(*[float(v) for v in w[1:5]]).to_itype(layout.dbu))
        if in_obs:
            n_blocked += 1
            if (area & metal).is_empty():
                n_empty += 1
                continue  # no metal here: leave this blocked area out of the copy
        else:
            n_pins += 1
            n_bad_pins += not (area - metal).is_empty()
    out.append(line)

# Check the checker: every Metal4 pin must be full of metal in the layout. With the wrong layer
# number, or files that are shifted against each other, "no metal here" would mean nothing.
if n_pins == 0 or n_bad_pins:
    sys.exit(f"{name}: {n_bad_pins} of {n_pins} Metal4 pins have no metal in the layout: wrong files or layer")

copy = "\n".join(out) + "\n"
copy = re.sub(rf"^(MACRO|END) {re.escape(name)}\s*$", rf"\1 {name}_CHECK", copy, flags=re.M)
open(out_file, "w").write(copy)
print(f"{name}: all {n_pins} Metal4 pins are metal in the layout; "
      f"{n_empty} of {n_blocked} blocked Metal4 areas are empty and left out of the check")
