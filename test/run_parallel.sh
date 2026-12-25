#!/bin/bash
# Runs every cocotb test file as its own simulation, at the same time.
# Same tests as plain `make`, but much faster. Logs and waveforms: test/par/<file>/
# Usage: ./run_parallel.sh            (all test files)
#        ./run_parallel.sh test_i2c   (only some)
cd "$(dirname "$0")" || exit 1
mods=("$@")
[ ${#mods[@]} -eq 0 ] && mods=($(sed -n 's/^COCOTB_TEST_MODULES = //p' Makefile | tr ',' ' '))
rm -rf par && mkdir par
for m in "${mods[@]}"; do
  mkdir -p "par/$m"
  # Each run sees the real tests, sources and reference files through links.
  for f in *.py *.v ref sram_model Makefile; do ln -s "../../$f" "par/$m/$f"; done
  ( cd "par/$m" && make SRC_DIR="$PWD/../../../src" COCOTB_TEST_MODULES="$m" "GATES=$GATES" > log.txt 2>&1 ) &
done
wait
fail=0
for m in "${mods[@]}"; do
  line=$(grep -o 'TESTS=[0-9]* PASS=[0-9]* FAIL=[0-9]* SKIP=[0-9]*' "par/$m/log.txt")
  echo "$m: ${line:-DID NOT RUN (see test/par/$m/log.txt)}"
  [[ "$line" == *"FAIL=0"* ]] || { fail=1; grep -E "FAIL |Error" "par/$m/log.txt" | head -8; }
done
exit $fail
