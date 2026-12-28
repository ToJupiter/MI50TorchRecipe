# GNOME on the protected MI50 boot

> **Historical procedure and evidence for one board.** Read the [final outcome and porting checklist](../RECOVERY.md) first. Boot images are private. The example addresses, boot files and identity checks require local review.

**First trial on Ubuntu 24.04, kernel 6.8.0-146-generic.** Keep the working 146 console entry and the stock recovery entry intact. Start GNOME after the existing verification succeeds. This change lasts until reboot.

## Successful follow-up

The [tty3 launch](start-example.txt) and [post-login check](check-example.txt) succeeded on the next protected desktop trial. The earlier stop below explains why the launcher preserves console input.

## What happened on the 22:48 protected boot

The kernel confirmed the 64 MiB exclusion and active memory ECC. The GDM journal had no startup attempt. The first command, `check`, expected an existing GNOME login. The recording then showed `start` from a session launched on tty1, with a pseudo-terminal inside the session. The helper stopped before the 60-second guard or desktop launch. The offline unit tests exercise simulated services only.

**Use the real tty3 login for the first command.** Type `tty` by itself. If you see `/dev/tty1`, press Ctrl+Alt+F3 and log in there. If you see `/dev/pts/…` in a session recorded with [script](https://man7.org/linux/man-pages/man1/script.1.html), leave the recorder with `exit` and check again. Starting the recorder on tty3 would also hide the real terminal. The new [gnome launcher](gnome) logs output itself, keeps the keyboard connected to the console and checks the local file hashes. No need to activate a Python environment or run the unit tests.

## Why the protected boot is text-only

The [protected entry](../MI50-stereo-retest/boot.py) loads the patched initrd and passes the quarantine address. Separately it specifies `systemd.unit=multi-user.target` so the trial starts without a desktop. The [Ubuntu systemd manual](https://manpages.ubuntu.com/manpages/noble/man7/systemd.special.7.html) describes the boot override and graphical login target. The installed default already points to `graphical.target`. Leave it alone.

The local machine uses GDM and GNOME Wayland. The HDMI and DisplayPort screens were both active on the integrated AMD GPU at `0000:0c:00.0`. GNOME selected it as primary. No screen was connected to the MI50 at `0000:03:00.0`. The protected boot journal also showed initialization of the iGPU and its framebuffer. GNOME creates renderers for both GPUs on the normal boot, so sharing the driver still carries some risk.

## Before rebooting

- Save work, keep a second login or recovery path available and review [recovery](../MI50-MOP/MI50-MOP.md#6-recover-or-end-the-trial). Keep both displays on the motherboard. Confirm the blower is physically working. The optional `mi50-fan.service` was disabled at inspection. That alone says nothing about actual airflow. Leave the existing cooling configuration alone.
- Keep auto-starting compute jobs, GPU notebooks and GPU containers stopped. The graphical target can bring back ordinary services including Jupyter and code-server. Do not request the discrete GPU for desktop applications.
- Keep the 190 W limit, automatic clocks, sleep protections and both hard-DPM masks. Avoid suspend. No stress test, GPU reset, module reload, package change or bootloader edit is part of this procedure.
- Read [gnome](gnome) and [desktop.py](desktop.py). Use the original directory layout. The helper checks its two sibling kits. Run Python as your normal user. The existing guard and post-login inspection can prompt for sudo to read image/menu hashes, file metadata, the EEPROM table and VRAM allocator state.

## 1. Start the desktop for this boot

1. Reboot normally when ready. Select **MI50 protected - stereo validation (146 console)** in GRUB without edits. Ordinary 146 has no quarantine.
2. At the text login, press **Ctrl+Alt+F3** and log in as your normal user. GDM takes over tty1. The helper accepts local tty3 through tty6.
3. Type `tty` and press Enter. Look for `/dev/tty3`. Run the next block directly at that prompt. Skip the `cd` if already in the MI50-gnome folder.

```bash
cd "${MI50_LAB:?Set MI50_LAB to the case directory}/MI50-gnome" &&
./gnome start
```

The launcher prints the private log filename in the current folder. It records command output only. The helper calls the original `guard.py check`, including the 60-second idle check. It verifies the GPU identities, cabling, power and reservations before requesting `sudo systemctl start graphical.target`. This is the only request to change system state. [Starting a target](https://manpages.ubuntu.com/manpages/noble/man1/systemctl.1.html) brings up its dependencies. The helper never isolates a target, replaces the default, or rewrites the GRUB menu.

Expect a normal GDM login. If the console reports a successful start and remains visible, try **Ctrl+Alt+F1** for GDM. Choose your usual Ubuntu Wayland session. After login, return to tty3 and log out of the text shell with `exit` so it is not left unlocked. Return to your graphical session, typically **Ctrl+Alt+F2**. If any check fails, follow the recovery section.

## 2. Confirm the protected GNOME session

Before opening compute applications, run this in a terminal inside GNOME.

```bash
cd "${MI50_LAB:?Set MI50_LAB to the case directory}/MI50-gnome" &&
./gnome check
```

Expect **Desktop check passed**. It checks the selected GNOME GPU using this user's boot journal, visible display routing, driver build, boot arguments, sleep and clock protections, image and menu, live allocator and saved records. It checks ten seconds of telemetry for changes in the four reserved pages, errors, policy, temperature, heavy MI50 activity and compute clients. A missing GNOME log or unsupported session is inconclusive. Keep the MI50 idle until reviewed.

Try normal window movement, monitors and everyday applications, save your work and repeat the same check. Keep sleep disabled. This inspection ends when the command exits. It cannot continuously protect a session or prevent a hardware reset.

**Keep the stereo guard separate.** The original verifier requires an inactive graphical target. Running `guard.py check` or `guard.py run` once GNOME is up will stop on that condition. The new helper produces no benchmark receipt and does not enable unattended compute. Use a fresh protected console boot for the original supervised suite. The previous 84 °C peak leaves only 1 °C below its guard cutoff.

## Recovery and future startup

If the desktop fails or a check stops, keep compute off and save work if the system is responsive. Switch to **Ctrl+Alt+F3** or use the pretested remote login. To inspect without restarting GDM, use `systemctl is-active graphical.target display-manager.service` and `journalctl -b -u gdm.service --no-pager -n 40`. Keep the output private.

If necessary, after saving work, reboot normally via `sudo systemctl reboot`. Select **Advanced options for Ubuntu → Ubuntu, with Linux 6.8.0-146-generic** unedited to return to the stock desktop. Keep the MI50 idle there. The protected console entry also remains available for diagnosis. Do not force a GPU reset or restart GDM over an active session. If cooling fails, shut down normally.

For everyday use, the next design after a successful trial would automate the pre-login verification in a root-owned system service, gated to a separate protected desktop boot. It should leave a usable text console on verification failure and preserve the existing recovery choices. Never run user-writable Python files as root at boot. No automatic startup or preference change was installed.

## Verification performed

Twelve offline tests with mocked service calls passed, including guard failure, stock-driver rejection, bad telemetry, an unexpected display and wrong primary GPU. The current stock desktop passed the display routing check and the protected inspection correctly refused it. The actual transition from the protected console to GDM has not been tested. To repeat the offline tests here, run `python3 -IB test_desktop.py`.
