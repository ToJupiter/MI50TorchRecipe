# MI50 stereo validation • 28 December 2026

> **Historical procedure and evidence for one board.** Read the [final outcome and porting checklist](../RECOVERY.md) first. Boot images are private. The example addresses, boot files and identity checks require local review.

**The combined AMDGPU fix passed its first recorded full stereo test under load.** It kept all four known bad pages reserved, excluded the intended 64 MiB and let the previously failing workload complete. I would retain this protected boot option for supervised testing. I would still require independent checks of scientific results and more thermal margin before unattended work.

**Keep the MI50 idle on the current boot.** At the [15:31 UTC check](boot-at-review.json), the machine had rebooted into the stock driver on 6.8.0-146-generic. The live bad-page list was empty, the quarantine parameter was absent and the boot journal lacked the exclusion marker. The stock journal still reported four stored records. A clean counter on a new boot does not establish protection.

| Question | Finding | Confidence |
|---|---|---|
| Did the protected driver reserve the intended memory? | All four page IDs matched throughout. The allocator confirmed the exact range before and after the load. | High for this boot |
| Did the old failure recur? | Both FP32 expansion blocks completed. No new ECC, poison, reset, SIGBUS or page event was observed. | High for this suite |
| Did it cost performance or accuracy? | FP32 sustained 40.45 FPS. All 162 saved per-scene comparisons matched historical scores. | No material regression visible in the tested conditions |
| Is the physical memory healthy? | Channel 20 remains in use outside the excluded interval. The scope of the underlying fault is unknown. | Unresolved |
| Is it ready to run all day? | The continuous phase lasted 120 seconds. The junction reached 84 °C against an 85 °C guard cutoff. | Insufficient evidence |

## What changed at the previous failure point

The [earlier incident](../mi50-ecc-guarded-test-report.md) ended about two seconds after the first FP32 NCHW pointwise expansion started. The kernel logged poison consumption, sent SIGBUS and reset the GPU. The uncorrectable count and reserved page count each rose from three to four. The 198 corrected events were already present at that run's start. Counts across reboots are separate.

The protected replay used the same LAS2-S layer, trained weights, input shape of 1 × 80 × 48 × 156 and 160 × 80 × 1 × 1 weights. The four preceding partial 3×3 blocks completed 44,566 calls, close to the earlier 45,041. I aligned the old workload and SIGBUS timestamps with the new worker phases and sampled telemetry.

| First FP32 expansion window | Earlier failure | Protected replay |
|---|---:|---:|
| Duration to SIGBUS or timed block completion | 2.0007 s | 2.0001 s |
| Sensor samples | 8 | 8 |
| Mean graphics clock | 1,576.5 MHz | 1,581.8 MHz |
| Mean power reading | 85.3 W | 83.8 W |
| Mean GPU busy | 57.4% | 59.5% |
| Junction range | 48–52 °C | 48–52 °C |
| HBM range | 40–41 °C | 40–41 °C |
| Outcome | No completion logged | 13,233 calls and a successful output check |

The second FP32 NCHW expansion block completed another 10,040 calls. **23,273 timed calls** passed through the suspect path. Both block-end outputs matched CPU FP32 exactly on the captured inputs. Separate checks of both stereo views against CPU FP64 had a maximum absolute difference of 0.000045. Across six isolated layers, four modes and two passes, the worker completed **287,135 timed convolutions**. It compared block-end outputs, so this count measures exposure rather than independent accuracy checks.

These similar power and temperature readings make excessive heat or reaching 190 W a poor explanation for that particular failure. The original crash came close to the boundary between the convolution loop and the finite-value check. Its exact instruction and physical buffer remain unknown. The current result supports containment of an address-dependent problem. A different boot, memory layout, boot options and added checks could also change which buffers are touched. There is no need to expose the old addresses deliberately to test causality.

## Evidence that the protection worked

The [guard log](../MI50-stereo-retest/recorded/guard_run.log) and [saved run](../MI50-stereo-retest/recorded/comparison.md) describe **one complete GPU suite**, from 15:13:45.875 to 15:20:31.526 UTC, about 6 minutes 46 seconds after the initial idle verification. The CPU rehearsal is separate. The worker exited with code 0.

