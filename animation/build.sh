#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p frames output preview
python3 -m zipfile -e fonts.zip fonts
node textures.cjs
g++ -ffast-math -fopenmp -std=c++17 -march=native -O3 -o render render.cpp
./render > camera.txt
case "${1:-all}" in
  preview)
    for f in 56 115 285 445; do ./render "$f" "$f"; done
    node motion.cjs main 56 115 205 375
    ;;
  all)
    ./render 0 494 "${THREADS:-4}"
    bash encode.sh main
    bash encode.sh short
    ;;
  *) echo "Use bash build.sh preview or bash build.sh all" >&2; exit 1 ;;
esac
