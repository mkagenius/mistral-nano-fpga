#!/bin/sh
set -eu
cd "$(dirname "$0")"
r="${1:-4}"
case "$r" in 1|2|4) ;; *) exit 1;; esac
v=verilator-cli
command -v "$v" >/dev/null || v=verilator
mkdir -p build
"$v" -j 4 --cc --exe --build --top-module nano_core -GR="$r" --Mdir "build/model$r" \
    -CFLAGS "-std=c++20 -fPIC -O3 -DNROWS=$r" -LDFLAGS "-shared" -o libnano.so \
    rtl/*.sv input/*.sv "$PWD/tests/drive.cc" >"build/compile$r.log" 2>&1 || { tail -45 "build/compile$r.log"; exit 1; }