- I checked both kits' file manifests, the historical result and benchmark digests, 122 model and data files, and 32 CPU references. The new and old tests used the same checkpoint, PyTorch 2.10.0+ROCm 7.0 and HIP 7.0.51831. The optional Hugging Face import warning did not prevent the strict offline load.
- I queried the kernel journal for the boot recorded in the result. It showed active memory ECC and one successful exclusion commit. The complete boot had no guard-matched kernel fault. This corroborates the empty run-specific kernel log. The startup warning about four records and a zero threshold appears on stock too and refers to existing records.
- Both printed EEPROM tables reconstructed to the same 116 bytes with checksum 0x9c. The four historical uncorrectable records all map to UMC 1, channel 20. Page numbers 0x003d1e05, 0x003d0a25, 0x003d1e45 and 0x003d1e85 lie inside the VRAM-relative interval [0x3d0000000, 0x3d4000000). The range consumes 0.39% of the reported 16,368 MiB, including the four pages.
- All 1,571 [telemetry samples](../MI50-stereo-retest/recorded/telemetry.csv) passed the page-identity and driver/power checks. All four pages stayed in the [AMDGPU reserved state](https://docs.kernel.org/gpu/amdgpu/ras.html). Pending and failed reservations, memory corrected, uncorrectable and deferred errors, monitored graphics errors, poison creation and consumption, and fatal counters were all zero. The median interval was 255 ms. The longest gap before the end check was 264 ms. The final 2.255 s gap was between two finished samples.
- The guard verified the allocator range at both ends of the suite. It sampled page status during the run. The broad reservation can itself satisfy individual page status queries, so the [page restore](../MI50-MOP/mi50-vega20-ras-restore.patch) and [range reservation](../MI50-MOP/mi50-experimental-range.patch) were validated together. The [earlier allocator review](../MI50-trial-review/MI50-TRIAL-VERDICT.md) explains the coverage and why to leave allocation headroom.

A new fault elsewhere on the same HBM channel remains possible. This experiment cannot settle whether HBM cells, a controller, firmware or a software interaction originally generated the errors. Repeated calls on reused allocations do not constitute a full-VRAM test or provide a defensible hourly failure probability.

## Sustained real stereo inference

LAS2-S, batch one, maximum disparity 192, FP32 NCHW, 384 × 1248. The timing loop reused one resized ETH3D pair already resident on the GPU and synchronized each forward. The 4,854 forwards in 120.009 s yielded **40.45 FPS** including periodic checks. Median latency was **24.683 ms** and p95 was **24.993 ms**. A 30 FPS budget leaves about 8.34 ms at that p95 for all other work. Camera capture, transfers, preprocessing and downstream processing still need measurement.

| Interval | Mean MHz | GPU busy | Mean W | Mean junction | Mean HBM |
|---|---:|---:|---:|---:|---:|
| First 30 s | 1,669.2 | 97.6% | 173.4 | 74.5 °C | 57.4 °C |
| Last 30 s | 1,666.1 | 97.5% | 174.0 | 82.4 °C | 64.7 °C |
| Full 120 s | 1,666.7 | 97.5% | 173.6 | 79.3 °C | 61.9 °C |

**No sign of the 859 MHz lock under load.** Across the entire suite, all 1,195 samples at or above 90% busy read 1,530–1,704 MHz. The sustained phase stayed between 1,612 and 1,699 MHz. The first-to-last 30-second clock change was only −3.1 MHz. Raw per-frame latencies were not saved, so the clock trend cannot establish frame-by-frame stability.

**Keep 190 W and automatic clocks.** The [AMDGPU power interfaces](https://docs.kernel.org/gpu/amdgpu/thermal.html) distinguish instantaneous power from the selected cap. The cap remained 190 W at every sample. Of 471 sustained readings, 85 were at or above 190 W, including 79 above it and a peak of 211 W. Mean clock was 1,644 MHz in those 85 samples versus 1,672 MHz otherwise. Transient power pressure is plausible. These observations cannot isolate a limiting mechanism or predict gains from raising the cap.

**Thermal margin is the immediate constraint on longer testing.** The junction reached 84 °C nine times in the sampled data, first at 91.56 s. There were 59 samples at 83 °C or above. The final three ten-second means rose from 82.1 to 82.5 to 82.7 °C. HBM peaked at 66 °C. The 85 °C threshold is the operator's stop setting. A 1 °C sampled margin leaves little allowance for a warmer room, longer run or missed peak. Thermal equilibrium and throttling were not established.

## Accuracy and mode choice

I independently rescored the saved CPU maps against finite, non-occluded ETH3D ground truth. The 27 training scenes contained 5,914,107 valid pixels. Equal weighting per scene gave CPU mean absolute disparity error (EPE) of 0.322021 px and 3.3437% of pixels over 1 px error (Bad-1). The [GPU results](../MI50-stereo-retest/recorded/results.json) exactly reproduced the historical valid count, EPE and Bad-1 for every scene in every mode. The historical job later crashed, so the independent reference matters. Raw GPU maps were not saved for a second pixel-by-pixel calculation.

| Mode | 384 × 1248 median | Short FPS | Native EPE, px | Native Bad-1 | Largest recorded difference from CPU, px |
|---|---:|---:|---:|---:|---:|
| FP32 NCHW | 24.548 ms | 40.65 | 0.322021 | 3.3437% | 0.000315 |
| Fused FP32 NCHW | 24.069 ms | 41.50 | 0.322021 | 3.3437% | 0.000553 |
| Mixed precision NCHW | 23.488 ms | 42.49 | 0.322174 | 3.3413% | 1.350 |
| Fused mixed precision NCHW | 23.128 ms | 43.15 | 0.322210 | 3.3411% | 1.688 |
| FP32 channels-last | 1,055.408 ms | 0.95 | 0.322021 | 3.3437% | 0.000235 |
| Mixed precision channels-last | 923.462 ms | 1.08 | 0.321992 | 3.3392% | 1.058 |

**Use FP32 NCHW as the research baseline.** It received the sustained test and stayed close to CPU. Fused FP32 is a candidate for a small speed improvement. Fused mixed precision reduced short-test latency by 5.79% relative to FP32, with an EPE increase of 0.000189 px. On playground_2l, 0.0449% of full-map pixels differed from CPU by over 1 px. That is disagreement with the reference, separate from ground-truth error on the valid mask. Validate depth-sensitive regions on your own imagery before accepting that trade. Avoid channels-last for this model on this stack.

Across 18 short timing blocks the worker ran 2,803 timed forwards, for 7,657 including the sustained phase. The 12 NCHW median latencies changed by −2.53% to +0.47% versus their historical counterparts, with median change −0.97%. A single comparison per setting gives no basis to claim acceleration from the patch. The two-minute phase checked finiteness every 100 frames and compared against CPU every 500, plus final checks. That gives ten CPU checks including the last. The final map's mean and maximum absolute differences were 0.00000454 and 0.0000811 px.

The supplementary checks also completed. The synthetic shifted pair gave zero EPE. Median timings were 2.659 ms for FP16 cost-volume Conv3d, 0.534 and 0.673 ms for the small untrained FP16 and FP32 stereo CNNs, and 1.306 ms for the FP32 training step with a nonzero weight update. These short checks add operator coverage. Only the FP32 LAS2-S configuration received the two-minute run.

## Decision and next evidence

1. Keep the protected GRUB option separate and keep stock as a recovery path. Selecting ordinary kernel 146 alone leaves this card exposed. The successful receipt belongs to an earlier boot and cannot satisfy the same-boot requirement to change the default.
2. Verify airflow through the heatsink and exhaust before more sustained load. Retain the 85 °C guard, 190 W cap, automatic clocks and sleep precautions. Avoid power changes, firmware edits, resets and deliberate accesses to excluded memory.
3. On a future supervised boot of **MI50 protected - stereo validation (146 console)**, use `python3 -IB guard.py check` from the [retest folder](../MI50-stereo-retest/README.md) as the normal user. This checks the protected boot at idle. Require all four pages and the exact allocator interval. A failure means keep the card idle.
4. After improving thermal margin, repeat the bounded suite on a separate protected boot before extending exposure. For the next stage use changing stereo pairs, representative memory use and independent CPU or known-good GPU spot checks. Keep results provisional. The existing guard covers its child workload only. A successful idle check cannot supervise a separate process.
5. Stop at the first new ECC event, changed page, poison, reset, unexplained numerical error, lost monitor, sustained low clock under load or thermal cutoff. An automatic reset can precede software intervention. A new uncorrectable error outside the range or unexplained corruption warrants removing the board from scientific service pending repair or replacement.

[Audit calculations](evidence.json) · [Analysis code](audit.py) · [Worker implementation](../MI50-stereo-retest/worker.py) · [Guard implementation](../MI50-stereo-retest/guard.py)

The [sustained sample series](soak.json) lists elapsed seconds, junction °C, HBM °C, clock MHz, power W and GPU busy percent, in that order.

The audit used saved artifacts, read-only system observations and the journal. It launched no GPU jobs and changed no driver, boot or power settings. The generated evidence omits the local host name, home directory and boot UUID. Raw source logs remain local.
