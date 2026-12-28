# MI50 • persistent boot choice and guarded stereo validation

> **Historical procedure and evidence for one board.** Read the [final outcome and porting checklist](../RECOVERY.md) first. Boot images are private. The example addresses, boot files and identity checks require local review.

28 December 2026 • one host • 6.8.0-146-generic • 190 W • automatic clocks • LAS2-S

**Recommended next step.** Add the previously verified 146 image as a separate, persistent GRUB choice. Boot it by name and validate stereo in the text console. Keep normal 146 as the recovery default during testing. After a complete pass, you can explicitly prefer the protected console at startup.

The selectable entry survives normal reboots on this installation. It references the existing `/boot/mi50-lab146/trial.img`. Despite its filename, it contains both patches. Retain that file. This approach is pinned to kernel 146 and its matching modules and initrd. It does not install a cross-version DKMS patch or alter the running desktop driver. Treat kernel, boot configuration, firmware, signature policy or driver updates as requiring a fresh review. The menu checks for the three boot files at startup. It cannot validate the running protections in advance.

## Before you begin

The [idle run](../MI50-MOP/trial_verify.log) passed on a protected boot. Read the [review](../MI50-trial-review/MI50-TRIAL-VERDICT.md). The last stock check showed an empty page list. Keep all GPU workloads off stock. A new uncorrectable error can trigger poison, a reset, another EEPROM entry, loss of work or a clock latch before the guard reacts. The two display outputs share the AMDGPU module through the iGPU.

Save work, back up important data, confirm cooling, close compute clients, stop queued GPU work and avoid competing updates. Ensure GRUB access with a local keyboard, a usable rescue USB and a tested alternate login. Retain the existing sleep masks. No suspend, forced boost, PowerPlay edits, error injection, firmware writes, hot reload, forced GPU reset or hard kill. Never run Python with sudo. Do not use the old raw benchmark commands on this card.

