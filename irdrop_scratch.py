# SPDX-License-Identifier: Apache-2.0
"""Step 2 of our IR drop report: a scratch copy of the design that uses the corrected outlines.

    openroad -exit -python irdrop_scratch.py <in.odb> <out.odb> <copy.lef> [more copies]

Only the IR drop report reads the scratch copy. The real design is not touched.
"""
import sys

import odb

in_odb, out_odb, *lefs = sys.argv[1:]
data = odb.dbDatabase.create()
odb.read_db(data, in_odb)
for lef in lefs:
    odb.read_lef(data, lef)

swapped = 0
for inst in data.getChip().getBlock().getInsts():
    check = data.findMaster(inst.getMaster().getName() + "_CHECK")
    if check:
        if not inst.swapMaster(check):
            sys.exit(f"could not swap the outline of {inst.getName()}")
        swapped += 1
        print(f"{inst.getName()}: uses {check.getName()} in the scratch copy")
if swapped == 0:
    sys.exit("no macro found: the scratch copy would be the same as the design")
odb.write_db(data, out_odb)
