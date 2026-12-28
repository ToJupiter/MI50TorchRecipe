# MI50 memory investigation

**Update — 28 December 2026.** [Protected GNOME login and stereo validation passed on separate boots](RECOVERY.md). Keep the MI50 idle on the stock driver. The following text records the earlier investigation.

## Historical findings

This directory records the investigation of one 16 GiB MI50 running a Radeon Pro VII VBIOS and ROCm 7.0.2. Its results describe that particular card and stack. The older performance measurements are useful for capacity planning, but the later ECC evidence takes precedence when assessing reliability.

**Initial assessment.** Four uncorrectable memory errors were recorded on UMC 1, logical channel 20, across four distinct pages. All four pages were reserved in the last observation, but the underlying cause remains unknown. Do not treat this card as qualified for scientific work until it is diagnosed and independently validated. The 190 W limit remains unchanged. An offline driver patch addressing possible restoration of retired pages has not been installed and cannot repair the underlying memory-path fault.

The latest selective-offload attempt stopped after approximately 10 seconds when the process segfaulted during the first offload. The observed ECC counts and reserved pages did not change; no complete inference or one-hour stability result was obtained. The original convolution was associated with an error phase, but has not been established as its cause. An iGPU-only custom-kernel check matched one CPU reference, but that is not evidence of an end-to-end fix.

Previously, LAS2-S achieved approximately 24.7 ms per network-only inference at 384×1248 in FP32, and ETH3D training-scene mean EPE was 0.322 pixels. Large FP16 matrix multiplication reached around 16.4 TFLOP/s in one run. These measurements demonstrate capability, not reliable operation. For larger matrix sizes, power near 190 W and reduced clocks were consistent with power-related limiting, but the exact limiting mechanism and benefit of raising the cap were not measured.

Offline firmware inspection could not establish whether the unseen UMC firmware uses the channel-enable field, which bit corresponds to the reported channel, or whether 31 channels can operate. No channel modification or VBIOS flash is justified by these findings.

## Reports

- [Memory failures and driver investigation](MI50-ROOT-CAUSE.md)
- [Channel isolation assessment](MI50-CHANNEL-20.md) and [offline firmware analysis](MI50-VBIOS-OFFLINE.md)
- [Guarded ECC test](mi50-ecc-guarded-test-report.md) and [selective-offload attempt](selective-offload-report.md)
- [Stereo speed and accuracy](mi50-stereo-speed-accuracy-report.md), [FP16 size sweep](mi50-fp16-sweep-report.md), and [earlier benchmark conclusion](CONCLUSION.md)
- [Power-limit source audit](mi50-power-limit-source-audit.md) and [experimental procedure](mi50-power-experiment-mop.md). The procedure is historical research, not authorization or a recommendation to change settings.

The adjacent JSON and CSV files contain selected measurement data and sampled telemetry. Paths and device identifiers have been removed where found. Raw system journals, firmware binaries, and archives are omitted. Some historical reports refer to scripts or bundles that are not part of this collection; their conclusions should be read with those limitations.
