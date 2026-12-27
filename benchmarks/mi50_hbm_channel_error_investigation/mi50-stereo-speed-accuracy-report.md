# MI50 stereo inference: speed, accuracy, power, and reliability

## Reliability finding: stop before further load tests

The benchmark process exited with SIGBUS during the isolated convolution phase. The kernel reported that a GPU client consumed poisoned memory, sent SIGBUS, automatically performed a BACO GPU reset, and recorded one additional bad page in the board's EEPROM. The driver reported that the reset succeeded. Its read-only status afterward showed **198 corrected and 3 uncorrected UMC errors and three reserved 4 KiB pages**. We do not know when the corrected errors accumulated or the ultimate cause of the faults.

The kernel log identifies two earlier SIGBUS events in this same boot, at 10:43 and 10:44, with the same poison-consumption and automatic-reset sequence. The new event occurred at 14:11. The earlier benchmark report had correctly recorded the crashes but did not establish their cause; the kernel log now makes the memory-error connection visible. This does not establish whether the card, memory, power, software, or another component caused the underlying faults.

**Further GPU stress and model testing was stopped.** A planned two-minute soak, the remaining layer tests, and additional LAS2-M and iterative LAS2-H checkpoint tests did not run. Therefore there is no evidence here that the card is reliable over long periods. Do not erase the retirement records or disable ECC to make the error counters look better. Investigate the memory error history and current physical setup before considering additional load or a higher power limit. [Linux's AMDGPU RAS documentation](https://docs.kernel.org/gpu/amdgpu/ras.html) describes uncorrectable-error recovery and bad-page retirement.

No power table, power limit, clocks, or voltage were intentionally changed. The kernel's own reset and its EEPROM bad-page update were consequences of the fault and were not requested by the benchmark. Afterward, the power limit read 190 W, the performance level was `auto`, and the live PowerPlay table's SHA-256 matched the saved reference. Idle clock was approximately 860 MHz; an idle reading does **not** establish whether boost still works, and no further GPU load was used to test it.

## What was measured

The completed tests used the released, strictly loaded LAS2-S checkpoint (SHA-256 `dda5ad5495710466f7e5c5a2dff395223893ef68a17d57d88e7ea7dfbb9d08e1`) on PyTorch 2.10.0+rocm7.0 / HIP 7.0.51831, `gfx906`, batch 1, maximum disparity 192 pixels. LAS2-S is a feed-forward network with feature extraction, cost-volume correlation, aggregation, refinement and convolutions; this is real stereo inference, not an 8192-square GEMM stand-in. It is not ARStereo or a recurrent model. The [LAS2 source](https://github.com/TomTomTommi/LiteAnyStereo) and [paper](https://arxiv.org/html/2606.24457) describe the architecture and reference evaluation.

Timing used a real ETH3D image pair resized to each timing shape, resident on the GPU, with three warmups followed by approximately five seconds of synchronized forwards. It excludes decode, resizing, transfers and downstream application work. A separate accuracy pass evaluated all 27 ETH3D training-split scenes at native dimensions, replicate-padded to multiples of 32. Valid pixels are finite ground-truth disparities under the non-occluded mask. EPE and Bad-1 are unweighted averages over scenes; Bad-1 is the percentage of valid pixels with absolute disparity error greater than one pixel.

The same timing pair was used for every configuration. Latency measurements and accuracy are on different image sets and sizes, so the chart below is a **practical proxy for a speed–accuracy tradeoff**, not a matched per-scene latency frontier. These are single short runs, not statistically controlled repeated trials. Some differences are small enough to be measurement noise. The memory fault occurred later in the same process: completed accuracy checks did not encounter a reported exception, but the subsequent error prevents treating this run as proof of error-free long-duration operation.

## Speed–accuracy comparison

At 384 × 1248 pixels per view:

| Configuration | Median forward | Sustained FPS over short timing block | ETH3D EPE, px | ETH3D Bad-1 | Mean clock | Mean sampled power |
|---|---:|---:|---:|---:|---:|---:|
| FP32, NCHW | 24.694 ms | 39.73 | 0.322021 | 3.3437% | 1,686.5 MHz | 166.0 W |
| Mixed FP16, NCHW | 23.699 ms | 41.71 | 0.322174 | 3.3413% | 1,682.8 MHz | 151.8 W |
| Fused FP32, NCHW | 24.224 ms | 40.68 | 0.322021 | 3.3437% | 1,663.4 MHz | 177.1 W |
| Fused mixed FP16, NCHW | 23.376 ms | 42.26 | 0.322210 | 3.3411% | 1,682.9 MHz | 142.5 W |
| FP32, channels-last | 1,056.694 ms | 0.946 | 0.322021 | 3.3437% | 1,700.4 MHz | 92.6 W |
| Mixed FP16, channels-last | 919.907 ms | 1.087 | 0.321992 | 3.3392% | 1,700.6 MHz | 94.2 W |

The fusion test folded 30 adjacent `Conv2d`–`BatchNorm2d` pairs found inside `nn.Sequential` containers in an evaluation-mode copy of the model. It did not change checkpoint files or training behavior. Mixed FP16 means PyTorch autocast: some operations remain in FP32. On this one timing input, fused mixed FP16 had about 5.3% lower median latency than baseline FP32; the increase in mean scene EPE was 0.000189 px and Bad-1 was 0.00255 percentage points lower. These changes are descriptive, not proof of equivalence for every pixel or deployment scene. The greatest scene-level EPE shift between fused mixed FP16 and baseline was 0.001261 px. No user-specific accuracy acceptance threshold was provided.

If EPE and median latency alone are compared with exact recorded decimals, the mathematical nondominated set is mixed FP16 NCHW, fused FP32 NCHW, fused mixed FP16 NCHW, and mixed FP16 channels-last. This includes the very slow channels-last AMP result because its EPE is 0.000030 px lower than fused FP32. That apparent quality gain is tiny relative to the benchmark's scope and is not a useful reason to accept roughly 40 times the latency. A practical shortlist is **NCHW fused FP32** when preserving FP32 behavior is paramount and **NCHW fused mixed FP16** when the observed small aggregate accuracy difference is acceptable. The small latency gain needs repeated matched trials after the reliability problem is resolved.

### Other input shapes

| Configuration | 384×768 median | 512×960 median |
|---|---:|---:|
| FP32 NCHW | 18.440 ms | 25.057 ms |
| Mixed FP16 NCHW | 18.838 ms | 24.139 ms |
| Fused FP32 NCHW | 18.196 ms | 24.635 ms |
| Fused mixed FP16 NCHW | 18.610 ms | 23.770 ms |
| FP32 channels-last | 649.451 ms | 938.677 ms |
| Mixed FP16 channels-last | 566.031 ms | 809.999 ms |

The smaller input shows why precision is not a universal speed switch: AMP was slower than FP32 there in this run. A resized input changes the image and effective disparity geometry; these timings alone are not accuracy claims at those dimensions.

## Convolution investigation

The completed isolated layer was captured from an actual LAS2-S FP32 forward. It is a 3×3 partial convolution with activation shape `[1, 10, 96, 312]` and weight shape `[10, 10, 3, 3]`, stride 1, padding 1, groups 1. Timings synchronize each call and include Python/dispatch overhead; layout conversion was outside the timer. The numerical reference was that same captured convolution in NCHW FP32 on the GPU, not a high-precision CPU oracle.

| Layer setting | Mean per call | Mean absolute output difference vs FP32 NCHW | Maximum absolute difference |
|---|---:|---:|---:|
| FP32 NCHW | 0.0902 ms | 0 | 0 |
| Mixed FP16 NCHW | 0.1093 ms | 0.001480 | 0.013174 |
| FP32 channels-last | 0.3440 ms | 0.00000017 | 0.00000209 |
| Mixed FP16 channels-last | 0.3664 ms | 0.000713 | 0.007332 |

Those measurements cover **one shape only**; they do not establish the best method for all convolution layers. The process crashed after these four results, while progressing to the next captured layer; the precise operation at the crash was not established. The 40× whole-model channels-last slowdown cannot be attributed to this one layer without profiling. The model's image normalization explicitly calls `.contiguous()`, so converting model weights and input does not imply every activation remains channels-last. An upstream [PyTorch ROCm issue](https://github.com/pytorch/pytorch/issues/170764) also documents an NHWC regression on a different workload, but it does not establish the cause here.

MI50's Vega 20 uses packed 16-bit arithmetic; it does not have the later CDNA Matrix Core/MFMA hardware or NVIDIA Tensor Cores. AMD's [Vega ISA reference](https://docs.amd.com/api/khub/documents/7wRUzLpZ~JcaXrupC32ZVA/content) describes packed math. This does not prevent GPU-accelerated convolution, but it helps explain why a modern matrix-core speedup should not be assumed.

After diagnosing reliability, further tuning could test MIOpen's per-shape solver tuning with isolated user database and cache paths, as described in [ROCm 7.0 tuning documentation](https://rocm.docs.amd.com/projects/MIOpen/en/docs-7.0.0/conceptual/tuningdb.html). It can involve expensive kernel searches and startup work, so it was **not** run after the memory fault and no speedup is claimed for it. AMD supports [NHWC for convolution](https://rocm.docs.amd.com/projects/MIOpen/en/docs-7.0.0/how-to/use-nhwc-batchnorm-in-pytorch.html), but actual results here argue strongly against blindly converting this entire model to channels-last.

## What this says about the 190 W cap

For the baseline 384×1248 model, power averaged 166 W and clock averaged 1,686.5 MHz across ten half-second telemetry samples; the fused AMP run averaged 142.5 W and 1,682.9 MHz. These short samples suggest the cap was **not continuously binding** for those runs, in contrast to previous large FP16 matmuls near 190 W and approximately 1.3–1.4 GHz. The 512×960 FP32 block averaged 184.1 W, so some workload phases may be closer to the cap. Instantaneous reported samples can exceed 190 W because reporting and power control can use different averaging windows. Busy percentage is not execution-unit occupancy, and no kernel-level power-limit reason counters or controlled power-limit A/B were collected.

The evidence does not justify raising the cap for LAS2-S as the next step, especially with recurring uncorrectable memory events. It does not prove a higher cap could never help a larger stereo model: LAS2-M, LAS2-H, ARStereo and an extended representative soak were not tested here. ARStereo uses different components and its own checkpoint and needs separate measurement once the faults are understood. Also evaluate accuracy and failure behavior using your actual camera resolution, calibration, lighting, reflective/transparent scenes, and application-specific tolerances.

## Data and interpretation notes

- [Per-configuration timings, 27 per-scene metrics, and four convolution results](mi50-stereo-real-results.json). The added `external_termination_observation` records the SIGBUS. The earlier `error: null` and `alarm: false` fields were checkpointed before abnormal termination; they do not indicate a clean finish.
- [Sampled telemetry](mi50-stereo-real-telemetry.csv) was last saved at the most recent completed measurement; it is not a complete record through the crash. The conservative experiment stop was 85°C junction or memory, checked about every 0.5 s, not a hardware throttle threshold. Samples can miss peaks.
- [Previous matrix-size sweep](mi50-fp16-sweep-report.md) supplies the separate large-GEMM comparison.
- The result files contain scene names but no hostnames, network addresses, or personal home paths. No source repository changes were made for this experiment.
