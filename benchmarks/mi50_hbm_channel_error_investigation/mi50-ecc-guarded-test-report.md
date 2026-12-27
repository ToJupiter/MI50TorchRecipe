# Guarded MI50 ECC reproduction: stopped after first new failure

## Result

The requested one-hour test did **not** complete. The guarded test ended after 20.87 seconds from workload process launch, including model initialization. Approximately ten seconds of isolated convolution work ran after the pretrained-model inputs were captured. The GPU driver sent SIGBUS to the Python workload, automatically performed a BACO GPU reset, and saved one additional bad page. The driver reported successful recovery. The workload exited with signal 7 (`SIGBUS`, Python return code `-7`).

Before → after:

| Signal | Before | After |
|---|---:|---:|
| UMC corrected errors | 198 | 198 |
| UMC uncorrected errors | 3 | 4 |
| UMC deferred errors | 0 | 0 |
| Reserved GPU pages | 3 | 4 |
| Pending / failed reservations | 0 / 0 | 0 / 0 |
| Reported poison-consumption events | 3 | 4 |
| Power cap | 190 W | 190 W |
| DPM mode | auto | auto |

The new page is recorded by the driver as reserved. The live PowerPlay table matched the existing saved reference after the automatic reset. No user-requested reset or power/clock/firmware/ECC setting was changed. After the reset the device was idle with no KFD processes. A reading near 857 MHz at idle does not determine whether the 859 MHz latch is present; no further workload was run after the error to check boost.

## What was running

The test loaded the real LAS2-S checkpoint and ETH3D image pair and captured the actual activations and trained weights of representative layers in a 384 × 1248, batch-one, max-disparity-192 forward pass. It then ran four two-second variants of the captured partial 3×3 convolution (FP32, mixed FP16, and each of those in NCHW or channels-last). Those completed. The log next recorded the start of the `pointwise_expand` **FP32 NCHW** 1×1 convolution: input `[1, 80, 48, 156]`, weights `[160, 80, 1, 1]`. SIGBUS followed about two seconds later, before the end-of-phase message. The phase includes synchronized convolution calls and an output-finiteness check, so the exact GPU instruction or allocation that consumed the poison is not established.

The prior benchmark also completed the four partial 3×3 modes, then crashed while progressing to the next captured layer. This is a useful reproducibility clue, not proof that the 1×1 convolution algorithm caused an HBM defect: allocation order, previously poisoned data, memory access pattern, MIOpen/PyTorch, firmware and driver are still confounded.

The last successfully sampled temperatures, roughly 0.16 seconds before the kernel's SIGBUS log, were 48°C junction and 41°C memory. The highest recorded samples in this run were 58°C junction and 41°C memory. The sensors are sampled about every 0.25 seconds, and this does not establish temperatures or electrical conditions everywhere on the board at the precise instant of the error.

## Monitoring limitation

The independent kernel-log capture recorded the SIGBUS, poison, EEPROM update and driver recovery. While the GPU was entering recovery, one telemetry read returned content the monitor could not parse. The monitor recorded `telemetry failed: ValueError(...)` and raised its stop flag; the GPU process had already received SIGBUS and could not be stopped gracefully. Thus the `stop_reason` in the machine-readable summary refers to the monitoring read failure, not proof that monitoring prevented the GPU reset. The final snapshot captured the incremented error and page counts. Polling and log monitoring cannot prevent an automatic reset that follows an ECC fault.

Raw outputs:

- [Summary](mi50-ecc-guard-summary.json)
- [Telemetry, including pre-error samples](mi50-ecc-guard-telemetry.csv)
- [Timestamped workload phases](mi50-ecc-guard-workload.log)
- GPU-related kernel messages (not included in this collection)

## What can and cannot be concluded

The new run strengthens the evidence that the same workflow can reproduce a driver-reported uncorrectable GPU memory event under the existing settings. It does **not** distinguish physical HBM failure from board/power/thermal issues, memory-address handling, or driver/firmware problems. The card's cross-flashed firmware and current stack are relevant variables, but there is no evidence here establishing either as the cause. The four reserved-page locations are driver-reported page numbers, not a proven physical chip or channel map. The three close page numbers alone do not identify a failed stack or prove a retirement bug.

There is currently no demonstrated safe software fix. ECC and page retirement should remain enabled; do not erase the retirement table, inject errors, disable RAS, force a reset, flash firmware or modify the 190 W cap in an attempt to suppress the evidence. The [Linux AMDGPU RAS documentation](https://docs.kernel.org/gpu/amdgpu/ras.html) describes why the driver reserves pages and normally recovers from uncorrectable errors with a GPU reset.

The next discriminating step is a carefully planned comparison with a known-good platform and/or independently validated driver stack, changing one variable at a time and preserving all ECC/page history. Those comparisons need downtime and may involve an automatic reset or affect the boost latch; neither a stress test nor changing software can guarantee zero risk. Professional GPU diagnostics or replacement should be considered before relying on this device for scientific results.

## Sudo and logging

The execution session has `NoNewPrivs=1`; its `sudo -n true` reports that it cannot elevate. The current approved GPU access and existing journal permissions were sufficient for this test and its logs, so sudo was not needed. A normal host terminal can run a specific pre-reviewed privileged command if one becomes necessary, but running a command there does not automatically elevate this existing session. Do not share passwords in chat. Root cannot guarantee prevention of memory ECC failures.
