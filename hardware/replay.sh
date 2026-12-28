#!/bin/sh
set -eu
cd "$(dirname "$0")"
mkdir -p build results
python3 --version
c++ --version | head -1
if command -v verilator-cli >/dev/null; then verilator-cli --version; else verilator --version; fi
python3 check_baseline.py
sh test.sh iq2 gdp sparse
for unit in iq2_dot256 gdp_tile sparse_topk; do
    python3 synth.py "$unit" > "build/$unit.synth.log" 2>&1 || { tail -60 "build/$unit.synth.log"; exit 1; }
    echo "PASS $unit synthesized and Yosys check -assert completed"
done
{
    for unit in iq2_dot256 gdp_tile sparse_topk; do
        echo "$unit"
        grep -E 'Warning:|Found and reported .* problems' "build/$unit.synth.log" | LC_ALL=C sort -u
    done
} > results/warnings.txt
python3 summarize.py
