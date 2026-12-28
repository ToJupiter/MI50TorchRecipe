# Recovering a Vega20 workstation after four HBM errors

**28 December 2026 · Protected GNOME login confirmed.** One 16 GiB MI50 with Radeon Pro VII firmware completed a guarded LAS2-S suite on a protected console boot. On a later protected boot, the same driver brought up GNOME Wayland on the integrated GPU. Both trials retained a 190 W cap and automatic clocks. The memory fault itself remains unresolved. Keep scientific outputs provisional and check them independently.

## What actually passed

| Stage | Observation | Evidence |
|---|---|---|
| Original failure | Reported poison consumption, SIGBUS, automatic reset and a fourth retired page. The job lasted 20.87 s including initialization and recovery. | [Incident](mi50-ecc-guarded-test-report.md) · [kernel excerpts](mi50-ecc-guard-kernel.jsonl) |
| Ordinary reboot | Firmware retained four records. The live driver exposed zero reserved pages. Fresh ECC counters were zero. | [Stock observation](mi50-postboot-state.json) · [investigation](MI50-SALVAGE-PLAN.md) |
| Offline repair tests | Stock replay restored 0/4 records. The new path restored 4/4. The simulated allocator rejected all 16,384 pages inside the range and completed 30,000 requests without overlap. | [Replay analysis](MI50-trial-review/MI50-TRIAL-VERDICT.md) |
| Protected console | Boot marker, four exact reserved pages, original power policy and unchanged EEPROM confirmed. The live allocator held the range before and after inference. | [Idle check](MI50-MOP/trial_verify.log) · [guard log](MI50-stereo-retest/recorded/guard_run.log) |
| Supervised inference | No new monitored errors, reset or low-clock latch across 1,571 samples. FP32 averaged 40.45 FPS over 120 s on one resident pair. | [Stereo analysis](MI50-stereo-audit/MI50-STEREO-VERDICT.md) · [all modes](MI50-stereo-retest/recorded/comparison.md) |
| Protected desktop | At 16:26 UTC the launcher passed its console checks and started GDM. The 16:27 UTC check verified the allocator and EEPROM again inside GNOME. Both HDMI and DP were on the iGPU. | [Console output](MI50-gnome/start-example.txt) · [GNOME output](MI50-gnome/check-example.txt) |

An independent live check after login found the candidate module and build ID, active GDM and graphical target, iGPU selected as primary, the exclusion commit in the current journal, four reserved PFNs, clean counters and matching power policy. The earlier stock snapshot in the stereo report describes the time **between** trials. No prolonged stereo workload ran inside GNOME as part of this validation.

## Reproduce the analysis first

From the repository root with Python 3.11 or later on Linux, these commands operate on saved evidence and test doubles. They do not start services or request root.

```bash
export MI50_LAB="$PWD/benchmarks/mi50_hbm_channel_error_investigation"
cd "$MI50_LAB" &&
python3 -IB verify_case.py &&
python3 -IB mi50-page-audit.py --offline --table mi50-eeprom.txt &&
python3 -IB MI50-MOP/test-trial.py &&
python3 -IB MI50-stereo-retest/test.py &&
python3 -IB MI50-gnome/test_desktop.py &&
python3 -IB mi50-test-service-check.py
```

The [portable verifier](verify_case.py) checks data hashes, reconstructs each printed EEPROM table, checks the saved allocator confirmations, validates telemetry and compares 162 mode/scene measurements to the older GPU results. It verifies recorded evidence. It has no access to the original HBM contents. The exact GRUB test skips on a different host. With matching AMD source and compiler installed, repeat the three CPU simulations below. See [build dependencies and verification](MI50-MOP/BUILD.md).

```bash
python3 -IB MI50-MOP/mi50-ras-replay.py &&
python3 -IB MI50-MOP/mi50-range-replay.py &&
python3 -IB MI50-trial-review/allocator-check.py
```

## Why the changes helped

