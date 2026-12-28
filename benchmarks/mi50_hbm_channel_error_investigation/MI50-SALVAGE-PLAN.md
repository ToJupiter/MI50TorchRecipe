# Initial recovery plan

**Update — 28 December 2026.** [Protected GNOME login and stereo validation passed on separate boots](RECOVERY.md). Keep the MI50 idle on the stock driver. The following text records the earlier investigation.

## Historical findings

27 December 2026 UTC · Vega20 16 GiB · Pro VII firmware 113-D1640600-104 · Linux 6.8.0-146 · AMD DKMS 6.14.14 · ROCm 7.0.2

**Keep this MI50 out of research and do not run a VRAM test on this boot.** The most urgent issue is that the driver saw four saved records at startup and currently lists **zero** retired pages. Assume the allocator can reuse all four. The strongest repair lead is to restore page protection across boots. A second, experimental containment measure can exclude a 64 MiB region around all four failures. Neither fixes a physical defect or establishes stability.

## What changed since the previous report

| Evidence | Previous boot | Current boot |
|---|---|---|
| UMC corrected / uncorrected / deferred | 198 / 4 / 0 | 0 / 0 / 0 |
| Four recorded GPU page numbers | All four shown as reserved, flag `R` | All four absent, empty list |
| Memory ECC | Active | Boot journal explicitly confirms active |
| Power policy | 190 W, automatic | 190 W, automatic, same PowerPlay hash |

At 14:23:13 UTC the new boot logged `RAS records:4 exceeds 90% of threshold:0` for the MI50. I checked the same PCI address, firmware, PCI IDs and active driver source ID. The [new snapshot](mi50-postboot-state.json) supersedes the live status in [the earlier verification](mi50-eeprom-verification.json). Zero counters on this boot say nothing about previous damage. The count in the warning agrees with the original table. I did not reread the EEPROM through privileged debugfs. No evidence here establishes that its contents were erased.

