# MI50 FP16 matrix-size sweep

The measurements support **both a power-related clock constraint for the larger workloads and a substantial matrix-size / implementation-efficiency effect**. They cannot establish the exact throttling reason or predict the speedup from raising the cap, because power and clock limits were not changed and hardware performance counters were not collected.

## Reverse-pass results

| Square matrix size | FP16 TFLOP/s | Mean SCLK (MHz) | Mean reported power (W) | GPU busy mean (%) | Junction peak (°C) |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 512 | 4.53 | 1672 | 175.9 | 98.9 | 80 |
| 1024 | 9.94 | 1680 | 169.9 | 98.9 | 80 |
| 2048 | 9.47 | 1360 | 190.9 | 98.9 | 84 |
| 4096 | 9.86 | 1324 | 191.2 | 99.1 | 84 |
| 6144 | 9.91 | 1309 | 187.1 | 99.4 | 83 |
| 8192 | 16.30 | 1363 | 189.2 | 99.7 | 82 |
| 12288 | 17.19 | 1312 | 188.9 | 100.0 | 81 |
| 16384 | 17.19 | 1312 | 189.7 | 99.9 | 79 |

The GPU's reported cap was 190 W. Individual sampled power readings sometimes exceeded it, consistent with the readings and the cap not being identical instantaneous measurements; the exact internal averaging and control behavior were not measured. GPU busy is activity, not a measurement of arithmetic-unit occupancy or instruction efficiency.

At 6144 and 8192, throughput rose from 9.91 to 16.30 TFLOP/s (about 65%) while mean clock rose only about 4% and mean power was similar. The size and/or the algorithm selected by the backend therefore materially changes efficiency. We did not trace which rocBLAS kernel was selected, so the precise cause remains unknown. The smaller 512 case reached 4.53 TFLOP/s even near 1672 MHz, again showing that frequency and reported busy percentage do not by themselves predict throughput.

The 2048–16384 cases averaged near the 190 W cap while running well below 1700 MHz. That pattern is consistent with power management limiting sustained clock; the clock limiting reason was not directly captured, and thermal or other controls cannot be fully excluded. In the separate 12288 completion run the mean was 1323 MHz and 189.9 W at 69–74 °C junction, showing that a below-1700 clock and near-cap power also occurred well before the 85 °C experiment stop threshold.

## Method and limitations

PyTorch FP16 `torch.mm` multiplied random square matrices using a preallocated output. Each size had approximately 1.5 seconds warmup and 7 seconds measurement, repeated sequential multiplies, and synchronization at each batch boundary. Throughput is `2*N^3*count/elapsed`, includes Python launch and synchronization overhead, and is not an end-to-end stereo speed. Output was checked only for finite values in a small slice, not for full numerical correctness. Memory and GPU settings stayed unchanged.

The first ascending run reached the preselected conservative 85 °C junction stop during 8192, which completed only 5.75 seconds; the run stopped normally. The 12288 and 16384 tests were subsequently completed, followed by a full reverse sweep, with a cooldown below 50 °C between tests. The reverse-pass table uses the second run consistently. Sampling was approximately every 0.5 seconds, so short transient peaks could be missed; individual power values and busy readings are telemetry snapshots. The two passes used different thermal histories and the individual runs are short.

Initial and follow-up raw records:

- [Initial results](mi50-fp16-sweep-results.json) and [initial telemetry](mi50-fp16-sweep-telemetry.csv).
- [Follow-up results](mi50-fp16-sweep-followup-results.json) and [follow-up telemetry](mi50-fp16-sweep-followup-telemetry.csv).

After testing, ROCm showed automatic performance mode, the 190 W maximum, no active KFD process, and approximately 20 W idle. The repository working tree was clean.
