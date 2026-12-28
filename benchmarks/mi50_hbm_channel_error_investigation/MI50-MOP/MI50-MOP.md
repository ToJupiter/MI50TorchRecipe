# MI50 maintenance procedure • four saved pages and a 64 MiB VRAM exclusion

> **Historical procedure and evidence for one board.** Read the [final outcome and porting checklist](../RECOVERY.md) first. Boot images are private. The example addresses, boot files and identity checks require local review.

**One trial boot on this host only · 27 December 2026 UTC · Ubuntu 24.04 · 6.8.0-146-generic · AMD DKMS 6.14.14-2226257.24.04**

**Decision.** Proceed only to a supervised, idle maintenance boot if the checks below pass and you can recover the machine locally. Allow about 15–30 minutes plus recovery time. The image was built and checked offline. Two trial boots on 27 December reached multi-user mode with a mistyped PCI address. The 64 MiB exclusion was skipped on both boots. Full trial verification remains outstanding. No driver, boot entry, firmware, power or clock setting has been changed by preparing this kit.

**Rollback from the trial.** If the OS is responsive, run `sudo systemctl reboot` and select **Advanced options for Ubuntu → Ubuntu, with Linux 6.8.0-146-generic** with **no edits**. Do not select the top Ubuntu entry. On this host it currently points to 149, which lacks an initrd. See [recovery](#6-recover-or-end-the-trial) for a blank display, hang or staging error.

## Returning after the two parameter errors

The two journal entries contain a period after `03`. The PCI address must read **`0000:03:00.0`** with two colons and one dot. The other three trial arguments were present. No exclusion confirmation appeared on either boot. The previous generic error occurred after the running module identity check and before the live page checks. The four page reservations were not verified.

The stock boot and 190 W policy were checked again on 28 December. The stock reservation list was empty. Keep the card idle. With the previously staged image still in place, review recovery in steps 1–2 and **skip the initial `check` and `stage` actions**. Those expect an empty staging location. Run this from a normal terminal.

```bash
cd "${MI50_LAB:?Set MI50_LAB to the case directory}/MI50-MOP" &&
sha256sum -c SHA256SUMS &&
python3 -IB trial.py ready
```

If this succeeds and recovery is available, use the reboot at the end of step 3 and both edits in step 4. Compare the printed PCI address character by character before Ctrl+X. Otherwise stop on stock. Keep the existing boot image. Only the verifier, tests and notes have changed.

## 1. Know the limits before starting

“Restore” means making AMDGPU **reserve** the four bad 4 KiB pages again. Never return those pages to service. On the last stock check, the boot log reported four EEPROM records, the live reservation list was empty, the UMC counters were zero, and the cap was 190 W with automatic DPM. The supplied EEPROM dump records four uncorrectable errors on UMC 1, channel 20. The live privileged table still needs comparison before staging.

| Change in the trial driver | Expected result |
|---|---|
| [Restore v1 records](mi50-vega20-ras-restore.patch) | On the matching UMC 6.1.1 path, use saved GPU page numbers directly. This path activates when the trial driver loads, even without the range argument. |
| [Exclude a VRAM interval](mi50-experimental-range.patch) | For the specified Vega20 PCI device only, reserve the VRAM-relative interval `[0x3d0000000, 0x3d4000000)` before GART setup. Reject incomplete reservation on the matching device. No argument or a mismatched device can skip this step. Verify the log. |

The range covers all four pages and costs **64 MiB total**, about **0.39%** of 16,368 MiB. It leaves at most 16,304 MiB before other reservations. The total capacity display may remain unchanged. The extra space around the known errors is an experimental margin. Other addresses still use channel 20. A fault elsewhere, firmware access outside the allocator, incorrect calculations, automatic GPU reset, SMU latch, kernel hang or loss of both displays remain possible. A driver rollback cannot undo lost work, a hardware fault, new EEPROM records or a latched SMU.

**Keep the MI50 idle throughout.** No PyTorch, ROCm enumeration, GPU burn, memory test, boost test or graphics session on the trial boot. No suspend, hibernate, forced GPU reset, unbind, live module reload, hard-DPM helper, PowerPlay upload, voltage/clock/cap write, EEPROM reset, manual page retirement, error injection or VBIOS flash. The driver can still react automatically to hardware faults. The existing recovery setting stays enabled.

## 2. Prepare recovery and check the baseline

1. Save work and back up irreplaceable data. Stop jobs, queued compute, containers and auto-starting GPU clients normally. Keep cooling and power stable. Do not start while kernel or driver packages are being updated.
2. Use the physical keyboard and monitor. Verify you can reach GRUB, log in at a text console and use sudo. Have a working rescue USB and a tested second way to reach the OS if video fails, such as existing SSH from another device. Both displays use the iGPU, which shares the AMDGPU module. A working iGPU alone does not ensure recovery.
3. Keep the [console checklist](CONSOLE.md) available on paper or a second device. If you cannot recover without this desktop, **stop here**.
4. In a normal host terminal as your usual account, use the prepared folder in place. Run each block separately. A nonzero exit, unexpected message, missing file, changed identity or failed check means **stop**. Never use sudo on Python. Never send anyone your password.

```bash
cd "${MI50_LAB:?Set MI50_LAB to the case directory}/MI50-MOP" &&
sha256sum -c SHA256SUMS &&
python3 -IB trial.py check
```

Expect all files to say `OK`, the stock source ID `49C10FFF38C2D15B6F1755E`, `190 W auto`, zero ECC counts, `reserved: {}` and a preflight message. **Empty is expected only for this specific starting state.** If the pages are already reserved, reassess the need for this procedure. Do not clear anything to make a check pass.

The helper checks the exact stock initrd and disk driver hashes, loaded source and build IDs, 146 kernel presence, GRUB entry/default, no pending one-shot entry, candidate hash, free space, hardware identity, power, clock levels, ECC, journal and sleep masks. It parses a temporary copy of the GRUB edit. It cannot verify what you type later. The trial module is locally built and **unsigned**. Secure Boot was already off and signature enforcement permissive here. If policy differs, stop and leave it intact. Under a permissive policy the kernel can mark an unsigned module as tainted. See [Linux module signing](https://docs.kernel.org/admin-guide/module-signing.html).

## 3. Stage a separate boot image

Read [the helper](trial.py) and the [sudo command list](#7-privileged-command-audit) before continuing. Type only the following in the same folder. A local sudo prompt is expected.

```bash
python3 -IB trial.py stage
```

The helper resolves the current DRM card by PCI address, checks the debugfs device name and compares the table to [the saved records](mi50-eeprom.txt). It requires the same four records, reconstructed size 116 bytes and checksum `0x9c`. A mismatch blocks the copy. It then repeats the stock checks, creates a fresh root-only directory, copies the image and verifies the copy. No GRUB entry is created or selected.

Expect `All four decoded EEPROM records match, including checksum.` and finally `Staged trial verified.` If staging fails or a directory already exists, **do not repeat stage or boot the trial**. See step 6. If you need to confirm a previously successful staging, use `ready` below.

Before leaving the desktop, recheck the copy and baseline. Keep the console checklist with you.

```bash
python3 -IB trial.py ready
```

Only after success and with the recovery route available, initiate a normal reboot yourself.

```bash
sudo systemctl reboot
```

## 4. Select the trial once in GRUB

1. Watch for the GRUB menu. If hidden, try Esc just after UEFI POST. If you miss it, allow the normal boot and check `trial.py stock`. Do not cut power. If you land at a command prompt or see a different menu, return to the menu or get assistance. Do not improvise boot commands.
2. Open **Advanced options for Ubuntu** and highlight **Ubuntu, with Linux 6.8.0-146-generic**. Use the normal 146 entry. Avoid recovery mode, the generic top entry, 149 and any versionless symlink.
3. Press **e**. Confirm a `linux` line beginning with `/boot/vmlinuz-6.8.0-146-generic` after the command and an `initrd` line naming `/boot/initrd.img-6.8.0-146-generic`. If they differ, press **Esc** and stop.
4. On the existing `linux` line replace **only** the words `quiet splash` with the following four space-separated arguments. Type them as a single line. Visual wrapping is fine. Do not insert a newline or quotes.

```text
amdgpu.mi50_quarantine_bdf=0000:03:00.0 systemd.unit=multi-user.target systemd.mask=mi50-hard-dpm.service systemd.mask=mi50-hard-dpm.timer
```

5. Keep the original root UUID, `ro`, `acpi_enforce_resources=lax`, `amdgpu.gpu_recovery=1`, `amdgpu.runpm=0`, `amdgpu.bapm=0`, `amdgpu.aspm=0`, `$vt_handoff` and all other existing text. On the `initrd` line change only the path. The completed line must read

```text
initrd /boot/mi50-lab146/trial.img
```

6. Read both edits back carefully, especially the colons and dot in `0000:03:00.0`. **Esc** discards edits. **Ctrl+X** boots the edited entry once. If GRUB reports an error, return to the menu and boot unedited normal 146. Never try a different kernel with this image.

This uses the [GRUB menu editor](https://www.gnu.org/software/grub/manual/grub/grub.pdf#page=72), [kernel module arguments](https://docs.kernel.org/admin-guide/kernel-parameters.html) and [systemd runtime masks](https://manpages.ubuntu.com/manpages/noble/man8/systemd-debug-generator.8.html). The masks apply to the two named DPM units for this boot only. Multi-user mode avoids launching a desktop but can still start background services.

## 5. Verify at the text console

A text login is expected. Try **Ctrl+Alt+F3** if needed. Log in as the same normal user. Do not launch the desktop. If you see a GPU reset, poison, kernel fault, abnormal temperature or fan loss, go directly to step 6.

```bash
cd "${MI50_LAB:?Set MI50_LAB to the case directory}/MI50-MOP" &&
sha256sum -c SHA256SUMS &&
python3 -IB trial.py verify
```

The helper checks the loaded module, command line, staged hash, EEPROM, power and fault evidence. It samples idle state for 60 seconds at about 1 Hz and rechecks the journal. It submits no work. Require **all** of the following and the final `PASS: reservations and exclusion confirmed at idle only.` message.

| Evidence | Required |
|---|---|
| Running module | Source ID `9E7D2B974309C4B54B500FA` and build ID `b64274d391b7515b4d52ad26550894e0c53d2ddb`. Disk `modinfo amdgpu` will still describe stock. |
| Live bad pages | Exactly `0x003d1e05`, `0x003d0a25`, `0x003d1e45`, `0x003d1e85` in any order, each size `0x00001000` and flag `R`. No pending, failed or additional pages. |
| Range | Exactly one MI50 log line containing `Experimental MI50 VRAM exclusion committed [0x3d0000000,0x3d4000000)`. Four R entries alone do not prove this. |
| Health | Memory ECC active, same four saved records, zero UMC CE/UE/DE, zero GFX errors, no poison, new retirements, resets, timeouts or kernel faults. |
| Power and cooling | Cap `190000000` µW, automatic DPM, original PowerPlay hash and available SCLK levels, idle HBM and junction below the conservative 80 °C stop point. |

The [Linux RAS interface](https://docs.kernel.org/gpu/amdgpu/ras.html) uses `R` for reserved, `P` for pending and `F` for failed. The range is an allocator reservation. It should not create 16,384 EEPROM entries. The existing `RAS records:4 exceeds 90% of threshold:0` boot notice alone establishes neither a new fault nor successful protection. Leave the threshold alone.

For a second visual check on a responsive, healthy trial boot, run

```bash
D=/sys/bus/pci/devices/0000:03:00.0
cat /sys/module/amdgpu/srcversion /sys/module/amdgpu/parameters/mi50_quarantine_bdf
cat "$D"/ras/{gpu_vram_bad_pages,umc_err_count,gfx_err_count,event_state}
cat "$D"/hwmon/hwmon*/power1_cap "$D"/power_dpm_force_performance_level "$D"/pp_dpm_sclk
sudo journalctl -k -b -o cat --no-pager | grep -Ei '0000:03:00\.0|amdgpu.*(poison|ECC|failed|reset|timeout|unknown)'
```

**859 MHz at idle is inconclusive.** The repository associates the earlier lock under load with a failed suspend. Preserve the existing sleep masks and startup parameters. Do not force boost to check it. A successful trial proves only that the expected driver and bookkeeping were observed at idle. It cannot certify memory health, permanent repair, correct scientific output or boost behavior.

## 6. Recover or end the trial

| State | Action |
|---|---|
| Preflight or staging failed, still on stock | Stay on stock. No reboot is necessary. If the table changed, preserve it. Never rewrite it from the supplied text. Inspect only files created during this attempt. |
| Still editing in GRUB | Press Esc to discard the edits. Choose unedited normal 146. |
| Boot error or unexpected graphical desktop | Leave the MI50 idle. If responsive, reboot normally to unedited 146. Never reload AMDGPU live. |
| Black display | Try Ctrl+Alt+F3 and the pretested remote login. If reachable, reboot normally. A text login without a desktop is expected. |
| Missing GPU, any check fails, new fault or suspected latch | End the trial. Do not run a workload, force a clock or retry. If the OS is responsive and cooling is sound, save the log and return to stock. If cooling fails, shut down normally with `sudo systemctl poweroff`. |
| Completely unresponsive | Use a tested out-of-band orderly shutdown if available. Forced power loss can corrupt data and aggravate the latch. If no graceful path works, seek hands-on recovery. After recovery select unedited 146. If it fails too, use the rescue USB. Do not loop through resets or flash firmware. |
| PASS | Record the evidence and finish the maintenance window with a controlled return to stock. Plan any sustained validation separately. Keep the MI50 out of research on both boots. |

On a responsive trial, optionally save a private copy of the kernel log before leaving. This uses a fresh file. Keep it local because the journal can contain machine identifiers. Skip logging if it would delay safe shutdown.

```bash
umask 077
log=$(mktemp "$HOME/mi50-trial.XXXXXXXX") &&
sudo journalctl -k -b --no-pager > "$log" &&
printf 'Kernel log saved in %s\n' "$log"
```

To roll back, run the next command and choose **Advanced options for Ubuntu → Ubuntu, with Linux 6.8.0-146-generic**. Press **Enter without editing**. The original initrd remains in place. This is also the default verified before staging.

```bash
sudo systemctl reboot
```

After login, confirm stock before cleanup. If the trial boot was the immediately preceding boot and persistent logs are available, inspect it with `sudo journalctl -k -b -1 --no-pager`.

```bash
cd "${MI50_LAB:?Set MI50_LAB to the case directory}/MI50-MOP" &&
sha256sum -c SHA256SUMS &&
python3 -IB trial.py stock
```

Require `Stock boot and power policy verified. Range exclusion is OFF.` If stock fails validation, stop and retain the evidence. Stock may again expose the four pages. **Rollback restores the old software state and removes both protections.**

Optional cleanup on verified stock, including an abandoned staging attempt, starts with inspection.

```bash
sudo ls -la -- /boot/mi50-lab146
```

Proceed only if this procedure created the directory and its only file is your staged `trial.img`. For a successful copy its SHA-256 must equal the value in [the build report](BUILD.md). Leave anything unexplained untouched. If the directory is empty from a partial stage, use only the final `rmdir`.

```bash
sudo sha256sum /boot/mi50-lab146/trial.img
```

After verifying ownership and contents, remove only the staged copy.

```bash
sudo rm -- /boot/mi50-lab146/trial.img &&
sudo rmdir -- /boot/mi50-lab146
```

No initrd rebuild, DKMS install, GRUB update, BIOS change or power command is needed. Keeping the unused image does not activate it. A permanent deployment would need separate review and validation across kernel updates.

## 7. Privileged command audit

The helper prints every elevated operation. This is an audit list, **do not repeat these manually**. It invokes `/usr/bin/sudo --` with absolute program paths and individual arguments. The card number is resolved from `0000:03:00.0` each boot. `N` was 1 at preparation. `IMAGE` denotes the absolute private source path in [BUILD.md](BUILD.md).

| When | Command following sudo |
|---|---|
| Stage, ready and verify | `/usr/bin/cat /sys/kernel/debug/dri/N/name` |
| After matching the PCI identity | `/usr/bin/cat /sys/kernel/debug/dri/N/ras/ras_eeprom_table` |
| Stage only | `/usr/bin/mkdir -m 0700 -- /boot/mi50-lab146` |
| Stage only | `/usr/bin/install -T -o root -g root -m 0600 -- IMAGE /boot/mi50-lab146/trial.img` |
| Stage only | `/usr/bin/sync -f /boot/mi50-lab146/trial.img` |
| Stage, ready and verify | `/usr/bin/sha256sum /boot/mi50-lab146/trial.img` |

The helper never runs reboot, shutdown or cleanup. You control those actions. Do not grant passwordless sudo, alter device permissions or run a root shell.
