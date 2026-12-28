# Mistral 5 Nano on an FPGA

[**Live simulator**](https://mkagenius.github.io/mistral-nano-fpga/) · [Feasibility report (PDF)](https://mkagenius.github.io/mistral-nano-fpga/nano-fpga-feasibility.pdf) · [Experiment and logs](experiment/) · [Download ZIP](https://mkagenius.github.io/mistral-nano-fpga/nano-fpga-experiment.zip) · [Original simulator demo](https://mkagenius.github.io/mistral-nano-fpga/mistral-5-nano-memory.mp4) · [Research credits](#research-credits)

**Can the original 24 GiB Hummingbird+ memory layout handle Mistral 5 Nano Preview?** Our custom IQ2 mix needs **27.10 GiB** with 4,096 token positions and 2 GiB reserved. We simulated two ways to store it. The first uses the original memory capacities plus a file standing in for the board’s SSD. The second keeps all weights in RAM with the paper’s proposed 40 GiB expansion.

**All 262,144 output scores were bit-identical across those two layouts in one full-size synthetic step.** We wrote an independent matrix engine and ran the rest on a host CPU. The paper demonstrated Qwen. We have yet to run a trained Nano checkpoint or deploy the design on a physical FPGA.

[**Watch the 3D replay**](https://mkagenius.github.io/mistral-nano-fpga/#experiment) · [16.5-second MP4](https://mkagenius.github.io/mistral-nano-fpga/mistral-5-nano-fpga-3d.mp4) · [Five-second cut](https://mkagenius.github.io/mistral-nano-fpga/mistral-5-nano-fpga-3d-5s.mp4) · [Animation code and credits](animation/)

<a href="https://mkagenius.github.io/mistral-nano-fpga/#experiment"><img width="290" src="docs/nano-fpga-3d-poster.jpg" alt="Watch the 3D illustration of the Hummingbird+ board with a 16 GiB memory module, 8 GiB onboard and an SSD."></a>

The animation follows the simulated matrix operations and file reads. We modeled the board from Figure 8 of [Hummingbird+ by Jindong Li and colleagues](https://doi.org/10.1145/3748173.3779189), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The pulses show the order of transfers at an illustrative speed.

## What the SSD changes

| Memory layout | What lives outside RAM | File reads per step | Simulated matrix cycles |
|---|---|---:|---:|
| [8 + 16 GiB](experiment/logs/layout.json) | Input embeddings and four layers’ routed experts | 41 reads, 64,884,736 bytes | 86,779,884 |
| [8 + 32 GiB](experiment/logs/resident.json) | All weights fit in RAM | 0 | 76,495,728 |

The 24 GiB plan reads just the selected experts from those four layers. We also ran [three consecutive steps](experiment/logs/sequence.json) on this layout, carrying the state forward and feeding each chosen token into the next step. All **786,432 scores**, recurrent states and routing choices matched the CPU reference at the same precision. These tests check arithmetic and data movement. They say nothing about answer quality.

The [SystemVerilog engine](experiment/rtl/nano_link.sv) uses 128 multipliers with 16-bit activations. Verilator simulated 989 matrix products per step. A host CPU handled the remaining work, including recurrent state, attention and routing. [Yosys mapped the matrix subsystem](experiment/logs/wide.json) to **141 of the XCZU3EG’s 360 DSP units**. That leaves an open engineering question about the rest of the system, including the DDR controllers, DMA, Arm software, routing and timing. Extra RAM alone cannot run Nano on the authors’ Qwen implementation.

[Try the one-second budget](https://mkagenius.github.io/mistral-nano-fpga/#experiment) · [Check the arithmetic](EVIDENCE.md#two-memory-layouts) · [Compare output hashes](experiment/logs/output-digests.json) · [Rebuild the experiment](experiment/README.md#rebuild)

Check the archived runs with Python 3.10 or later. This checks existing logs without downloading a model.

```sh
python3 experiment/verify.py
```

## Earlier circuit tests

We withdrew the **4.91 tokens/s** estimate for this design. Our original event model allowed 29,112 cycles per recurrent layer for both the state update and convolution. Reusing one 16-column engine takes **98,976 cycles** for the state arithmetic alone, even with no stalls. That is 1,031 cycles × 4 tiles × 24 heads. The 3.40× gap applies to that operation. Dividing the original token rate by it would give a misleading answer.

| Circuit | Verilator test result | DSP48E2 units in separate Yosys runs |
|---|---|---:|
| [IQ2 dot product](hardware/rtl/iq2_dot256.sv) | 4,096 block results matched GGML decoding followed by a double-precision dot product. | 266 |
| [Recurrent state tile](hardware/rtl/gdp_tile.sv) | All 3,145,728 state values and 24,576 readouts matched a fixed-point reference over 16 synthetic steps. | 16 |
| [Top-k selector](hardware/rtl/sparse_topk.sv) | 131,712 indices matched a stable sort of precomputed scores across the attention and expert modes. | 0 |

The separate reports add up to 282 DSP units. These are earlier, independent circuits. The 141-DSP design above uses a different matrix engine and delegates the other two operations to the CPU. The XCZU3EG has 360. The sum excludes other operations, data movement and integration. Only a complete design that passes placement, routing and timing checks can establish physical fit. [Read the circuit assumptions](hardware/README.md) · [Replay transcript](hardware/results/replay.txt) · [Mapping reports and warnings](hardware/results/)

## How this compares with Hummingbird+

[Jindong Li](https://adamgallas.github.io/) and colleagues ran **Qwen3-30B-A3B** on a custom XCZU3EG board. Table 5 of [Hummingbird+](https://doi.org/10.1145/3748173.3779189) reports **18 decoded tokens/s**. [Li’s demonstration](https://www.linkedin.com/posts/jindong-li-a108a0312_fpga-isfpga-isfpga2026-activity-7435609870176923648-XkuM) reports **18.5 tokens/s**. The Nano simulation uses the board’s memory capacities as a starting point. We did not run their board, RTL, firmware or bitstream.

| Scenario | Published evidence | What the simulator does |
|---|---|---|
| 24 GiB | Section 3.1 and Figure 8 show 8 GB onboard DDR4 and a 16 GB DDR4 SO-DIMM. | Models the prototype’s 8 + 16 GiB. At 4,096 positions, IQ2 exceeds RAM capacity even with no reserve. The SSD experiment fetches some weights on demand. |
| 40 GiB | Section 7 describes installing a 32 GB SO-DIMM on the same board. | Models the 8 + 32 GiB expansion. IQ2 fits in RAM. The expansion still needs DDR controller and module validation. |
| 64 GiB | This exceeds the published board range. | Proposes 32 + 32 GiB on a redesigned board. Memory support and layout require engineering validation. |

The presets interpret nominal DRAM sizes in GB as GiB. The paper reports a combined peak of **34 GB/s**, clocks of 266 and 532 MHz and a bare-metal Qwen implementation (§§3.1–3.2, 6.2). Our original baseline assumes 24.528 GB/s on the two smaller boards, a 250 MHz core, 256 MACs and 256 unpacked weights per cycle, 70% bus efficiency and a 2 GiB reserve. Select **Hardware settings → Peak bandwidth → 34 GB/s (paper)** to change the memory rate while keeping the other assumptions fixed. The [worked comparison](EVIDENCE.md#using-the-bandwidth-from-the-paper) also tests a zero reserve.

### What the $50 figure covers

The authors paid their supplier **$45 for the XCZU3EG**. Their 24 GB board totals **$150** in Figure 8. The photograph shows the alternative **XCZU2CG**, listed at $55 for the chip and $160 for the board. Both totals include $53 for memory, $17 for the SSD, $10 for other parts and $25 for PCB fabrication and assembly. The last figure assumes a 100-unit batch. The paper provides no one-off retail quote or price for the 40 GB upgrade.

[![Figure 8. Hummingbird+ board and component prices, including the two supplier prices and the production assumption.](assets/hummingbird-fig8.jpg)](assets/hummingbird-fig8.jpg)

Figure 8, p. 243 of [Hummingbird+](https://doi.org/10.1145/3748173.3779189). © 2026 Jindong Li, Tenglong Li, Guobin Shen, Dongcheng Zhao, Qian Zhang and Yi Zeng, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Complete figure cropped from the page. [Image credits and modifications](assets/README.md).

## Research credits

The original hardware work is **[Hummingbird+: Advancing FPGA-based LLM Deployment from Research Prototype to Edge Product](https://doi.org/10.1145/3748173.3779189)**, by [Jindong Li](https://adamgallas.github.io/), Tenglong Li, Guobin Shen, Dongcheng Zhao, Qian Zhang and Yi Zeng, Institute of Automation, Chinese Academy of Sciences. It appears in the 2026 ACM/SIGDA International Symposium on Field-Programmable Gate Arrays, pp. 235–246. [Conference program](https://wp.isfpga.org/program/) · [Bibliographic record](https://dblp.org/rec/conf/fpga/0001LSZZZ26.html) · [Author’s demonstration](https://www.linkedin.com/posts/jindong-li-a108a0312_fpga-isfpga-isfpga2026-activity-7435609870176923648-XkuM)

[Li’s separate Qwen compiler artifact](https://github.com/adamgallas/fpga2027-ae-dsl/tree/1e10027600108feaf4ddf45991af46e6ac4cdaf8) informed our investigation. The timing engine in this repository was built independently. Credit to [Mistral AI](https://huggingface.co/mistralai/NemoChonk-Nano-95B-A7B-Preview) for the architecture and to the [GGML and llama.cpp contributors](https://github.com/ggml-org/llama.cpp) for the model graph and packed formats. The [third-party notice](vendor/ggml-LICENSE.txt) covers the included lookup tables and scalar decoder routines. The [post by @crazyMLguy](https://x.com/crazyMLguy/status/2137376010249421069) drew our attention to the hardware work.

The simulator shows the authors’ board photographs from [Figure 1, p. 236](assets/hummingbird-fig1.png) and [Figure 8, p. 243](assets/hummingbird-fig8.jpg). Select the main photo to open the complete price table and zoom into its footnotes. The separate [demo thumbnail](assets/hummingbird-demo.jpg) comes from [Li’s video](https://www.linkedin.com/posts/jindong-li-a108a0312_fpga-isfpga-isfpga2026-activity-7435609870176923648-XkuM). The [web fonts](assets/typography.css) include Fraunces, DM Sans and DM Mono subsets with the SIL Open Font License and author notices embedded.

## How to inspect the evidence

- [Verification log](results/validation.txt) and [one-command replay](reproduce.py) for the numerical runs, decoders, event schedule and interface.
- [450 settings in CSV](results/scenarios.csv), [the default 1,103-event trace](results/trace.json) and [IQ2 matrix and routing log](results/iq2.json).
- [Worked arithmetic and limitations](EVIDENCE.md), including why a capacity fit cannot establish token speed on a physical device.

Open [the built page](docs/index.html) locally to experiment without any network calls. The page is generated by [build.py](build.py) from [template.html](template.html), the [image and fonts](assets/) and the same per-layer inventory used by the command-line simulator. Select a row to inspect its memory breakdown. **Show timing model** reveals the original, unverified schedule for sensitivity checks. The page leaves timing values blank in CSV exports unless that option is enabled. The vertical line marks installed RAM and the striped portion of a bar shows the shortfall.

The values beneath the controls update as you change the inputs.

- **Context tokens** adds 10 KiB of attention cache per token across the eight attention layers. At 363 and 1,024 tokens the default IQ2 totals both round to 27.07 GiB, while the cache grows from 3.5 to 10.0 MiB. The memory breakdown includes this cache in **State** alongside 30.2 MiB of fixed recurrent state.
- **Bus efficiency** scales the assumed bandwidth of each channel. On the default 40 GiB board, moving from 35% to 95% changes the effective total from 8.6 to 23.3 GB/s. This changes transfer time and leaves RAM usage unchanged.

The SSD experiment and animation use a fixed 4,096-token run. Their results are independent of these controls.

## Memory required by each mix

The table and main chart keep every weight in RAM. These are custom combinations of formats. A GGUF with a similar name can have a different size. For instance, the [file inventory](experiment/logs/summary.json) lists UD-IQ3_XXS at 41,400,149,536 bytes. Adding a 2 GiB reserve gives 40.56 GiB before state, exceeding the 40 GiB preset.

Try IQ2_XXS with an 8-bit output head on 40 GiB. Compare with the 4-bit output head. The standard IQ2 case reads 454 MB of selected expert matrices but 856 MB in the output projection alone. Moving that projection to 4-bit saves about 403 MB per step. The corresponding input embedding table also shrinks, though only one row is read. Test the effect on answer quality with real weights before committing to this change.

| Mix | Routed matrices | Remaining large projections | Embedding and head | Weights GiB | Total GiB | Smallest preset that fits | Free GiB |
|---|---|---|---|---:|---:|---:|---:|
| iq1 | IQ1_S | Q4_0 | Q8_0 | 19.78 | 21.85 | 24 GiB | 2.15 |
| iq2 | IQ2_XXS | Q4_0 | Q8_0 | 25.03 | 27.10 | 40 GiB | 12.90 |
| iq2h | IQ2_XXS | Q4_0 | Q4_0 | 24.28 | 26.35 | 40 GiB | 13.65 |
| iq3 | IQ3_XXS | Q4_0 | Q8_0 | 35.53 | 37.60 | 40 GiB | 2.40 |
| mx4 | MXFP4 | Q8_0 | Q8_0 | 49.58 | 51.65 | 64 GiB (redesign) | 12.35 |

All rows use 4,096 tokens including the current token and a 2 GiB reserve. The IQ1_S option is particularly speculative. Its codebook costs 1.5625 bits per routed weight on average including scales. Its quality is unknown. Only the IQ2 expert dot product has a circuit in this repository.

The packs above are explicit design proposals. For comparison, the public [Unsloth IQ2_XXS file](https://huggingface.co/unsloth/NemoChonk-Nano-95B-A7B-Preview-GGUF/tree/main) is listed at 26.8 GB. Our IQ2 layout occupies 26.879 GB. Similar total size does not establish that per-tensor formats or read traffic match. The [ggml-org MXFP4 file](https://huggingface.co/ggml-org/NemoChonk-Nano-95B-A7B-Preview-GGUF/tree/main) is listed at 53.4 GB. No released checkpoint was downloaded or executed.

## Reproduce

For the hardware tests, follow the [toolchain setup](hardware/README.md#reproduce) and run `sh hardware/replay.sh` from the repository root in that environment. The [baseline check](hardware/check_baseline.py) can also run on its own with `python3 hardware/check_baseline.py`. It checks the four video cases and the original cycle allowance in every recurrent layer.

### Simulator and CPU checks

Run in the extracted folder. Python 3.10 or newer is recommended. The timing engine and interface builder use only the standard library.

```sh
python3 simulate.py
python3 simulate.py --mix iq1 --board 24
python3 simulate.py --mix iq2h --board 40 --context 4096 --efficiency 70
python3 simulate.py --mix mx4 --board 64 --trace my-trace.json
python3 simulate.py --sweep my-scenarios.csv
python3 build.py
# Generated file is docs/index.html
```

Use `python3 simulate.py --help` for independent bus peaks in decimal GB/s, reserve and lane counts. The supplied 450-row sweep covers five mixes, three boards, five contexts, two placement policies and three bus efficiencies. Infeasible cases have a blank speed. The interactive version adds more context lengths. The included JSON trace in results opens in a Perfetto-compatible trace viewer. It contains synthetic times in microseconds.

The numerical exercise needs NumPy. It can run with no GPU and streams active weight tiles instead of keeping a full model. The default run processes about 5.95 billion matrix elements. CPU time depends on the machine and bears no relation to the FPGA estimate.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python numeric.py --mix iq2 --past 4095 --seed 7 --output my-run.json
.venv/bin/python -m unittest -v
```

To regenerate all five numerical result logs, use the following command from the extracted folder.

```sh
for m in iq1 iq2 iq2h iq3 mx4
do
  .venv/bin/python numeric.py --mix "$m" --seed 7 --past 4095 --output "results/$m.json"
done
```

Run the complete replay with Node 18+ and a C++17 compiler. The quick check uses the recorded per-matrix logs. The full check recomputes the synthetic forward passes.

```sh
.venv/bin/python reproduce.py
.venv/bin/python reproduce.py --full
```

Individual cross-checks use Node 18+ for the interface and a C++17 compiler with `_Float16` on a little-endian machine for the scalar reference.

```sh
node test_interface.cjs
.venv/bin/python verify_decoders.py
```

## Publishing the simulator

Run `python3 build.py` after editing the interface or the event model. Commit both the sources and `docs/index.html`. GitHub Pages serves the `/docs` directory of `main`. The build embeds the [experiment summary](experiment/logs/summary.json) alongside the simulator. It checks the output digests before rendering. Both calculators work offline. Keep the PDF and ZIP beside the HTML for local downloads.

## What the original CPU simulator runs

1. The numerical program creates deterministic, legal packed blocks for every active matrix at its full dimensions. It uses the published 72-sublayer order. All 32 recurrent attention blocks, 8 sparse blocks, 4 dense feed-forward layers and 28 MoE layers execute. There are 40 attention blocks in all.
2. Each MoE evaluates sigmoid routing for 512 candidates, applies a synthetic selection bias, takes ten distinct experts, normalizes the chosen scores and runs the selected 768 → 4,096 → 768 branches. It adds one shared branch through the uncompressed hidden dimension. It uses three residual streams, a 3,072-wide hidden state and the full 262,144-logit output. All 14,336 routed experts must fit even though only 280 are read.
3. This is a structural check. It uses independent random packed tensors, FP32 CPU arithmetic, synthetic prior state and keys, approximate recurrent and indexer math, fixed residual mixing, simplified gains and synthetic scales. It generates valid codes directly without quantizing a trained checkpoint. Different profiles do not share an underlying trained tensor. A regression argmax is only a numerical check. It carries no meaning as an answer. Floating-point order can differ across machines.
4. The timing engine independently enumerates matrices, state reads and writes, and small parameters. Tests match every active numerical matrix shape and byte count to its timing event. A routed expert slot has the same storage cost for every ID. The timing engine can therefore reuse the schedule for different synthetic routes. The default IQ2 run reads 3,213,812,928 matrix bytes plus state and auxiliary transfers, totalling 3,312,744,188 bytes.
5. The CPU checks cover 24,576 blocks across six decoder formats. All 3,538,944 decoded values matched the bundled GGML scalar routines with local scale-conversion shims. The tests also compare the timing code with the five saved numerical ledgers. The JavaScript test uses a DOM substitute to exercise controls and export, and compares capacity, traffic and cycles across all 450 Python scenarios.

## How the timing model works

**The numbers below reproduce the original assumptions.** The [hardware experiment](hardware/) exposed a mismatch in the recurrent schedule. These rates are useful for comparing model inputs only.

Board capacity uses binary GiB. Bus rates use decimal GB/s. The baseline on the smaller boards assumes one 32-bit 2,400 MT/s link plus a 64-bit 1,866 MT/s link. This differs from the published board, which uses four 16-bit DDR4 chips on the processor side and a 64-bit memory channel on the programmable logic side (§6.1). The 64 GiB proposal assumes two 64-bit 1,866 MT/s links. The optional 34 GB/s comparison assumes two equal 17 GB/s peaks. Both channels are derated by the chosen efficiency.

The OS reserve comes out of processor RAM. The default layout stripes frequently read weights and state in proportion to peak bandwidth, constrained by available capacity. It then assigns expert matrices and finally the input embedding table. The comparison policy stripes everything by available capacity. Changing from the latter to the default increases IQ2 from 3.70 to 4.91 modelled tokens/s on the 40 GiB board. Fractional striping assumes a custom data layout. Final physical mapping and alignment will change the result.

A matrix is divided into tiles of up to 32,768 MACs. Each tile makes parallel requests to both buses with 64-byte rounding. One event costs 96 launch cycles plus the sum of first-tile stage costs plus the slowest stage for each remaining tile. The three stages are transfer, unpack and MAC, with ideal overlap within each event and a drain before the next one. The default assumes sustained 256 weights unpacked and 256 MACs per core cycle. These rates are design targets. At 64 weights/cycle, the same IQ2 case drops to 2.63 tokens/s. The 60% to 84% bus range yields 4.22 to 5.88 tokens/s at the default lane rates. Neither sweep is a confidence interval.

The cache model uses FP16 keys, values and index keys, 32-bit unpadded recurrent state plus three prior convolution samples, eight sparse caches and top 2,048 attention reads per layer. The context parameter includes the current position. Index-query work starts above 2,048 positions. This is a hardware proposal that may differ from a software runtime. Small parameters are budgeted as FP32. We omit speculative decoding, vision, host offload, prefill, cache reuse across requests, most vector/nonlinear timing, exact DRAM commands, contention outside the efficiency setting, and board power. The numerical runner caps synthetic history at 32,768 to bound CPU memory. Larger contexts are timing-only.

## Sources and validation boundary

- [Mistral 5 Nano Preview](https://huggingface.co/mistralai/NemoChonk-Nano-95B-A7B-Preview) and [configuration](https://huggingface.co/mistralai/NemoChonk-Nano-95B-A7B-Preview/blob/main/params.json). The local configuration retains text dimensions only.
- [NemoChonk graph in llama.cpp](https://github.com/ggml-org/llama.cpp/blob/master/src/models/nemochonk.cpp), [packing tables](https://github.com/ggml-org/llama.cpp/blob/master/ggml/src/ggml-common.h) and [scalar decoders](https://github.com/ggml-org/llama.cpp/blob/master/ggml/src/ggml-quants.c). The vendor directory contains the applicable MIT notice and blob IDs.
- [Hummingbird+ demonstration](https://www.linkedin.com/posts/jindong-li-a108a0312_fpga-isfpga-isfpga2026-activity-7435609870176923648-XkuM), [processor memory](https://docs.amd.com/r/en-US/ds925-zynq-ultrascale-plus/Processor-System-PS-Performance-Characteristics) and [programmable logic memory](https://docs.amd.com/r/en-US/ds925-zynq-ultrascale-plus/Programmable-Logic-PL-Performance-Characteristics). The demo reports Qwen on a heavily utilized FPGA. Logic and memory fit remain separate questions.

The next test is one complete layer with trained tensors, real memory transfers and output checks against a software reference. A full checkpoint run on the target board would then establish whether the system can generate correct tokens and how fast.