The original fault occurred near a trained 1×1 convolution expanding 80 to 160 channels at 48×156. The last synchronized loop also checked finite values. A log boundary cannot identify the faulting instruction or the backing physical buffer. Similar temperatures and power during the successful replay weaken the overheating hypothesis for that failure. Other stress tests can use different addresses.

The [first patch](MI50-MOP/mi50-vega20-ras-restore.patch) handles the version 1 EEPROM path for UMC 6.1.1 with one page per record and no address-conversion callback. It strips partition tags in the decoded RAM copy and invokes the existing locked restore routine. This branch can affect **every matching device** on the driver. It does not depend on the custom PCI option.

The [second patch](MI50-MOP/mi50-experimental-range.patch) reserves a board-specific VRAM interval after buffer-object initialization and before GART setup. It checks both edges and the exact drop in free allocator space. A wrong PCI address can skip the branch entirely. Two unsuccessful trials exposed this hazard. A matching device with incompatible geometry or incomplete reservation can instead fail probe.

The four known pages are inside the larger reservation. Both mechanisms were present together on hardware, so the live result cannot attribute success to either one alone. The reservation consumes 64 MiB once, about 0.39% of 16,368 MiB. Allow headroom since compute memory estimates may omit this custom reservation. The patch leaves channel 20 active. [Channel analysis](MI50-CHANNEL-20.md) and [VBIOS inspection](MI50-VBIOS-OFFLINE.md) explain why no channel mask or firmware write was used.

## Porting decisions

1. **Identify the failure.** Save your own stock journal, per-device RAS status, power baseline and decoded table privately. Check the PCI identity behind each DRM node. Compare the EEPROM with the live list across a normal boot when safe. A clean error count alone cannot prove reservation. If all known pages are already protected, the missing-restore rationale needs reevaluation.
2. **Establish local assumptions.** Follow the [parameter register](PARAMETERS.md). Do not reuse our page list, interval, PCI address, binary hashes or boot selection. Different defects can occur elsewhere. A growing list, widespread errors, an unsupported table, or unexplained wrong results should lead to service or replacement. Never clear EEPROM evidence to pass a check.
3. **Prove the code offline.** Use a private copy of matching sources. Verify record decoding and placement, negative controls, patch context, symbol versions, module identity, signing policy and the pristine fallback. The public tree contains source and fixtures only. No boot image, module, memory dump or model weights are supplied. Keep existing security policies intact.
4. **Test one recoverable boot.** Review the [historical maintenance procedure](MI50-MOP/MI50-MOP.md) and [console checklist](MI50-MOP/CONSOLE.md). Use an independent recovery route. Require the loaded build ID, per-device commit marker, exact allocator interval, saved page identities, ECC and original power policy. Never infer activation from the kernel release alone.
5. **Validate compute separately.** Follow the [guarded console procedure](MI50-stereo-retest/README.md) with a trusted reference. Use the [measurements](MI50-stereo-audit/evidence.json) to choose tolerances for your application. The hottest reading reached 84 °C against an 85 °C guard. Improve thermal margin before extending duration.
6. **Bring up the desktop only after verification.** See [GNOME procedure](MI50-gnome/README.md). The protected entry deliberately boots to text. Use a physical tty3 session and the included logger. Run the post-login check inside GNOME. The launcher starts the graphical target for this boot only. A console default still boots to text. No service automatically starts GNOME or certifies later GPU jobs.

## Stop conditions and recovery

A new corrected, deferred or uncorrectable error, poison event, missing page, lost monitor, reset, unexpected clock behavior, overheating or unexplained numerical change ends the trial. A hardware reset can precede software detection. Preserve the evidence, stop compute and save work if responsive. If cooling fails, shut down normally. Use the [recovery procedure](MI50-MOP/MI50-MOP.md#6-recover-or-end-the-trial) with your own known-good unmodified entry. Stock recovery on this machine loses the exclusion. Keep the card idle there.

The older [boost recovery guide](../../BOOST_RECOVERY.md) addresses another failure mode. Do not use boost forcing, PowerPlay reuploads, suspend, a GPU reset or hot module replacement as a test of these changes. The iGPU shares AMDGPU, so both screens can be lost during a fault.
