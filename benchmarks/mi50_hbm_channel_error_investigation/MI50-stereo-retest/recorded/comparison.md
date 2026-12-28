# MI50 protected boot • stereo rerun

All bounded checks passed. A longer deployment and independent validation of scientific results remain separate decisions.

LAS2-S • batch 1 • max disparity 192 • 190 W cap • 27 ETH3D training scenes per configuration. Each timing block used a resized resident pair. Accuracy used the native images. The old comparison run later ended with a memory error.

## Speed, accuracy and telemetry

| Mode | H × W | Median ms | Old ms | Δ time % | FPS | MHz | W | EPE px | Bad-1 % | Δ EPE px | Δ Bad-1 pp |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| fp32_nchw | 384x768 | 18.527 | 18.440 | +0.47 | 53.84 | 1680.7 | 150.7 | 0.322021 | 3.3437 | +0.000000 | +0.0000 |
| fp32_nchw | 384x1248 | 24.548 | 24.694 | -0.59 | 40.65 | 1673.1 | 166.6 | 0.322021 | 3.3437 | +0.000000 | +0.0000 |
| fp32_nchw | 512x960 | 24.958 | 25.057 | -0.40 | 40.02 | 1661.0 | 179.8 | 0.322021 | 3.3437 | +0.000000 | +0.0000 |
| amp_nchw | 384x768 | 18.506 | 18.838 | -1.76 | 53.87 | 1681.7 | 128.2 | 0.322174 | 3.3413 | +0.000000 | +0.0000 |
| amp_nchw | 384x1248 | 23.488 | 23.699 | -0.89 | 42.49 | 1678.5 | 156.8 | 0.322174 | 3.3413 | +0.000000 | +0.0000 |
| amp_nchw | 512x960 | 23.862 | 24.139 | -1.15 | 41.81 | 1679.2 | 156.0 | 0.322174 | 3.3413 | +0.000000 | +0.0000 |
| fused_fp32_nchw | 384x768 | 17.963 | 18.196 | -1.28 | 55.54 | 1679.3 | 154.9 | 0.322021 | 3.3437 | +0.000000 | +0.0000 |
| fused_fp32_nchw | 384x1248 | 24.069 | 24.224 | -0.64 | 41.50 | 1663.7 | 180.0 | 0.322021 | 3.3437 | +0.000000 | +0.0000 |
| fused_fp32_nchw | 512x960 | 24.636 | 24.635 | +0.00 | 40.58 | 1663.0 | 171.6 | 0.322021 | 3.3437 | +0.000000 | +0.0000 |
| fused_amp_nchw | 384x768 | 18.139 | 18.610 | -2.53 | 54.98 | 1677.5 | 130.9 | 0.322210 | 3.3411 | +0.000000 | +0.0000 |
| fused_amp_nchw | 384x1248 | 23.128 | 23.376 | -1.06 | 43.15 | 1684.2 | 165.5 | 0.322210 | 3.3411 | +0.000000 | +0.0000 |
| fused_amp_nchw | 512x960 | 23.396 | 23.770 | -1.57 | 42.65 | 1679.8 | 157.2 | 0.322210 | 3.3411 | +0.000000 | +0.0000 |
| fp32_channels_last | 384x768 | 652.447 | 649.451 | +0.46 | 1.53 | 1699.3 | 94.5 | 0.322021 | 3.3437 | +0.000000 | +0.0000 |
| fp32_channels_last | 384x1248 | 1055.408 | 1056.694 | -0.12 | 0.95 | 1699.8 | 92.0 | 0.322021 | 3.3437 | +0.000000 | +0.0000 |
| fp32_channels_last | 512x960 | 939.749 | 938.677 | +0.11 | 1.06 | 1699.9 | 100.6 | 0.322021 | 3.3437 | +0.000000 | +0.0000 |
| amp_channels_last | 384x768 | 568.265 | 566.031 | +0.39 | 1.76 | 1699.0 | 92.7 | 0.321992 | 3.3392 | +0.000000 | +0.0000 |
| amp_channels_last | 384x1248 | 923.462 | 919.907 | +0.39 | 1.08 | 1699.3 | 96.5 | 0.321992 | 3.3392 | +0.000000 | +0.0000 |
| amp_channels_last | 512x960 | 812.257 | 809.999 | +0.28 | 1.23 | 1699.3 | 96.6 | 0.321992 | 3.3392 | +0.000000 | +0.0000 |

## Sustained FP32 forward

4854 frames in 120.01 s, 40.45 FPS and 24.683 ms median. The soak averaged 1666.7 MHz and 173.6 W across 471 samples. Elapsed time includes periodic checks.

Whole-run peak sampled junction and HBM temperatures were 84.0 and 66.0 °C. Telemetry can miss short events. Δ values use the earlier short GPU runs. Positive time changes mean slower forwards.

## Previously failing sequence

| Layer | Mode | Repeated calls | Mean ms | Relative L2 vs CPU |
|---|---|---:|---:|---:|
| partial_3x3 | fp32_nchw | 18418 | 0.10129 | 3.23415e-07 |
| partial_3x3 | amp_nchw | 15552 | 0.12084 | 0.00152038 |
| partial_3x3 | fp32_channels_last | 5491 | 0.35685 | 2.71325e-07 |
| partial_3x3 | amp_channels_last | 5105 | 0.38424 | 0.000714173 |
| pointwise_expand | fp32_nchw | 13233 | 0.14358 | 0 |
| pointwise_expand | amp_nchw | 14186 | 0.13330 | 0.00031986 |
| pointwise_expand | fp32_channels_last | 1068 | 1.86543 | 1.76448e-07 |
| pointwise_expand | amp_channels_last | 1078 | 1.84882 | 0.00031985 |
| downsample_3x3 | fp32_nchw | 9190 | 0.21072 | 1.08479e-06 |
| downsample_3x3 | amp_nchw | 11062 | 0.17376 | 0.000437662 |
| downsample_3x3 | fp32_channels_last | 38 | 53.47910 | 1.01507e-06 |
| downsample_3x3 | amp_channels_last | 45 | 45.10026 | 0.000248254 |
| depthwise_1x21 | fp32_nchw | 2709 | 0.73122 | 7.42384e-08 |
| depthwise_1x21 | amp_nchw | 2817 | 0.70293 | 0.000358964 |
| depthwise_1x21 | fp32_channels_last | 2902 | 0.68218 | 7.42384e-08 |
| depthwise_1x21 | amp_channels_last | 2855 | 0.69354 | 0.000358964 |
| stem_3x3 | fp32_nchw | 13562 | 0.14051 | 1.86919e-07 |
| stem_3x3 | amp_nchw | 12515 | 0.15273 | 0.000898382 |
| stem_3x3 | fp32_channels_last | 3637 | 0.54297 | 1.31418e-07 |
| stem_3x3 | amp_channels_last | 3484 | 0.56701 | 0.000547673 |
| stem_16_3x3 | fp32_nchw | 11685 | 0.16426 | 3.08495e-07 |
| stem_16_3x3 | amp_nchw | 11734 | 0.16340 | 0.00106763 |
| stem_16_3x3 | fp32_channels_last | 540 | 3.69955 | 2.71938e-07 |
| stem_16_3x3 | amp_channels_last | 539 | 3.71008 | 0.000485079 |

[Full results](results.json) · [Telemetry](telemetry.csv) · [Sanitized guard transcript](guard_run.log)
