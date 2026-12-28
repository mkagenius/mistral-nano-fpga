# A processor-assisted Nano accelerator for the XCZU3EG

Independent feasibility experiment · 28 December 2026

This is a research add-on to [mkagenius/mistral-nano-fpga](https://github.com/mkagenius/mistral-nano-fpga/tree/f38e86ef19fbba2f9aa2fd16666cd88c1d75834a). It compares three partitions of a full-size, synthetic text decode step. The FPGA logic is written in SystemVerilog, simulated in Verilator and mapped with Yosys. CPU work runs on the development host. No trained weights, board bitstream, routed design, ARM deployment or product benchmark are included.

**Start with the 16-bit matrix engine.** The board's processor would own recurrent state, convolution, normalization, routing, sparse attention, activations and sampling. A single array of 128 multipliers reads packed IQ2_XXS, Q4_0 and Q8_0 matrices. Only the matrix engine and its external interfaces are in this FPGA design. The two RAM placements use the same logic. On five CPU sensitivity trials the 16-bit version retained all 1,400 expert slots while the 12-bit version retained 1,168. These trials use synthetic data with no semantic target.

## Inspect the archived results

Run `python3 verify.py` in the extracted folder with Python 3.10 or later. It uses the standard library, reads the included measurements and fails on inconsistent byte counts, routes, storage addresses, capacity limits, aggregate results or cycle totals. This is an internal consistency check. Rebuilding the circuits and exercising them takes longer.

| Evidence | Location |
| --- | --- |
| Arithmetic, resource counts, prices, both memory budgets | [summary.json](logs/summary.json) |
| Time left for the processor and unmodelled I/O under hypothetical conditions | [budget.csv](logs/budget.csv) |
| Fixed-point and floating-point comparison on the same synthetic data | [precision.json](logs/precision.json) and [seeds.json](logs/seeds.json) |
| 24 GiB placement, reads, 16-bit run | [layout.json](logs/layout.json), [reads-wide.json](logs/reads-wide.json), [forward-wide.json](logs/forward-wide.json) |
| 40 GiB placement and 16-bit run | [resident.json](logs/resident.json) and [forward-resident-wide.json](logs/forward-resident-wide.json) |
| Processor-facing 16-bit engine | [nano_link.sv](rtl/nano_link.sv), [wide.json](logs/wide.json) and [wide-test.txt](logs/wide-test.txt) |
| 12-bit matrix engine with fixed-point recurrent and selector circuits | [nano_soc.sv](rtl/nano_soc.sv) and [forward-system.json](logs/forward-system.json) |
| Synthesis warnings and structural checks | [warnings.txt](logs/warnings.txt) |

The SHA256SUMS manifest covers the shipped sources and logs. On Linux, run `sha256sum -c SHA256SUMS` before rebuilding.

## Rebuild

Use a fresh directory because the scripts replace generated logs in place. The tested environment used little-endian x86-64 Linux, Python 3.12, GCC 14 with C++20, GNU Make, Verilator 5.054, NumPy 2.3.5 and Yosys 0.72. Keep assertions on. The full replay needs several GiB of free RAM and at least 6 GB of free scratch space. A second run can temporarily require the size of a second 4.4 GB file. The generated image is `build/expert-banks.bin`. Runtime depends heavily on CPU speed. The eight single steps, three feedback steps and CPU comparisons may take well over an hour when run sequentially.

From this folder run the following commands.

```sh
git clone https://github.com/mkagenius/mistral-nano-fpga.git ../nano-baseline
git -C ../nano-baseline checkout --detach f38e86ef19fbba2f9aa2fd16666cd88c1d75834a
python3 -m venv ../nano-env
. ../nano-env/bin/activate
python3 -m pip install -r requirements.txt
sh replay.sh ../nano-baseline quick
```

- `quick` builds, tests and maps the selected 16-bit version. It never generates a storage image.
- `smoke` builds all six configurations and exercises the interfaces and layout.
- `full` runs the entire suite in order. `resume` starts the numerical tests after a successful smoke run.
- To run only the preferred pair after `quick`, execute the commands below. The two forward passes independently check every output against the same-precision CPU oracle. The script generates the full synthetic offload image before the first run.

```sh
python3 storage.py
python3 precision.py wide
python3 link.py wide full
python3 resident.py wide
cmp build/output-wide.npy build/output-resident-wide.npy
```

The preparation script verifies SHA-256 digests of 11 upstream files before staging them. No weights, board schematics or vendor project files are fetched. The analogues of resident weights are regenerated on demand, then arranged in stream order by the testbench. The FPGA reader receives actual packed words. A board implementation would need a packer at installation time and a runtime to place them in memory.

## What is tested

The simulator uses the text dimensions and layer pattern from Mistral's configuration, a full vocabulary of 262,144 and one step at position 4096. Prior caches, embeddings, states, convolution history and weights are synthetic. The baseline simplifies trained gains, shortcut mixing, decay and other coefficients. Vision, multi-token prediction, prompt prefill, sampling and a sustained autoregressive loop are outside this test. Matching outputs checks arithmetic and transport, with no claim about model accuracy.

- `forward.py iq2` drives the 12-bit core with always-ready weight input. `iq2h` switches both embedding and output projection to Q4_0. `backed` repeats IQ2 with real file reads. `system` adds two address-generating readers plus response stalls to the backed case. The integer recurrence and top-k indices are checked against NumPy. The test provides the state and score streams directly.
- `link.py full` and `resident.py` instead run all operations except matrix products on the host. Passing `wide` selects 16-bit input activations in both programs. The C++ driver checks every returned 80-bit sum against scalar GGML decoding and a 128-bit integer sum. The Python oracle independently decodes the synthetic quantized weights, multiplies in double precision and casts the scaled outputs to FP32.
- The oracle uses tiles with row counts divisible by four. At a width of 768 the earlier 1,365-row IQ2 tile consumed 270,270 bytes. NumPy discarded two bytes of the final random word between tiles. That made data differ after row 1,365. Every comparison here uses a continuous byte stream, with the same generator, matrix name and layer index. The public baseline's historical output ID is therefore a different test vector.
- Results under `logs/seeds.json` compare five CPU steps with different seeds. Only seed 7 ran through RTL. A match counts identical expert IDs within each layer, ignoring order. The FP32 reference uses the same compressed weights and unrounded FP32 activations and state. It does not recover the original floating-point model. CPU math libraries and processor architectures can change the synthetic routes across machines.

## Interface and model assumptions

The standalone `nano_link` module accepts a 128-bit command beat, then a full vector of 12- or 16-bit signed integers on the same stream. It selects a 512-bit PL or 128-bit PS read channel and issues up to eight same-ID, aligned, incrementing bursts without crossing a 4 KiB boundary. Four row results and status use three 128-bit beats. The host supplies one scale per input vector and rescales the returned sums. See the [header definition](rtl/nano_link.sv) and [driver](tests/link.cc). Reset after a malformed packet. Discard the complete response if any error flag is set. There is no timeout recovery for a hung slave. Use a trusted driver.

The maximum width is 12,288 elements. An IQ2 magnitude of at most 43, group factor at most 31/8, half-precision scale at most 65,504 and absolute activation at most 32,768 bound the absolute integer sum. Scaling by 2^27 uses less than 97.59% of the signed 80-bit positive range even at this conservative bound. Q4 and Q8 have smaller maxima. The weight bus includes the scale blocks.

The full packet trials use a deterministic in-order test slave with 32-cycle minimum latency, a 70% chance of presenting a fresh eligible read beat, 80% acceptance of read addresses and 95% readiness for output. The two memory channels serve one command at a time. This is one stress profile. Clocks counted are for the simulated interfaces and circuits. The quoted rates in the budget CSV are assumptions. A negative value means the specified target is already exceeded even before the omitted work. Positive time must still cover the processor, scheduling, DMA overhead, cache management, contention and remaining I/O.

### Memory maps

- **24 GiB.** Seven full routed banks on the processor side, 17 on the programmable-logic side. Layers 3, 13, 23 and 33 (zero-based) and the input table live in a generated file. The firmware could keep a duplicate 80.39 MiB copy of auxiliary data and state in the PS bank. That leaves 487.61 MiB there after the 2 GiB operating reserve, input row and staging buffers. The PL bank has 175.61 MiB free. Every selected pair is fetched by one aligned application read. The host filesystem may cache reads. SSD timing and the number of physical NVMe requests are unknown.
- **40 GiB.** All matrix weights, including all expert banks, use the PL side. The input table, state, auxiliary data and reserve use the PS side. No per-step file reads. The model assumes usable 8 and 32 GiB regions. The paper describes this option. Verify the exact SO-DIMM, rank configuration, address decoding and controller before relying on it.
- Both use symbolic offsets. The simulation checks ranges within each memory, including addresses above 4 GiB. It does not train DDR or validate a physical address map.

### Interpreting the numbers

Yosys uses `synth_xilinx -family xcup -noiopad -noclkbuf` and a structural check. Logic LUTs count LUT1 to LUT6 only. The 16-bit mapping also uses distributed RAM and shift registers. The separate MIG and DMA values in the summary are comparison points from the paper and AMD's Kintex UltraScale+ table, respectively. They were not synthesized together with this design. Do not use their arithmetic sum to claim timing closure. Vivado placement, clock crossing, DDR PHY and controller, AXI interconnect, both DMA directions, firmware and rail power measurements are outstanding.

## Sources and credits

- Jindong Li, Tenglong Li, Guobin Shen, Dongcheng Zhao, Qian Zhang and Yi Zeng, [Hummingbird+](https://doi.org/10.1145/3748173.3779189), FPGA 2026. See sections 3.1, 6.1 and 7, figures 8–9 and tables 5–6. [Li's Qwen demo](https://www.linkedin.com/posts/jindong-li-a108a0312_fpga-isfpga-isfpga2026-activity-7435609870176923648-XkuM) and [the post by @crazyMLguy](https://x.com/crazyMLguy/status/2137376010249421069) prompted this independent investigation. No Hummingbird+ RTL is included.
- [Mistral model](https://huggingface.co/mistralai/NemoChonk-Nano-95B-A7B-Preview), [configuration](https://huggingface.co/mistralai/NemoChonk-Nano-95B-A7B-Preview/blob/main/params.json), [llama.cpp model graph](https://github.com/ggml-org/llama.cpp/blob/master/src/models/nemochonk.cpp), [Unsloth files](https://huggingface.co/unsloth/NemoChonk-Nano-95B-A7B-Preview-GGUF/tree/main). GGML codebooks and scalar reference routines come from the pinned baseline under its included [MIT notice](https://github.com/mkagenius/mistral-nano-fpga/blob/f38e86ef19fbba2f9aa2fd16666cd88c1d75834a/vendor/ggml-LICENSE.txt).
- AMD [DS890 table 21](https://docs.amd.com/api/khub/documents/dGU6Y~1b8XPqDFk5ulti6g/content#page=20), [PG150 DDR4](https://docs.amd.com/r/en-US/pg150-ultrascale-memory-ip/DDR4-SDRAM?tocId=kZ5EHrKwA3ZjhTDKVw2xdg), [DMA resource data](https://download.amd.com/docnav/documents/ip_attachments/axi-dma.html) and [authorized distributors](https://www.amd.com/en/corporate/contacts/authorized-distributors/adaptive-computing-products.html).
- US dollar pricing checked on 28 December 2026 at [Mouser](https://www.mouser.com/en/ProductDetail/AMD-Xilinx/XCZU3EG-2SFVC784I?qs=rrS6PyfT74fnZv67HPKP%252BQ%3D%3D) and [WIN SOURCE](https://www.win-source.net/products/detail/amd/xczu3eg-2sfvc784i.html). These are listings. The latter's chip provenance has not been authenticated. No single-board price or guarantee of supply is implied.

## Further checks

### Autoregressive feedback

`sequence.py` runs three successive steps on the 24 GiB plan. It starts with synthetic history at position 4,093, reads a row from the on-disk input table, picks the largest output score and uses that index for the next input. The host preserves convolution history, recurrent state, sparse keys, values and index keys. The processor-side logic is shared between the tests. The two paths differ in how they compute every large matrix product and how they obtain the selected embedding and offloaded expert bytes. They do separate runs and never feed reference scores into the RTL path.

After the quick build and `python3 storage.py`, run `python3 sequence.py cpu`, `python3 sequence.py rtl`, then `python3 sequence.py compare`. The comparison checks every output score as raw FP32 bytes, every expert route and digests of state and sparse selections. The numerical IDs carry no semantic meaning. This finite regression is separate from prefill, trained text generation or a sustained performance benchmark.

### Existing GGUF files

Run `python3 gguf_inventory.py --test` to check the header reader against generated fixtures. Run `python3 gguf_inventory.py /path/to/file.gguf` with a local, little-endian GGUF v3 file, giving every shard as a separate argument when applicable. This standard-library script reads the directory and skips the actual tensor payload. It compares counts of shapes and types for 486 expected matrices including the input table. It cannot validate tensor semantics, values, quality, memory alignment or file integrity. A difference may require a naming or layout review, tensor conversion or another decoder. A match is only a preliminary screen. Some checkpoints store fused projections or additional heads. The supplied checks use synthetic directories only.

See the [GGUF specification](https://github.com/ggml-org/ggml/blob/master/docs/gguf.md) and [GGML type identifiers](https://github.com/ggml-org/llama.cpp/blob/master/ggml/include/ggml.h). The standard file sizes in the report come from Unsloth's Git LFS pointers for [IQ2](https://huggingface.co/unsloth/NemoChonk-Nano-95B-A7B-Preview-GGUF/raw/main/NemoChonk-Nano-95B-A7B-Preview-UD-IQ2_XXS.gguf), [Q2_K_XL](https://huggingface.co/unsloth/NemoChonk-Nano-95B-A7B-Preview-GGUF/raw/main/NemoChonk-Nano-95B-A7B-Preview-UD-Q2_K_XL.gguf) and [IQ3](https://huggingface.co/unsloth/NemoChonk-Nano-95B-A7B-Preview-GGUF/raw/main/NemoChonk-Nano-95B-A7B-Preview-UD-IQ3_XXS.gguf).

### Timing floor

For the 16-bit version the commands are serialized, and each loads all activation beats before the first weight request. Count PL bytes / 64 plus PS bytes / 16 plus command and activation bytes / 16. For PL-side IQ2 add an extra cycle per 64-byte code beat, 32 of every 33 words, or PL IQ2 bytes / 66. The narrower PS path already spends at least four cycles assembling each word. The bound ignores other stalls and pipeline delays. It applies only to this command schedule and these mixes.

### Optional Vivado experiment

The included `vivado_ooc.tcl` targets the 16-bit module with a trial core clock. It has only been checked for Tcl syntax. Vivado was unavailable. After preparing sources, a separate AMD installation can run `vivado -mode batch -source vivado_ooc.tcl -tclargs 5.0` from this directory. It requests an out-of-context synthesis, placement, routing and timing reports in `build/vivado-5.0`. Inspect warnings, inferred memories, ROM initialization, timing slack, hold paths and unconstrained paths. The script has no pin, external I/O, DMA, DDR or full-system clock constraints and does not produce a board bitstream. See AMD's [synthesis command](https://docs.amd.com/r/en-US/ug835-vivado-tcl-commands/synth_design).

### Test a target

Run `python3 budget.py` with the stored 16-bit cycle counts. For example, `python3 budget.py --gib 24 --mhz 200 --disk 500 --tokens 1 --overhead 50 --chip 117.77` adds 50 microseconds of unmodelled CPU dispatch per command. Set `--gib 40` and supply a quoted `--module` price to evaluate the larger card. The default 24 GiB module price is the paper's $33. Enter other costs with `--extras`. The remaining $72 is held fixed at the paper's assumptions. If the time remainder is zero or negative, the reported minimum CPU rate is null. Higher available CPU throughput alone cannot resolve a negative time budget.
