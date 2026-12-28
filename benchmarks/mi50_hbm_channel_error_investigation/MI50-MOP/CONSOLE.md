# MI50 • one-boot console checklist

> **Historical procedure and evidence for one board.** Read the [final outcome and porting checklist](../RECOVERY.md) first. Boot images are private. The example addresses, boot files and identity checks require local review.

Keep this on paper or another device. Follow [the full procedure](MI50-MOP.md) with a tested recovery path. For the existing staged image, run `ready` again before rebooting. Do not repeat `stage`. No work on the MI50.

**Exit at any time.** Esc cancels GRUB edits. If Linux responds, run `sudo systemctl reboot`. Choose **Advanced options for Ubuntu → Ubuntu, with Linux 6.8.0-146-generic** and press **Enter without edits**. Avoid 149 and the top entry. Black display → Ctrl+Alt+F3 or tested SSH. If unresponsive, use controlled local recovery. No hard resets, sleep or driver reload.

## Trial entry

**Check the punctuation before booting.** Read the target aloud as `0000` colon `03` colon `00` dot `0`. Both prior attempts used a period after `03` and skipped the range.

1. At GRUB choose **Advanced options for Ubuntu**, highlight normal **Ubuntu, with Linux 6.8.0-146-generic**, then press **e**.
2. On the `linux` line keep the 146 kernel, original root, `ro`, ACPI, all existing AMDGPU options and the rest of the line. Replace **only** `quiet splash` with these four arguments on one line.

```text
amdgpu.mi50_quarantine_bdf=0000:03:00.0 systemd.unit=multi-user.target systemd.mask=mi50-hard-dpm.service systemd.mask=mi50-hard-dpm.timer
```

3. Change just the initrd path. Check the line reads

```text
initrd /boot/mi50-lab146/trial.img
```

4. Double-check both edits. **Ctrl+X** boots once. At the text login, use your normal account.

```bash
cd "${MI50_LAB:?Set MI50_LAB to the case directory}/MI50-MOP" &&
sha256sum -c SHA256SUMS &&
python3 -IB trial.py verify
```

Require the exact candidate, four reserved pages, committed 64 MiB range, 190 W auto, unchanged EEPROM and zero errors for 60 seconds. Any failure → end trial. A pass only confirms idle checks. Never force boost.

## Return to stock

Save the kernel log if safe. Run `sudo systemctl reboot` and select **normal 146, unedited**. After login run

```bash
cd "${MI50_LAB:?Set MI50_LAB to the case directory}/MI50-MOP" &&
sha256sum -c SHA256SUMS &&
python3 -IB trial.py stock
```

The exclusion is now off. Keep the card idle. Cleanup is optional and covered in step 6 of the full procedure.
