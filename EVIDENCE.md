# Evidence for the Nano simulation

[Simulator](https://mkagenius.github.io/mistral-nano-fpga/) · [Source and credits](README.md) · [CPU replay](results/validation.txt) · [RTL replay](hardware/results/replay.txt)

## What the tests establish

| Claim | How to check it | Boundary |
|---|---|---|
| The model dimensions and operator order are represented. | Compare [text parameters](nano-config.json) with [Mistral’s configuration](https://huggingface.co/mistralai/NemoChonk-Nano-95B-A7B-Preview/blob/main/params.json). Read [design.py](design.py) and [numeric.py](numeric.py). | The CPU step uses synthetic weights and history. Several vector and recurrent operations are approximations. |
| Packed values decode as expected. | [verify_decoders.py](verify_decoders.py) compares the NumPy decoders with six [GGML reference functions](vendor/decoder_reference.cc) on 4,096 generated blocks per format. | Exact agreement concerns 3,538,944 tested scalar values. It says nothing about the accuracy of a trained, quantized model. |
| The timing model counts the same active matrices as the numerical exercise. | [test_lab.py](test_lab.py) checks each active matrix by layer, role, element count and packed size. See the [IQ1](results/iq1.json), [IQ2](results/iq2.json), [IQ2 with smaller head](results/iq2h.json), [IQ3](results/iq3.json) and [MXFP4](results/mx4.json) logs. | Synthetic expert IDs select equal-sized matrices. Rearranging memory or adding a cache could change physical traffic. |
| The estimates are reproducible. | [reproduce.py](reproduce.py) rebuilds [450 scenarios](results/scenarios.csv) and a [timing trace](results/trace.json). [The Node test](test_interface.cjs) compares the page’s calculations with Python in a simulated DOM. | Agreement confirms implementation consistency. Both use the same assumptions. |
| The three circuits behave as specified on synthetic tests. | [C++ tests](hardware/tests/) drive [SystemVerilog](hardware/rtl/) through Verilator. See the [recorded results](hardware/results/replay.txt). | The recurrent unit uses a fixed-point reference. The selector receives scores already computed elsewhere. Only IQ2 has a dot-product circuit. |
| A complete accelerator can run Nano on this FPGA. | **Unverified.** The [Yosys reports](hardware/results/) cover three blocks in isolation. | There is no integrated bitstream, board measurement or checkpoint evaluation. |

## Why we withdrew the token rate

The [historical trace](results/trace.json) budgets **29,112 cycles** for each of 32 events called `recurrent state + conv`. Run `python3 hardware/check_baseline.py` to check all 32 events and all four memory cases shown in the [video](docs/mistral-5-nano-memory.mp4).

Our [16-column state engine](hardware/rtl/gdp_tile.sv) loads 128 rows, performs three sequential updates, then reads out the query. One update costs 128 dot-product cycles, two for residual and gain, and 128 to write the updated state. The [testbench](hardware/tests/gdp.cc) checks each output against the fixed-point recurrence and checks when it is valid.

| One engine with no stalls | Clock cycles |
|---|---:|
| One tile, 128 + 3 × (128 + 2 + 128) + 128 + 1 | 1,031 |
| Four tiles for a 64-column head | 4,124 |
| All 24 heads, excluding convolution | **98,976** |
| Original state and convolution budget | **29,112** |

The new design needs **3.40×** that budget for the state work alone. The precision, parallelism and scope differ. This comparison rules out using the original schedule as evidence for this circuit. It gives no end-to-end slowdown factor. The historical timing calculations below remain available so others can reproduce the discrepancy.

Synthesizing the blocks individually for the UltraScale+ family produced 266, 16 and 0 DSP48E2 primitives. Their sum is 282 of the 360 DSPs on the XCZU3EG. No one has tested these blocks together in this project. The complete design also needs other formats, data paths, control logic, buffers and a memory interface. See [the individual reports, limitations and warnings](hardware/README.md#what-was-tested).

## Deriving the 40 GiB IQ2 result

Steps 1–5 describe storage and data movement. Steps 6–7 reproduce the original hypothetical timing model.

Use the default command, `python3 simulate.py`. One token is decoded after 4,095 synthetic positions. All bytes below use integer counts before rounding. Divide by 1,073,741,824 to obtain GiB.

1. Each routed expert contains two matrices of 768 × 4,096 elements. The IQ2_XXS format uses 66 bytes per 256 weights. That makes **1,622,016 bytes per expert**.
2. The model stores 28 × 512 experts, or **23,253,221,376 bytes**. Only 28 × 10 experts are active on one token, so the corresponding reads are **454,164,480 bytes**.
3. The untied input and output matrices each contain 262,144 × 3,072 elements at 34 bytes per 32 Q8_0 weights. The output projection alone reads **855,638,016 bytes**. The single input row adds 3,264 bytes. Other active Q4_0 matrices read 1,904,007,168 bytes.
4. The resulting **3,213,812,928 matrix bytes** are recorded in [the numerical log](results/iq2.json). Including state and auxiliary transfers gives **3,312,744,188 bytes per token** in the event simulation. These are payload counts. Bus beat rounding also affects the timing.
5. All packed weights and auxiliary parameters take 26,878,951,996 bytes. Add 73,596,928 bytes of cache and state plus a 2 GiB reserve. The total is **27.1015 GiB**, leaving **12.8985 GiB** on the 40 GiB preset.
6. Two hypothetical channels provide 9.600 and 14.928 GB/s peak. At 70% efficiency their combined sustained limit is **17.1696 GB/s**. Dividing by payload gives an optimistic 5.18 tokens/s. The event model also accounts for the bus split, tile rounding, unpacking, MACs, launch costs and pipeline drains.
7. The [trace](results/trace.json) totals **50,867,276 modelled cycles**. At an assumed 250 MHz this is **203.469 ms**, or **4.91 tokens/s**. Neither the cycles nor that clock were measured on hardware.

The 4-bit head variant reads 402,653,184 fewer bytes from the output projection and 1,536 fewer from the embedding row. That change moves the original timing model to 5.57 simulated tokens/s. The trade-off in language quality has yet to be tested.

## Using the bandwidth from the paper

[Hummingbird+](https://doi.org/10.1145/3748173.3779189) reports a 34 GB/s peak for the two memory channels (§3.1). Its Qwen implementation divides weights equally between the two channels and uses a bare-metal setup (§6.2). Even half of Nano’s 25.03 GiB of IQ2 weights would exceed the 8 GiB processor-side memory. We instead distribute frequently read data first and let the larger module hold the excess. The simulator assumes we can implement that layout.

The following runs change only the bandwidth setting and the reserve. We use 17 GB/s per channel as a simplifying assumption. With 70% efficiency, the combined limit is 23.8 GB/s. Applying that peak to 40 GiB extrapolates from the 24 GB board. The paper notes that module rank can affect speed (§6.1). We keep the independent Nano timing model at 250 MHz.

| IQ2 at 4,096 tokens | Reserve | Total required | Modelled cycles | Simulated tokens/s |
|---|---:|---:|---:|---:|
| 40 GiB, 24.528 GB/s peak | 2 GiB | 27.10 GiB | 50,867,276 | 4.91 |
| 40 GiB, 34 GB/s peak | 2 GiB | 27.10 GiB | 38,287,664 | 6.53 |
| 40 GiB, 34 GB/s peak | 0 GiB | 25.10 GiB | 37,640,304 | 6.64 |
| 24 GiB, 34 GB/s peak | 0 GiB | 25.10 GiB | — | Does not fit |

```sh
python3 simulate.py --mix iq2 --board 40 --context 4096 --efficiency 70 --peak-ps 17 --peak-pl 17 --reserve-gib 2
python3 simulate.py --mix iq2 --board 40 --context 4096 --efficiency 70 --peak-ps 17 --peak-pl 17 --reserve-gib 0
python3 simulate.py --mix iq2 --board 24 --context 4096 --efficiency 70 --peak-ps 17 --peak-pl 17 --reserve-gib 0
```

Removing the reserve makes more space for frequently read data on the smaller bank. That is why the model projects a small throughput gain. At 24 GiB, even the 4-bit head variant requires 24.35 GiB with a zero reserve. The [authors’ price table](assets/hummingbird-fig8.jpg) covers the 24 GB assembly. Footnote 1 identifies the FPGA cost as the authors’ supplier price, separate from Mouser and Digi-Key listings. Footnote 2 bases the $25 fabrication and assembly estimate on 100 boards. These figures do not authenticate any third-party seller.

## How much the assumptions matter

| Change to the default | Modelled tokens/s |
|---|---:|
| 60% bus efficiency | 4.22 |
| 70% bus efficiency | 4.91 |
| 84% bus efficiency | 5.88 |
| 64 unpacked weights/cycle at 70% efficiency | 2.63 |
| Split memory by available capacity instead of frequent reads at 70% efficiency | 3.70 |

These scenarios are sensitivity checks. Confidence intervals require real measurements. The original Qwen result is a separate research demonstration. The hardware comparison in the [README](README.md#how-this-compares-with-hummingbird) explains the distinction.

## Repeat or challenge the result

Run the [setup commands](README.md#reproduce) and then `.venv/bin/python reproduce.py --full`. The replay uses temporary files. Floating-point kernels can vary with CPU and BLAS. It reports exact matches separately from equal traffic counts. The [saved transcript](results/validation.txt) records the environment used here. The 450-case CSV uses the 60%, 70% and 84% settings, five contexts, three boards, five mixes and two placement policies. Blank rates indicate insufficient resident memory.

For hardware validation, the most useful first measurements would be simultaneous throughput on both memory controllers and sustained weights per cycle from an integrated IQ2 decoder. Run the [hardware replay](hardware/README.md#reproduce) to compare any new implementation against these tests. A real checkpoint evaluation on representative prompts is needed to compare answer quality.
