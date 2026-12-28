#!/bin/sh
set -eu
cd "$(dirname "$0")"
v=verilator-cli
command -v "$v" >/dev/null || v=verilator
mkdir -p build
"$v" -j 4 --cc --exe --build --top-module nano_soc --Mdir build/system \
    -CFLAGS "-std=c++20 -fPIC -O3 -DNROWS=4 -DBUS" -LDFLAGS "-shared" -o libnano.so \
    rtl/*.sv input/*.sv "$PWD/tests/drive.cc" >build/compile-system.log 2>&1 || { tail -30 build/compile-system.log; exit 1; }
