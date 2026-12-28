# MI50 trial verdict • 28 December 2026

> **Historical procedure and evidence for one board.** Read the [final outcome and porting checklist](../RECOVERY.md) first. Boot images are private. The example addresses, boot files and identity checks require local review.

**The 64 MiB exclusion worked at driver startup, and AMDGPU reported all four saved pages as reserved.** The trial is worth continuing under supervision. It provides no measured evidence of reliable GPU inference yet. Keep the MI50 out of unattended or publication-critical work.

**Current state at 13:40 UTC.** The system returned to the original driver on kernel 6.8.0-146. The live list had zero reserved pages, no exclusion marker and a 190 W cap with automatic DPM. The next normal boot also defaults to stock. Do not run a validation workload on this boot.

## What the hardware showed

I checked the [trial log](../MI50-MOP/trial_verify.log) against the [verifier](../MI50-MOP/trial.py), the supplied EEPROM table and kernel journals from four consecutive boots. The [evidence extract](trial-evidence.json) preserves the relevant kernel messages, timestamps and page calculations. Times below are UTC.

| Boot start | MI50 kernel journal | Other evidence |
|---|---|---|
| 13:13:00 | One 64 MiB commit | Correct PCI target. No separate verification log assumed. |
| 13:19:33 | No commit | Normal boot arguments |
| 13:30:56 | One 64 MiB commit | The supplied verification log falls within this boot |
| 13:35:46 | No commit | Stock driver confirmed live, no reserved pages |

Both corrected trial boots logged memory ECC active, four existing RAS records and the exact range on PCI device `0000:03:00.0`. Neither trial journal showed a matching MI50 reset, poison event, fault or new page save. Both reached an orderly reboot. The earlier checks with a malformed PCI address are separate.

- **13:33:49–13:34:49** — The verifier completed its 60-second idle loop. The policy remained 190 W and automatic. The cap is a limit, not measured energy use. The script checked UMC and graphics error counters, poison and fatal events, idle state and page status at each sample. The log retains the endpoints. It contains no inference output, sustained clock or loaded power trace.
- **Driver identity** — The printed source ID was `9E7D2B974309C4B54B500FA`. The first line about stock files confirms that the rollback files were still in place. Verification also checked the running module build ID and staged image digest.
- **Saved table** — The reconstructed 116 bytes matched the original, including checksum `0x9c`. All four historical uncorrectable errors were on UMC 1, channel 20. Each page was flagged `R`, meaning reserved in [Linux AMDGPU RAS](https://docs.kernel.org/gpu/amdgpu/ras.html). No extra page was present. The threshold warning also appeared on stock boots. The driver prints it while reading existing records. It does not identify a fresh error.

## Why the range matters

The [patch](../MI50-MOP/mi50-experimental-range.patch) emits its commit message only after both ends show committed status and available allocator space falls by exactly 67,108,864 bytes. [AMD's VRAM manager](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/amdgpu_vram_mgr.c#L299-L404) distinguishes pending reservations from committed ones. The range consumes 64 MiB including the four pages, about 0.39% of 16,368 MiB. At most 16,304 MiB remains before other allocations.

| GPU page in incident order | MiB from start of exclusion | Trial status |
|---|---:|---|
| `0x003d1e05` | 30.020 | R |
| `0x003d0a25` | 10.145 | R |
| `0x003d1e45` | 30.270 | R |
| `0x003d1e85` | 30.520 | R |

The range is VRAM-relative `[0x3d0000000, 0x3d4000000)`. It leaves 10.14 MiB below the lowest page and 33.48 MiB above the highest. The same reservation can satisfy each of the four status queries. This combined test does not independently prove that four individual 4 KiB reservations would work on hardware with the range disabled. The separate CPU replay restored 4/4 saved pages with the patch and 0/4 using the original boot path.

The [previous guarded workload](../mi50-ecc-guard-summary.json) began with three reserved pages. The fourth failure occurred on a different page, 256 KiB above page three. Its timing was near [the FP32 pointwise expansion](../mi50-ecc-guard-workload.log). The exact GPU instruction and physical buffer were never identified.

### New CPU-only test

I replayed the installed DKMS allocator functions using a simulated 16,368 MiB address space. [Test source](allocator-check.py) · [results](allocator-check.log)

1. With only the first three pages reserved, an exact request for the fourth page succeeded. Adding the range made the identical request fail with `-ENOSPC`.
2. All 16,384 individual 4 KiB requests inside the exclusion were rejected. Both exterior neighbors were allocatable. Both requests that crossed an edge were rejected.
3. I ran 30,000 allocation and release requests across three placement modes, using a constrained 128 MiB window around the excluded range. The page-rounded requests came from the [actual stereo layer sizes](../mi50-cpu-layer-check.json) for input, weights, output and finite mask. The allocator used both sides, with zero overlapping blocks. The test passed with address, undefined-behavior and leak checks enabled.

This shows the allocator can deny the recorded addresses. The tests used CPU metadata and simulated calls. They did not read HBM or reproduce the real PyTorch allocation trace. The four addresses informed the choice of range, so 4/4 coverage cannot predict the probability of the next fault.

## Decision for stereo research

**Worth a separate guarded test.** If the defect stays localized and uses the normal VRAM allocation path, the exclusion should prevent reuse of these addresses. Channel 20 remains active elsewhere. The earlier 198 corrected events have no retained page-level map. A wider HBM, timing or controller fault could recur outside the interval. The test did not establish boost behavior or rule out a future latch. No power change is justified.

A further implementation detail matters near maximum memory use. The local DKMS compute memory estimate in `amdgpu_amdkfd_gpuvm.c` uses separate RAS and pinned-memory accounting. The custom patch reserves space in the VRAM allocator without updating that estimate explicitly. Leave headroom and do not assume a ROCm free-memory display accounts for the 64 MiB. No capacity discrepancy was measured here.

### Proposed next test, separate from the idle MOP

1. On a future supervised trial boot, repeat the live verification. Confirm the allocator's reserved interval in the device-specific `amdgpu_vram_mm` metadata when available. Keep the 190 W cap, automatic clocks, cooling, existing sleep protections and recovery path. Avoid testing the failed addresses directly.
2. Under an independent monitor, start with a single CPU-referenced FP32 layer on the captured LAS2-S input `[1,80,48,156]` and weights `[160,80,1,1]`. Compare every value using a tolerance established on a healthy reference. Check the finite reduction separately. Validate a full stereo pair at 1248 × 384, batch 1 and max disparity 192 against a trusted reference before increasing duration.
3. If those checks pass, separately replay the original order of the partial 3×3 modes and FP32 pointwise expansion with synchronized checkpoints. Increase exposure gradually, then evaluate representative model inference across multiple clean boots. Keep results provisional and independently verify research outputs.
4. Stop at the first new corrected, deferred or uncorrectable error, poison event, new or missing page, reset, numerical discrepancy, cooling or telemetry failure. Preserve logs. An automatic reset can precede detection. A new uncorrectable error outside the range or unexplained numerical corruption is grounds to take this card out of scientific service and seek repair or replacement. Do not expand the range blindly.

No GPU workload, reboot, change to the trial image, or change to the power, clock or firmware settings was performed during this review.