The [Linux RAS interface](https://docs.kernel.org/gpu/amdgpu/ras.html) distinguishes reserved, pending and failed pages. Its empty list provides no evidence of protection. The warning's zero threshold is separate from the module parameter, which is still at its default of −1. In this driver the warning is emitted during the [EEPROM check](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/amdgpu_ras_eeprom.c#L1457-L1481), before the reservation step. Changing the threshold would not implement the missing conversion path.

**Safe check now** — in the unpacked folder, as a normal user, run the following. It reads public state and the journal. Exit 2 and a stop message are expected on this boot. It changes nothing and starts no GPU job.

```bash
python3 mi50-service-check.py
```

Optional evidence for the technician, only if the MI50 is still DRM card 1, is a fresh read of the hardware records. The first command should resolve to a path ending in `0000:03:00.0`. Stop if it differs. Only the file read uses sudo. The offline comparison checks the supplied record format, checksum, mapping and four page numbers. It does not check whether the kernel has reserved them.

```bash
readlink -f /sys/class/drm/card1/device
sudo cat /sys/kernel/debug/dri/1/ras/ras_eeprom_table | python3 mi50-page-audit.py --offline --table -
```

## 1. Can software redirect the work?

**Yes at allocation time, with limits.** A tensor has virtual addresses. AMDGPU can back them with different physical pages. Once a physical address is chosen, hardware determines its HBM channel. Selecting different compute units, streams, shader engines, or a different convolution algorithm cannot enforce a channel ban. A custom kernel might leave holes in its own layout under a verified mapping. Standard dense tensor libraries, scratch buffers, page tables, DMA and firmware would still have independent accesses.

[AMD's UMC 6.1 decoder](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/umc_v6_1.c#L295-L350) combines a 256-byte channel block with an 8 KiB stripe. [GPU pages are 4 KiB](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/amdgpu_gart.h#L35-L40). Under that model, channel 20 occupies bytes `0x1400–0x14ff` of each stripe. Every odd 4 KiB page intersects it. Omitting every such page would strand half of usable memory, leave only 8,184 MiB, and remove consecutive physical pages needed by many allocations. The decoder alone does not verify every physical routing detail. There is no validated 31-channel remap on this board.

### The address cluster makes a smaller experiment possible

| Incident | GPU page number | VRAM offset in MiB | Offset modulo 128 KiB |
|---|---|---:|---|
| 1 | `0x003d1e05` | 15,646.021 | `0x5400` |
| 2 | `0x003d0a25` | 15,626.146 | `0x5440` |
| 3 | `0x003d1e45` | 15,646.271 | `0x5400` |
| 4 | `0x003d1e85` | 15,646.521 | `0x5400` |

All four records name UMC 1, local instance 1, logical channel 20. **All four page numbers also have remainder 5 when divided by 32.** Three addresses are separated by 256 KiB. These are driver-translated and masked error locations. Repeated access placement can bias this pattern. It cannot identify a DRAM bank, a bad bit or the next failing address. The 198 corrected errors have no channel breakdown in the retained records.

The smallest aligned power-of-two interval covering all four is 32 MiB starting at 15,616 MiB. I chose **64 MiB** as an experimental margin. The range is `[0x3d0000000, 0x3d4000000)` relative to VRAM, or 15,616 through 15,680 MiB with the upper endpoint excluded. It leaves about 10 MiB below the lowest and 33 MiB above the highest observation inside the exclusion. There is no statistical confidence boundary here.

| Policy | Space excluded | Remaining from 16,368 MiB before other reservations | Limits |
|---|---:|---:|---|
| Restore four saved pages | 16 KiB | ~16,368 MiB | Protects only known pages |
| Aligned range, including those pages | 64 MiB, 0.391% | 16,304 MiB | Leaves roughly 509.5 MiB on channel 20 under the stripe model |
| Truncate at 15 GiB | 1,008 MiB | 15,360 MiB | Still uses every channel and changes the top of managed VRAM |
| Avoid every odd page | 8,184 MiB | 8,184 MiB | Severe fragmentation and incomplete control of hardware clients |

All 32 channels stay enabled with the 64 MiB exclusion. It removes only about 2 MiB from channel 20. There is no implied 3.125% bandwidth penalty, and no measured performance result for this configuration. A channel-wide or spreading fault can escape immediately. A framework memory budget cannot choose physical pages. [AMDGPU can place non-CPU-visible allocations top down](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/amdgpu_object.c#L144-L161). A small model can therefore use high physical addresses.

### Two different driver changes

1. **Fix restoration first.** The [installed loader](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/amdgpu_ras.c#L2966-L3075) takes these distinct version 1 records through a single-record conversion. This Vega20 has one page per record and lacks the required [conversion callback](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/amdgpu_umc.c#L496-L511). The [caller](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/amdgpu_ras.c#L3571-L3597) can mark the in-memory table invalid while initialization continues. This can also prevent later EEPROM saves. The [restore patch](mi50-vega20-ras-restore.patch) reuses the stored physical page numbers. The [repeated CPU replay](mi50-ras-replay.log) produced 0/4 startup reservation requests with stock logic and 4/4 with the candidate. The actual reboot outcome matches that prediction. The internal failure return was not traced on hardware. This defect cannot explain four distinct original errors in one boot.
2. **Consider one range in a service lab.** The new [experimental range patch](mi50-experimental-range.patch) is off by default. It targets a specified PCI address, Vega20 IDs and memory geometry, after buffer-object setup and before GART setup. It asks the existing [VRAM manager](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/amdgpu_vram_mgr.c#L299-L401) for one volatile range, then checks both ends and the exact decrease in available space. A pending request aborts that probe. A disabled or unmatched target skips the change, so require the explicit boot confirmation. This patch creates no synthetic EEPROM records. It does not cover earlier firmware accesses.

The [allocator replay](mi50-range-replay.log) compiled the new function with the local AMD reservation routines and DRM buddy allocator in userspace. For 64 MiB, all 16,384 excluded pages checked out. In both default and top-down order, 8,152 distinct 2 MiB allocations exhausted the remainder without overlap. Re-reserving each known page added no duplicate charge. With a page already occupied, the underlying request returned success while pending. The candidate detected it and returned `-EBUSY`. Locks, hardware and surrounding kernel state were simulated. This tests allocation metadata only.

Both patches compiled together in a disposable copy for kernel 6.8.0-146. [Build evidence and hashes](mi50-salvage-evidence.json) include the candidate ID and warnings. The module is unsigned, never installed or loaded. No binary is included. A kernel reviewer should examine probe failure cleanup, fixed firmware regions, critical-page handling, memory accounting, and initialization/reset ordering before any trial. Incorrect changes can prevent driver binding, wedge the GPU or corrupt results. **Do not use debugfs `retire_page` as a shortcut.** [AMD's function](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/amdgpu_ras.c#L173-L214) creates a synthetic record, calls the save path and warns of EEPROM corruption.

## 2. Which operation triggered the faults?

**The four crashes do not require the same convolution.** Each involved a controller-reported uncorrectable error, poisoned data reaching a shader, SIGBUS, one new retired page and an automatic reset. The exact instruction and the owner of each physical page are absent from the logs. The retained crash service records show that Python core reports were dropped. There is no recorded GPU program counter or buffer-to-physical-page trace to recover retrospectively.

| UTC | Strongest available attribution | What remains unknown |
|---|---|---|
| 03:43:35 and 03:44:02 | The original run notes put both failures in the FP32 TinyStereo test and its retry. The [benchmark excerpts](mi50-workload-excerpts.txt) has five 3×3 convolutions, ReLUs, input creation, a finite check and timing. It has **no 1×1 convolution**. Later FP32 runs passed. | Specific layer, tensor and failing dispatch |
| 07:11:41 | [Checkpointed results](mi50-stereo-real-results.json) show 2,735 timed model forwards, including 199 FP32 NCHW frames at 384×1248, then 38,799 isolated partial 3×3 calls across four modes. Pointwise expansion was next in capture order. | Last completed checkpoint cannot establish the next active mode or operation |
| 09:50:56 | The [guarded run](mi50-ecc-guard-workload.log) captured a full model forward, completed 45,041 partial 3×3 calls, then entered FP32 NCHW pointwise expansion. First shader report followed its start marker by 2.000354 s. | Last convolution versus a subsequent read, temporary buffer, reduction or delayed reporting |

The [joined evidence](mi50-salvage-evidence.json) shows the first reporting compute units were 2, 15, 4 and 6 across two shader engines. The memory channel stayed the same. The [UMC decoder](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/umc_v6_1.c#L330-L348) requires valid status and UECC to generate those records. This strongly favors a localized **card memory path** problem. The fault could be in HBM cells, a lane, the interposer, the controller or marginal timings under the crossflashed firmware. Four records cannot distinguish them. An ordinary FP32 rounding error does not account for a controller UE. A software or firmware contribution remains possible.

### Why the timing matters

The layer was `fnet.backbone.stages_1.blocks.0.mlp.0`. Each view uses 80 input and 160 output channels, 48×156 spatial positions and no bias. This is mathematically a 160×80 times 80×7,488 product, about 191.7 million FLOPs. Its output is **4,792,320 bytes**. During the two-second loop each convolution wrote an output and synchronized. Immediately afterward the code ran `torch.isfinite(out).all().item()`. This reads the result, produces a 1,198,080-byte logical boolean mask, reduces it and returns a scalar. [PyTorch 2.10's floating-point implementation](https://github.com/pytorch/pytorch/blob/v2.10.0/aten/src/ATen/native/TensorCompare.cpp#L464-L480) includes comparisons and an absolute value. Extra temporaries and reads can expose a location that repeated writes did not. The 354 μs difference from the nominal boundary includes logging, synchronization and reporting delays. It cannot prove the check began or that it failed.

I replayed the real LAS2-S checkpoint on the CPU using the same ETH3D pair, batch 1, 1248×384 and max disparity 192. The model calls that layer for both views. Both results were finite and bit-identical on a second CPU call. Independent NumPy FP64 contractions differed from CPU FP32 by at most **0.000045** across the two views. The [CPU results](mi50-cpu-layer-check.json) support the layer arithmetic. They do not validate a GPU solver. An optional Hugging Face helper emitted an import warning for `httpcore2`. The local checkpoint hash matched and no network access was required.

The local gfx906 [MIOpen FindDb](https://rocm.docs.amd.com/projects/MIOpen/en/docs-7.0.2/conceptual/finddb.html) lists `GemmFwd1x1_0_1` as the fastest cached candidate for this FP32 shape at 0.0632 ms, with Winograd and naive alternatives. A search cache cannot establish which solver actually ran. Avoid pinning a solver based on it.

### Why other tests can pass

- The repository's [OpenCL burn kernel](mi50-workload-excerpts.txt) does FP32 arithmetic in a loop. The logged invocation used 122,880 threads writing one float each into a 480 KiB write-only buffer. It does no result readback. The retained sustained test paired this with PyTorch FP16 GEMM. It does not establish independent OpenCL FP16 memory coverage.
- The square GEMM sweeps reuse an output buffer and check only the first 32 elements for finiteness. The initial copy benchmark compares the first 100 elements. Both are useful performance tests. Neither verifies physical address coverage. The successful CNN, full-model and partial convolution tests also show that FP32 and convolution alone are insufficient explanations.
- Buffer lifetimes, intermediate activations, workspaces, allocator reuse, data patterns and read-after-write behavior differ. We have no physical mapping trace proving which buffers touched the affected region. The final eight telemetry samples were 78–95 W and 40–41 °C HBM. These observations provide no reason to raise the 190 W limit.
- The subsequent iGPU offload attempt ended in a HIP library segmentation fault without another recorded UE or reset. No round trip completed. It is a separate unresolved failure. Selective offload leaves the rest of the MI50 memory exposed.

### What would identify the triggering dispatch

On a healthy comparison card first, log monotonic start and completion markers, device, shape, stride, tensor storage size and solver/kernel trace for each step. Synchronize separately after allocation or copy, one convolution, a readback against the CPU reference, `isfinite`, `all`, and the scalar transfer. Repeat with the same captured data and a preallocated matrix product, and with a known prefilled output passed directly into the checks. Separate these branches into independent runs because extra reads change allocation and timing. Compare a fixed buffer with normal allocator reuse. Test the TinyStereo 3×3 path separately. Record the first failed interval and correlate with UMC, RAS and driver buffer placement if available. A tensor pointer alone is virtual. A consuming shader may expose an earlier fault. Never force access to a retired address for this experiment.

## 3. VRAM testing and decisions

**Best first independent workload after maintenance** — [memtest_vulkan v0.5.0](https://github.com/GpuZelenograd/memtest_vulkan/releases/tag/v0.5.0) with Mesa RADV. It checks written patterns without PyTorch, MIOpen, HIP or rocBLAS. [RADV still uses the AMDGPU kernel driver](https://docs.mesa3d.org/drivers/radv.html), firmware, controller and HBM. A repeat UMC event there would establish that the ROCm user stack is unnecessary for that failure. A clean test cannot clear the board. Retired or excluded pages are deliberately inaccessible, and no ordinary userspace test establishes physical coverage.

| Other option | What it contributes | Limitation |
|---|---|---|
| [AMD RVS MEM, ROCm 7.0.2](https://github.com/ROCm/ROCmValidationSuite/blob/rocm-7.0.2/docs/ug1main.md#memory-test---mem-module) | HIP patterns including walking bits and moving inversions, independent of the model | Still uses HIP. The [sample configuration](https://github.com/ROCm/ROCmValidationSuite/blob/rocm-7.0.2/rvs/conf/mem.conf) targets all devices. The [7.0.2 worker](https://github.com/ROCm/ROCmValidationSuite/blob/rocm-7.0.2/mem.so/src/rvs_memworker.cpp#L219-L281) stores allocation bytes in a 32-bit unsigned integer. Avoid multi-GiB configurations that can wrap at 4 GiB. RVS was not installed here. |
| [MemtestCL](https://github.com/ihaque/memtestCL) | OpenCL patterns with a selectable amount and iteration count | Older tool. Check platform and device explicitly. AMD OpenCL can share portions of the same stack. |
| System Memtest86+ or ordinary GPU burn | Host RAM checks or GPU compute load | Neither qualifies this discrete card's HBM |

### A bounded service procedure

1. **Today, stop at the read-only check above.** Preserve the four records. Keep ECC, the 190 W limit, automatic DPM, existing suspend prevention and runtime PM settings. No forced resets, module reloads, S3, PowerPlay uploads, EEPROM writes, channel mask edits or VBIOS flash. The project's recovery log associates the previous 859 MHz under-load lock with a failed S3 transition. An idle reading at that frequency is inconclusive.
2. **Prefer a service bench with a known-good equivalent board, verified boot fallback and independent display.** Reproduce the instrumentation there first. Review the restoration fix independently. Only in a planned maintenance session with acceptance of boot and latch risk should a technician consider the combined build. Verify four exact `R` entries, intact EEPROM, committed interval, correct driver and settings, no error events, and no clients. The checker is intentionally specific to this lab candidate and board. A different build, replacement board or repair requires separate review. A missing condition means stop. Do not install an unsigned build on the research machine just to pass the check.
3. **Stage the tool without executing it.** Downloading and verifying the archive does not initiate a test. From the unpacked evidence folder use an empty subdirectory. The archive checksum matches the [upstream release metadata](https://api.github.com/repos/GpuZelenograd/memtest_vulkan/releases/tags/v0.5.0) and the downloaded artifact.

```bash
mkdir -p vram-tool
(
  set -eu
  cd vram-tool
  curl -fL -o memtest.tar.xz https://github.com/GpuZelenograd/memtest_vulkan/releases/download/v0.5.0/memtest_vulkan-v0.5.0_DesktopLinux_X86_64.tar.xz
  echo '0e058c28b9d0d6eb04f5edeebce73e8106f88c4ea307d46e98c715da61117d52  memtest.tar.xz' | sha256sum -c -
  tar -xJf memtest.tar.xz --no-same-owner memtest_vulkan
)
```

4. **Only for a separately approved, recovery-equipped service trial after protection is verified.** This command can trigger a GPU reset before any guard can respond. Save unrelated work beforehand. Never run the tester bare. Its [default path](https://github.com/GpuZelenograd/memtest_vulkan/blob/v0.5.0/src/main.rs#L1608-L1695) can auto-select a device and continue beyond five minutes.

```bash
python3 mi50-service-check.py --service-vulkan ./vram-tool/memtest_vulkan --accept-reset-risk
```

The [supervisor](mi50-service-check.py) checks the build, boot marker, all four PFNs, ECC, counters, settings and verified executable. It restricts the child to this card's render node and Mesa RADV, using the [explicit size argument](https://github.com/GpuZelenograd/memtest_vulkan/blob/v0.5.0/src/main.rs#L1644-L1687) of 512 MiB and a six-second timeout including startup. Allocator overhead can exceed the requested buffer. It checks live counters and temperatures, stops on errors or lost telemetry, and rechecks after the interval. The 80 °C stop is a conservative test policy. It cannot cancel already dispatched GPU work, prevent a reset or ensure a hang resolves. Do not retry after any error, timeout outside the planned interval, mismatch, new page, counter increase, signal, unexpected temperature or settings change.

I verified the downloaded executable and bounded invocation with a software Vulkan device on the CPU, network disabled and GPU device nodes hidden. The command reached its planned timeout. I tested the supervisor with synthetic counters and dummy subprocesses. Its real read-only check stopped on this boot. **No MI50 or iGPU workload ran in this investigation. The hardware testing path remains unvalidated.**

### How to decide

| Observation after service | Interpretation and next step |
|---|---|
| Another UE or poison event under RADV | ROCm userspace is unnecessary for this event. Stop and arrange board diagnostics. If the fault follows the card to another validated host, prioritize HBM, controller, interposer and board-specific firmware or training. |
| A new UE outside the interval, especially on channel 20 | The exclusion is inadequate. Stop expanding it by trial and error. Seek professional diagnosis or replace the card. |
| Data mismatch with stable counters | Still a failed integrity check. Verify test code, compiler, mapping, memory path and a known-good card. Keep research off the suspect board. |
| Only one solver fails on multiple healthy matched cards, no UMC errors | Investigate that solver, ABI and runtime combination separately. It does not explain away the original ECC records. |
| One clean sample | Only the allocated sample was exercised. A technician can consider progressively broader verified patterns and representative model tests after reviewing the result. |

For a reliable return to service, require a documented repair or independently validated containment, stable counters, persistent reservations after planned maintenance, and independent numerical and stereo accuracy checks over representative sustained runs. Re-evaluate critical prior outputs on qualified hardware. Recurring UE events following the card warrant replacement for scientific use. No stress-test duration proves permanent reliability.

## Reproduce the offline tests

The two driver replays need this exact local AMD source version, Python 3, a C compiler with sanitizers and the patch utility. They only build temporary userspace programs. The supervisor test uses simulated samples and harmless child processes.

```bash
python3 mi50-ras-replay.py
python3 mi50-range-replay.py
python3 mi50-test-service-check.py
```

For the [CPU layer check](mi50-cpu-layer-check.py), use the original project Python environment and the original workspace's work folder with the model, checkpoint, deps311 and ETH3D assets. These assets are not included. Set `PYTHON` to the absolute path of the project virtual environment's Python executable and `WORK` to the absolute path of the asset folder. Bubblewrap hides the hardware nodes and prevents network access.

```bash
bwrap --ro-bind / / --dev /dev --proc /proc --tmpfs /tmp --unshare-net --setenv HOME /tmp "$PYTHON" -B mi50-cpu-layer-check.py "$WORK"
```

The included [page replay](mi50-ras-replay.py) and [range replay](mi50-range-replay.py) model different stages. Neither emulates full driver startup, ECC electronics, firmware, physical HBM access or recovery. I left power, clocks, firmware, the running driver, boot configuration and the project repository unchanged.