**Recovery at any time** — Boot **Advanced options for Ubuntu → Ubuntu, with Linux 6.8.0-146-generic** unedited. Avoid the top Ubuntu entry and 149. The latter had no matching initrd here. If the display is blank, try Ctrl+Alt+F3 or the tested remote login and use a normal reboot. For a hang follow [the original recovery procedure](../MI50-MOP/MI50-MOP.md#6-recover-or-end-the-trial). Leave the staged image in place while this menu exists.

## 1. Install the extra entry from normal 146

Run this locally in the existing folder. The scripts depend on its sibling files, reference arrays, data and original uv environment. Have this page on a second device.

```bash
cd "${MI50_LAB:?Set MI50_LAB to the case directory}/MI50-stereo-retest" &&
sha256sum -c SHA256SUMS &&
python3 -IB boot.py preview
```

Confirm the preview shows the protected console, the 146 kernel, the staged image, and `amdgpu.mi50_quarantine_bdf=0000:03:00.0`. The UUID is hidden in the preview. The helper uses the actual local value for GRUB. Read [boot.py](boot.py) and [guard.py](guard.py) before proceeding. Use separate blocks. Stop on any failure.

```bash
python3 -IB boot.py install
```

This automatically runs the old `ready` check. Do not repeat staging. Require `INSTALLED`. If the menu already exists or the command was interrupted, use `python3 -IB boot.py status` and stop on any mismatch.

The current 146 entry and GRUB default stay intact. The helper uses the existing [GRUB custom menu hook](https://www.gnu.org/software/grub/manual/grub/grub.pdf#page=31) and runs the syntax checker. It computes the entry from the existing working stanza, checks both image hashes, preserves the four startup options and adds the same temporary DPM masks as the successful trial. It needs no GRUB regeneration. See [Ubuntu custom menu guidance](https://help.ubuntu.com/community/Grub2/CustomMenus).

With recovery available, reboot yourself.

```bash
sudo systemctl reboot
```

Select **MI50 protected - stereo validation (146 console)** on the main GRUB menu. Press Enter without editing. If it is missing, return to normal 146 and investigate. A text login is expected.

## 2. Run once on the protected boot

After login as your normal user, the following is the **supervised GPU start command**. To perform only the idle checks first, substitute `check` for `run`. The run command repeats verification on its own.

```bash
cd "${MI50_LAB:?Set MI50_LAB to the case directory}/MI50-stereo-retest" &&
sha256sum -c SHA256SUMS &&
python3 -IB guard.py run
```

Stay at the console. Allow roughly 10–20 minutes, possibly longer for cold compilation or cooling. The helper checks the module source/build IDs, PCI target, GRUB files, staged image, unchanged four EEPROM records, 60 seconds at idle, four live reserved pages and the exact allocator reservation. A missing `amdgpu_vram_mm` line stops the test. It does not imply a new HBM error.

**Press Ctrl+C once** for a graceful stop. A separate process samples about four times a second and follows the kernel journal. A stop closes the worker's heartbeat socket. Already submitted operations may complete or fail. Never retry automatically. Preserve the entire timestamped directory on a stop, and return to stock when responsive. The [Linux RAS documentation](https://docs.kernel.org/gpu/amdgpu/ras.html) describes page status and uncorrectable error recovery.

| Phase | What runs |
|---|---|
| Numerical checks | Both captured FP32 pointwise views versus independent CPU FP64 reference, then one real 384×1248 stereo pair versus CPU FP32 |
| Previous failure sequence | One bounded cycle of the six captured layers, partial 3×3 followed by pointwise expansion first, four precision/layout combinations, 2 seconds per block, finite checks and CPU comparisons |
| LAS2-S | Original checkpoint, batch 1, max disparity 192, FP32 and AMP NCHW, fused FP32 and AMP NCHW, and FP32 and AMP channels-last |
| Speed | 384×768, 384×1248 and 512×960, three warmups and five seconds per resident-input forward test, synchronized |
| Accuracy | All 27 native ETH3D training pairs per configuration, replicate padding, original masks, scene-average EPE and Bad-1, plus CPU map differences |
| Isolated layers | Six captured shapes × four modes, five warmups and 1.5 seconds each |
| Earlier stereo tests | FP16 cost-volume Conv3d, seven-pixel SAD, FP16 and FP32 TinyStereo, FP32 Adam training step |
| Soak | 120 seconds of FP32 LAS2-S at 384×1248, finite checks every 100 frames, periodic CPU comparisons and end checks |

The added monitoring, comparisons and ordering can change allocator behavior and timings. The original one-hour trigger loop is limited to one cycle here. No general GPU burn, matrix sweep or new model is included. The bounded test cannot qualify the card for continuous operation.

## 3. Read results before changing the default

Expect `PASS` and a path to `runs/<UTC timestamp>/comparison.md`. Inspect the per-mode numbers against the earlier GPU measurements, which came from a process that subsequently failed. The timestamped folder also contains `guard.json`, `worker.log`, `kernel.log`, `telemetry.csv`, and incremental `results.json`. Missing final PASS or an incomplete file means stop. Keep raw logs private.

The guard stops on any CE, UE, DE, poison, fatal or graphics error, page mismatch, driver/policy drift, monitored kernel fault, lost telemetry, sensor limit, failed comparison or unexpected exit. Conservative operator screens include 85 °C HBM or junction, and five seconds at ≥90% busy with ≤900 MHz. A low idle clock alone is inconclusive.

I chose provisional numerical limits to catch regressions. The FP32 layer uses absolute tolerance 0.001 and relative tolerance 0.0001 against FP64. Layer relative L2 limits are 0.001 FP32 and 0.04 AMP. Mean absolute map differences versus CPU are limited to 0.01 px FP32 and 0.25 px AMP. Absolute shifts from the historical same-mode result must stay within 0.02 px EPE and 0.20 percentage points Bad-1 per scene, and 0.005 px and 0.05 points on average. These checks do not establish bitwise equality or research suitability. Investigate a difference before attributing it to HBM.

## 4. Optional default, only after reviewing a full pass

The entry is already persistent. Skip this step to keep your usual startup. To prefer **text console** on future boots, use this on the same protected boot after a full pass.

```bash
python3 -IB boot.py make-default
```

It requires a successful same-boot receipt, repeats idle verification and creates a preference directory. GRUB skips the preference for a one-shot override or a reported failed boot. Do not rely on automatic recovery. On the next boot check which entry is highlighted. Every protected boot still needs verification before work. The menu never starts GPU work automatically.

## 5. Roll back

To remove only the preference, run from the kit directory on a responsive system.

```bash
python3 -IB boot.py stock-default
```

Use `sudo systemctl reboot`, choose normal unedited 146 and confirm stock. For complete menu removal, run the next block on stock only.

```bash
python3 -IB ../MI50-MOP/trial.py stock &&
python3 -IB boot.py remove-menu
```

This removes only the matching custom menu. Stock no longer protects the pages. Keep the card idle. The image is retained. If the kit is unavailable, selecting normal 146 manually is still possible. The preference directory can also be removed with `sudo rmdir -- /boot/mi50-lab146/prefer-guarded-console` if created by this procedure. Never delete an unknown custom menu.

### Privileges and checks performed here

The helper prints each sudo request. Reads cover debugfs device identity, the EEPROM table, allocator metadata, permissions, directory listing and file hashes. Installation uses a root-only temporary file, writes the generated menu with `tee`, verifies the digest, uses a non-replacing hard link to `/boot/grub/custom.cfg`, syncs and removes the temporary name. The optional default creates one empty root-only directory. No sudoers changes or permanent write access to GPU interfaces are required.

The new [CPU reference](cpu-reference.json) averaged 0.322021 px EPE and 3.3437% Bad-1 over 27 scenes. Both FP64 pointwise comparisons were within 0.000045 absolute error. The abbreviated [CPU rehearsal](rehearsal/results.json) uses single iterations and one native scene per configuration with autocast disabled. AMP names there describe intended GPU scenarios. The local Hugging Face helper warned about missing httpcore2, but the pinned checkpoint loaded offline. No new GPU results exist until the guarded hardware run finishes.
