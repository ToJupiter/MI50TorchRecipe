# MI50 memory-error investigation and conservative diagnosis plan

## Current finding

The MI50's AMDGPU RAS interface reports **198 corrected errors, 3 uncorrected errors, and 0 deferred errors** for the UMC memory-controller block. Three 4 KiB GPU pages are marked `R` (reserved); no pages are marked pending or failed to reserve. AMDGPU says the three pages were saved to its EEPROM retirement table. The count is small in capacity terms (12 KiB), but the three uncorrected errors are important because they coincided with process termination and driver-initiated GPU recovery.

At 10:43:35, 10:44:02 and 14:11:41 local time on December 27, the kernel reported GPU poison consumption and sent SIGBUS to a Python process. On each occasion the kernel logged one newly saved bad page, automatically initiated a BACO reset, and reported recovery. These are the same two crashes noted as unexplained in the earlier benchmark report plus the later convolution-benchmark crash. Searching the retained kernel journals found these events, but a lack of older matching records does not establish that no older errors occurred. The origin and period of accumulation of the 198 corrected errors are unknown.

This is real driver-reported error and recovery behavior. It does **not** establish that an HBM stack is permanently defective, establish which hardware component is responsible, or rule out an interaction involving the board, power delivery, thermal conditions, driver, firmware, or reporting. Last time's telemetry was checkpointed before the final crash and cannot establish the temperature at the moment of failure.

In a 60-second idle observation (13 samples, five seconds apart), the counts remained at 198 corrected, 3 uncorrected, and 3 reserved pages; no pending or failed reservations appeared. GPU busy was 0% in every sample, and sampled junction and memory temperatures were 33–34 °C. This does not test memory under load.

Immediately after the latest event, and again during this investigation, the GPU reported a 190 W cap and `auto` DPM. Its live PowerPlay table matched the saved reference hash. The card was idle and had no KFD processes when checked. After the second automatic reset the earlier tests reached approximately 1,700 MHz; **boost after the third reset has not been tested**. An approximately 859 MHz idle clock is normal and is not evidence of a latch.

`amdgpu.runpm=0` is present on the current kernel command line and the system's sleep, suspend, hibernate and hybrid-sleep targets are masked. We did not change these settings. The repository's recovery notes describe failures after suspend and resets; that history is why further tests and restarts need care.

## What poison and sudo mean

Poison marks data the system cannot safely use; it is a containment mechanism, not a configuration switch that root can simply turn off to repair memory. The active UMC ECC and three reserved pages are already part of the protection. The [Linux AMDGPU RAS documentation](https://docs.kernel.org/gpu/amdgpu/ras.html) defines reserved/pending/failed page status and describes automatic recovery after an uncorrectable error. [AMD's RAS metrics documentation](https://rocm.github.io/omnistat/metrics.html) distinguishes corrected and uncorrected errors.

Root access cannot guarantee prevention of future uncorrectable errors, repair HBM cells or make a workload reliable. Disabling ECC/RAS, clearing the retirement EEPROM, injecting errors, changing retirement thresholds, forcing a reset method, changing the PowerPlay table, or reflashing firmware would either weaken protection or add risk without establishing a fix. None is recommended as the next step.

The interactive account belongs to the sudo group, but the current execution environment sets `NoNewPrivs: 1`; `sudo -n true` explicitly reports that sudo cannot become root. A password or sudoers change cannot override that inherited restriction in this process. The available approved GPU-device access was enough for all the read-only checks in this investigation; **root access is not currently needed**. If a later, specific operation genuinely needs root, the user can run a separately reviewed command in a normal host terminal, or use a supported execution environment that explicitly provides root privileges. That would be a separate decision; a root shell, password, persistent passwordless sudo, or a device-permission change is not needed for this baseline.

## Lowest-risk next steps

1. **Preserve the evidence and the protections.** Keep the present ECC, RAS, page list, driver, clocks, power cap and table as they are. Back up important application inputs and outputs through normal file-management methods. Do not use the GPU for irreplaceable work or unattended operation while uncorrectable errors recur.
2. **Observe at idle.** The read-only monitor alongside this report samples the counters, page status, busy percentage, package power, temperatures and performance level without launching a GPU workload. Compare values within the same boot and preserve timestamps; counters may have different lifetimes across a driver reload or reboot, and the EEPROM page list is a separate persistent record. A quiet idle baseline cannot establish load stability.
3. **Inspect externally first.** Without moving or opening a powered machine, check that existing fans/air paths are unobstructed and look for obvious damage or loose external connections. The reported idle temperatures alone do not prove cooling under load. More invasive connector checks or moving the card require an orderly shutdown, AC disconnect and a qualified person; that power cycle itself can affect boost and is not risk-free on this machine. Do not disassemble the GPU package or attempt HBM rework as an initial diagnostic.
4. **Isolate one factor at a time only if continued testing is worth the risk.** A known-good host/power setup or independently validated driver/firmware stack can help distinguish system and card causes, but swapping hardware, rebooting or changing drivers has real disruption and latch risk. Save the ECC/page baseline and recovery documentation first. If the problem follows the card across a controlled comparison, that supports a card-side problem; if it does not, investigate the original system and software path. Neither outcome alone identifies a failed HBM stack. Professional board-level diagnosis, repair, or replacement may ultimately be needed for dependable operation.
5. **Any later workload test must be deliberately bounded.** First record counters and GPU state, use one small known-input inference and check the result and RAS status, and stop after a new uncorrectable error, new retired page, SIGBUS or reset. An increasing corrected-error count also warrants pausing for investigation. A polling monitor is retrospective: a fault may happen and the kernel may reset the GPU before software can stop it. No load test can promise zero chance of another bad page or the 859 MHz latch. Only after the fault stops recurring should longer accuracy and reliability runs be considered.

No hardware, firmware, driver, sysfs value, power limit or GPU workload was changed or initiated during this investigation. The earlier driver-initiated resets and EEPROM retirements did change GPU runtime/retirement state as documented above.

## Monitoring

A reviewed read-only sampler is included as mi50-ras-readonly.py (not included in this collection). In a normal terminal in the directory containing the script, run:

```bash
python3 mi50-ras-readonly.py --samples 13 --interval 5
```

It reads the GPU currently at PCI BDF `0000:03:00.0`, prints CSV to the terminal, and starts no GPU work. Confirm the BDF if cards or slots change. If permissions are denied in a normal host terminal, the same reviewed script can be run with `sudo python3 ...`; the command itself still performs only reads. Do not send a password through chat. [The one-minute idle observation](mi50-ras-idle-observation.csv) is provided as a baseline, not a workload-stability test.

The [previous stereo report](mi50-stereo-speed-accuracy-report.md) contains measured inference speed/accuracy and the original fault disclosure. The `sramecc-` code-object launch failure described in [this community project](https://github.com/Intermountainh8ter/rocm-gfx906-sramecc-fix) is a different symptom and architecture-feature variant from the kernel-reported poison and UMC errors here; it is not evidence for a fix to this card's problem.
