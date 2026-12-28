# A 3D view of the Nano memory experiment

[Watch the full animation](https://mkagenius.github.io/mistral-nano-fpga/mistral-5-nano-fpga-3d.mp4) · [Five-second cut](https://mkagenius.github.io/mistral-nano-fpga/mistral-5-nano-fpga-3d-5s.mp4) · [Interact with the experiment](https://mkagenius.github.io/mistral-nano-fpga/#experiment)

An independent illustration of one simulated decode step with synthetic weights. This is a 3D rendering. We have no recording of a physical Nano implementation. The camera, activity colours and travel time of the pulses are illustrative.

## What drives the animation

- The [matrix log](../experiment/logs/forward-wide.json) supplies 989 matrix products in order. The counter follows their cumulative simulated cycles. The 16 × 8 grid represents 128 multipliers. Its waves illustrate activity, without claiming a measured per-lane trace or physical FPGA floorplan.
- The [read trace](../experiment/logs/reads-wide.json) supplies one padded embedding row and 40 selected expert pairs. The orange pulses show the ordered file reads. Each counter increment uses the recorded size. The short cut displays the final total while 41 ticks fill.
- The 16 GiB module lifts out and a 32 GiB module takes its place. The 8 GiB onboard stays fixed. Mint pulses illustrate [RAM access](../experiment/logs/forward-resident-wide.json). The 40 GiB case needs zero file reads per step.
- The closing comparison uses the matching [output hashes](../experiment/logs/output-digests.json) for the two 16-bit runs. That checks all 262,144 scores at one synthetic step. It cannot establish language quality, power consumption or hardware speed.

## Render locally

Use the repository checkout so that the renderer can read the experiment logs. Tested with Linux, GCC 14 and OpenMP, Node 24, Python 3 and FFmpeg with libx264. Allow 4 GB of working space for the raw animation frames. Run these commands from the repository root.

```sh
cd animation
npm install --ignore-scripts --no-package-lock
bash build.sh preview
THREADS=4 bash build.sh all
```

The preview writes four stills in `preview/`. The full build writes two silent 1080 × 1350 H.264 videos in `output/`, at 30 frames per second. Use a fresh working folder after changing geometry or textures. The renderer reuses completed raw frames by size.

[model.cpp](model.cpp) builds the circuit board and interchangeable modules. [render.cpp](render.cpp) projects and shades the mesh. [textures.cjs](textures.cjs) generates the board artwork. [motion.cjs](motion.cjs) adds the projected overlays, counters and captions. [encode.sh](encode.sh) produces both cuts.

## Credits

We modeled the component arrangement from Figure 8 of [Hummingbird+](https://doi.org/10.1145/3748173.3779189) by Jindong Li, Tenglong Li, Guobin Shen, Dongcheng Zhao, Qian Zhang and Yi Zeng, © 2026 the authors, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The paper photograph shows the XCZU2CG option. We modeled the XCZU3EG variant with simplified connectors and markings, changed the memory labels and added an illustrative chip view. The team demonstrated Qwen on hardware. This Nano experiment is independent.

DM Sans and DM Mono come with the SIL Open Font License and copyright notices in [fonts.zip](fonts.zip).
