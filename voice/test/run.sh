#!/bin/bash
# Runs all voice tests, several simulations at the same time. Logs: voice/test/par/<name>/log.txt
cd "$(dirname "$0")" || exit 1
rm -rf par && mkdir par
export HERE="$PWD/" PYTHONPATH="$PWD/../model"
run() {  # name bench test-name-filter
  mkdir -p "par/$1"
  ( cd "par/$1" && make -f ../../Makefile BENCH="$2" COCOTB_TEST_FILTER="$3" > log.txt 2>&1 ) &
}
run block_exact  block exact
run block_words  block words
run block_clear  block clear
run block_loud   block loudest
run chip_stream  chip  stream
run chip_yes     chip  hear_yes
run chip_no      chip  hear_no
run chip_quiet   chip  hear_quiet
python -m pytest -q test_model.py -p no:cacheprovider > par/model.txt 2>&1; echo "model: $(tail -1 par/model.txt)"
grep -q failed par/model.txt; fail=$((1 - $?))
wait
for d in par/*/; do
  line=$(grep -o 'TESTS=[0-9]* PASS=[0-9]* FAIL=[0-9]* SKIP=[0-9]*' "$d/log.txt")
  echo "$(basename "$d"): ${line:-DID NOT RUN}"
  [[ "$line" == *"FAIL=0"* && "$line" != *"PASS=0"* ]] || { fail=1; grep -E "Error|FAIL " "$d/log.txt" | head -5; }
done
exit $fail
