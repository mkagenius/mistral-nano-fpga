#!/bin/sh
# Invoke in a fresh copy. Rebuilds logs. Use python3 verify.py for stored data.
set -eu
case ${2:-full} in quick|smoke|full|resume) ;; *) echo 'Use quick, smoke, full or resume'; exit 1;; esac
src=$(cd "${1:?Supply the checked-out baseline directory}" && pwd)
mode=${2:-full}
cd "$(dirname "$0")"
mkdir -p logs build
python3 -c 'import sys; assert sys.byteorder=="little"; sys.exit(0 if __debug__ else "Enable Python assertions")'
python3 prepare.py "$src"
if test "$mode" != resume; then
    echo "Building the 16-bit processor interface"
    sh compile_wide.sh
    python3 link.py wide >logs/wide-test.txt
    cat logs/wide-test.txt
    python3 synth_wide.py >build/wide.log 2>&1
    if test "$mode" = quick; then echo "See logs/wide.json and build/wide.log"; exit 0; fi
    echo "Building three core sizes"
    for i in 4 2 1; do
        sh compile.sh "$i"
        python3 model.py "$i" >"logs/test$i.txt"
        cat "logs/test$i.txt"
        python3 synth.py "$i" >"build/synth$i.log" 2>&1
    done
    echo "Testing the two system variants"
    sh compile_system.sh
    python3 bus.py >logs/bus.txt
    cat logs/bus.txt
    python3 synth_system.py >build/soc.log 2>&1
    sh compile_link.sh
    python3 link.py >logs/link-test.txt
    cat logs/link-test.txt
    python3 synth_link.py >build/link.log 2>&1
    python3 extremes.py >logs/extremes.txt
    cat logs/extremes.txt
    python3 map_notes.py
    python3 layout.py
    if test "$mode" = smoke; then exit 0; fi
fi
python3 storage.py
for k in iq2 iq2h backed system; do python3 -u forward.py "$k"; done
for k in fixed fp32 state activations selection wide compare; do python3 -u precision.py "$k"; done
python3 -u link.py full
python3 -u resident.py
python3 -u link.py wide full
python3 -u resident.py wide
for s in 7 8 9 10 11 collect; do python3 -u seeds.py "$s"; done
python3 gguf_inventory.py --test >logs/gguf-test.txt
cat logs/gguf-test.txt
for driver in cpu rtl compare; do python3 -u sequence.py "$driver"; done
python3 verify.py --refresh
