#!/bin/sh
set -eu
cd "$(dirname "$0")"
mkdir -p build results
python3 make_rom.py
sim=verilator-cli
command -v "$sim" >/dev/null || sim=verilator
export CXXFLAGS="-std=c++20"
for type in "$@"; do
  case "$type" in
    iq2) unit=iq2_dot256;;
    gdp) unit=gdp_tile;;
    sparse) unit=sparse_topk;;
    *) exit 1;;
  esac
  "$sim" -j 3 --cc --exe --build --top-module "$unit" --Mdir "build/$unit" "rtl/$unit.sv" "$PWD/tests/$type.cc" > "build/$unit.compile.log" 2>&1 || { tail -40 "build/$unit.compile.log"; exit 1; }
  "build/$unit/V$unit"
done
