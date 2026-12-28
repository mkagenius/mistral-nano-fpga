#!/bin/sh
set -eu
cd "$(dirname "$0")"
v=verilator-cli
command -v "$v" >/dev/null || v=verilator
mkdir -p build
"$v" -j 4 --cc --exe --build --top-module nano_link --Mdir build/link \
    -CFLAGS "-std=c++20 -fPIC -O3 -DNROWS=4" -LDFLAGS "-shared" -o libnano.so \
    rtl/*.sv input/*.sv "$PWD/tests/link.cc" >build/compile-link.log 2>&1 || { tail -30 build/compile-link.log; exit 1; }
