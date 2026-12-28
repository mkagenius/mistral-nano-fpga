# Could Mistral 5 Nano run on the Hummingbird+ board?

For the newer 24 GiB SSD and 40 GiB RAM comparison, see the [processor-assisted experiment](../experiment/) and [feasibility report](../docs/nano-fpga-feasibility.pdf). The 141-DSP matrix engine replaces the earlier dot product and moves recurrence and selection to the CPU.

**Three isolated hardware blocks passed simulation. A complete accelerator is still unproven.** This directory contains SystemVerilog source, C++ tests, Yosys resource reports and a comparison with the [memory simulator](https://mkagenius.github.io/mistral-nano-fpga/). It contains no model weights or FPGA bitstream. The designs are independent of the Hummingbird+ authors.

## What changed after writing the hardware

The RTL tests leave the memory arithmetic unchanged. At 4,096 context positions with 2 GiB reserved, the proposed IQ2 mix uses 27.10 GiB and the IQ3 mix uses 37.60 GiB. The 40 GiB setting represents the same board design with a larger memory module. The published Qwen board has 8 GB onboard and a 16 GB module. Section 7 of [Hummingbird+](https://doi.org/10.1145/3748173.3779189) describes the 8 + 32 GB expansion. The model treats these capacities as binary GiB. The extra memory changes storage capacity without adding arithmetic units.

**We withdrew the 4.91 tokens/s projection for this design.** The baseline trace budgets 29,112 cycles per recurrent layer for the state update and convolution together. One instance of our 16-column engine needs 1,031 cycles per tile × 4 tiles × 24 heads = **98,976 cycles** for the recurrent arithmetic alone, before stalls. It omits convolution. The simulator and this implementation use different precision and parallelism. That 3.40× discrepancy concerns one operation, so applying it to the entire token time would be incorrect.

Using four tiles in parallel would reduce the arithmetic schedule to 24,744 cycles in an idealized arrangement. It would require feeding all four copies in parallel. Scaling the DSP counts alone gives 266 + 4 × 16 = 330 of 360 DSPs. Neither the memory system nor a four-copy design has been tested. No token rate can be inferred from these figures.

## What was tested

| Isolated design | Test | DSP48E2 | LUT1–6 | Flip-flops | Other storage |
|---|---|---:|---:|---:|---|
| [IQ2 block dot product](rtl/iq2_dot256.sv) | 4,096 finite dot products match the reference exactly | 266 | 9,431 | 15,421 | 48 SRL16E |
| [Recurrent state tile](rtl/gdp_tile.sv) | 16 steps × 24 heads, with three sequential updates | 16 | 4,322 | 915 | 256 RAM128X1S + 20 RAM64M8 |
| [Sparse and expert selector](rtl/sparse_topk.sv) | 131,712 selected indices match a stable sort | 0 | 149 | 77 | 2 RAMB36E2 |
| Arithmetic sum of the three reports | One instance of each | **282** | **13,902** | **16,413** | See individual counts |

Each block was synthesized separately with Yosys 0.72 using the Xilinx UltraScale+ family target. The cell counts exclude I/O buffers and clock buffers. The LUT column excludes RAM and shift-register primitives. See the JSON reports for carries, multiplexers and other cells. These counts cannot establish routability, slice packing, power, an operating clock or simultaneous fit. No Vivado implementation, post-route simulation or board experiment was performed. The mapping uses family-level primitives, including generic carry mappings. Inspect the warnings before using it as a design input.

### 1. IQ2_XXS weighted dot product

A 528-bit block and a 3,072-bit internal activation bus enter a 12-stage pipeline. A valid transfer on edge n appears after edge n+11. A 256-entry codebook supplies eight magnitudes per lookup. Seven sign bits plus their parity give eight signs. Each 32-weight group is multiplied by an odd integer from 1 to 31. The shared FP16 scale and factor of 1/8 are applied using an integer significand and exponent. The output is exactly significand × 2^exponent for finite scales and integer activations. NaN/Inf scales raise a flag. There is no downstream backpressure.

The test decodes using the accompanying GGML scalar code and takes an FP64 dot product with the same signed 12-bit inputs. It exercises all 32,768 index/sign pairs, extreme scales, bubbles and a reset. The wide internal operands assume local buffering. A real design still needs a fetcher, activation reuse, inter-block accumulation and the other matrix formats. Only IQ2 has a dot-product circuit here. The IQ1 and IQ3 rows in the video describe storage.

### 2. Recurrent attention

A tile stores 128 rows × 16 columns of one head. Precomputed decay, three normalized keys, values, gains and a normalized query are external inputs. The state is decayed once. Each sequential update computes a residual v − kᵀS, multiplies it by the gain and adds the outer product of k and that correction to S. After the third update the tile emits the new state and the raw qᵀS. The 16-bit signed arithmetic has 12 fractional bits, a 40-bit dot accumulator, saturation, and round-to-nearest with ties toward positive infinity. The software graph uses its own precision and padding.

Send 128 state rows with the matching three key elements and query element, using in_valid and in_ready. Hold the decay, gain and value inputs constant throughout the transaction. Capture each state_valid row and the following out_valid readout. There is no output stall signal. Without input stalls the schedule is 128 loads + 3 × (128 dot + 2 residual/gain + 128 update) + 128 query + 1 done.

The C++ test checks every emitted state and readout against an independent integer recurrence, including feedback between tokens. A second path evaluates the recurrence in double precision on the same synthetic quantized inputs. Its relative L2 discrepancy measures local arithmetic effects only. It cannot predict language quality. Projection layers, convolution, normalization, activation functions, output gating and any final scaling remain outside this block.

### 3. Selection

The selector consumes signed 16-bit scores. One mode returns 2,048 of 4,096 positions. The other returns ten of 512 experts. A binary search of score values uses 16 scans. One more scan counts scores strictly above the threshold, then the last scan emits winning indices in ascending input order. Ties favor lower indices. This is a selected set, with the scores and weighted combination left to other units. The test covers ties, signed extremes, monotone inputs and random scores. Exact agreement here concerns the supplied 16-bit scores. Quantization could change the ranking of actual model scores.

Set expert_i on the first accepted score. Supply all N scores with in_valid and in_ready. Consume each index_valid output until done. Each run takes 19N + 19 clocks including load, scan initialization and the final done cycle, before input stalls. The circuit does not calculate attention logits, softmax or expert routing probabilities.

## Reproduce

Use a Linux x86-64 system with Python 3.12, GNU Make and a C++20 compiler with _Float16. The tested compiler was GCC 14.2. Run these commands from the repository root. The tests use the [shared codebook](../vendor/iq2.hex) and synthetic inputs. The Python packages are needed for the build and synthesis. No FPGA hardware or trained checkpoint is needed.

```sh
cd hardware
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
sh replay.sh
```

[Recorded replay](results/replay.txt) · [IQ2 mapping](results/iq2_dot256.json) · [Recurrent mapping](results/gdp_tile.json) · [Selection mapping](results/sparse_topk.json) · [Synthesis warnings](results/warnings.txt)

The [baseline check](check_baseline.py) verifies the four memory cases and all 32 state update budgets directly against [simulate.py](../simulate.py). The replay refreshes the three mapping reports and the warning list in `results/`. It puts full tool logs in `build/`. To review only the saved results, run `python3 summarize.py`. The summary reads [reference.json](reference.json), which records the inputs and event from [the simulator revision](https://github.com/mkagenius/mistral-nano-fpga/tree/02632ff3c9dc3eec23880f529d1bc9e25d749ce3). To check the original 29,112-cycle budget, look for the first “recurrent state + conv” event in that revision’s results/trace.json. The memory numbers use the simulator’s proposed text-only layouts, distinct from the 16-bit tile precision explored here.

## What would justify a stronger claim?

Implement one complete decode layer with its real weight formats, memory controllers, activation buffers and scheduler. Compare output against the software model with trained tensors, including multi-token feedback. Then place and route the integrated design for the target XCZU3EG and measure simultaneous memory throughput. A claim about running Nano needs a full checkpoint execution on the board with verifiable output. Any speed claim also needs an actual timed run.

## Sources

- Jindong Li, Tenglong Li, Guobin Shen, Dongcheng Zhao, Qian Zhang and Yi Zeng. [Hummingbird+](https://doi.org/10.1145/3748173.3779189), FPGA 2026, §§3.1, 6.2–6.3 and 7. [Li’s Qwen3 demo and XCZU3EG resource figures](https://www.linkedin.com/posts/jindong-li-a108a0312_fpga-isfpga-isfpga2026-activity-7435609870176923648-XkuM). The new blocks replace parts of a hypothetical design. They cannot simply be added to the existing Qwen implementation.
- [Mistral AI model configuration](https://huggingface.co/mistralai/NemoChonk-Nano-95B-A7B-Preview/blob/main/params.json) for head dimensions, update count and selectivity. [llama.cpp NemoChonk graph](https://github.com/ggml-org/llama.cpp/blob/master/src/models/nemochonk.cpp), function build_gdp, blob 9734d2543fe34b19fabf580c2a5d7a8310fc77c1, for operation ordering.
- The scalar reference and IQ2 grid come from the [GGML contributors](https://github.com/ggml-org/llama.cpp). See [their MIT license and original blob identifiers](../vendor/ggml-LICENSE.txt). The IQ1 and IQ3 codebooks in that directory are used only by the CPU simulator.
- [Yosys Xilinx synthesis documentation](https://yosyshq.readthedocs.io/projects/yosys/en/latest/cmd/index_techlibs_xilinx.html).
