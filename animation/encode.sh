#!/bin/bash
set -euo pipefail
kind="${1:-main}"
dst="output/mistral-5-nano-fpga-3d.mp4"
if [ "$kind" = short ]; then dst="output/mistral-5-nano-fpga-3d-5s.mp4"; fi
node motion.cjs "$kind" | ffmpeg -v error -stats -f rawvideo -pix_fmt rgba -s:v 1080x1350 -framerate 30 -i pipe:0 -an -vf 'scale=1080:1350:flags=lanczos+accurate_rnd:out_color_matrix=bt709:out_range=tv,setsar=1,format=yuv420p' -colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv -c:v libx264 -crf 15 -preset fast -profile:v high -level:v 4.1 -maxrate 12M -bufsize 17M -threads 5 -g 60 -movflags +faststart -metadata title='Mistral 5 Nano • Simulating a 24 GiB FPGA board with SSD and a 40 GiB expansion' -metadata comment='Original 3D illustration based on Hummingbird+ by Jindong Li et al., Figure 8 (CC BY 4.0), https://doi.org/10.1145/3748173.3779189. The XCZU3EG variant is shown. Independent simulations use synthetic data. Illustrative playback speed. https://mkagenius.github.io/mistral-nano-fpga/#experiment' -y "$dst"
