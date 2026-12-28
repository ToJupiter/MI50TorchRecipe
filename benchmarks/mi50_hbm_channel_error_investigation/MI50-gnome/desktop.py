"""Start GNOME on the verified console for this boot, or inspect it after login.
Run as a normal user. No GRUB edits, GPU writes, benchmarks, installs or reboots.
"""
import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import time

OUT = Path(__file__).resolve().parents[1]
KIT = OUT / "MI50-stereo-retest"
IGPU = Path("/sys/bus/pci/devices/0000:0c:00.0")
DRM = Path("/sys/class/drm")
CTL = "/usr/bin/systemctl"
PRECHECK = ["/usr/bin/python3", "-IB", str(KIT / "guard.py"), "check"]
START = ["/usr/bin/sudo", "--", CTL, "start", "graphical.target"]


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def verify_kits():
    for folder, expected in (
        (KIT, "fb62eda164be8f5142142dc278eef3310f42e0b5c57732a5826a63f00e1c3182"),
        (OUT / "MI50-MOP", "00849e7ef4817519ff04fb260b01e53e47a040f6b63b8ace3bfe9512c8a2cfde"),
    ):
        manifest = (folder / "SHA256SUMS").read_bytes()
        require(hashlib.sha256(manifest).hexdigest() == expected, "Kit manifest changed")
        for line in manifest.decode().splitlines():
            digest, name = line.split("  ", 1)
            with (folder / name).open("rb") as f:
                require(hashlib.file_digest(f, "sha256").hexdigest() == digest,
                        "Kit file changed. Review " + name)


verify_kits()
sys.path.insert(0, str(KIT))
import guard as g

t = g.T
read = g.READ


def card(dev):
    (node,) = [p for p in (dev / "drm").glob("card*") if re.fullmatch(r"card\d+", p.name)]
    require((DRM / node.name / "device").resolve() == dev.resolve(), "DRM mapping changed")
    return node.name


def connectors(name, require_enabled):
    return sorted(p.name for p in DRM.glob(name + "-*")
                  if read(p / "status") == "connected"
                  and (not require_enabled or read(p / "enabled") == "enabled"))


def primary(log, name):
    hits = re.findall(r"/dev/dri/(card\d+) selected as primary", log)
    require(hits and hits[-1] == name, "Cannot confirm that GNOME selected the iGPU")


def display(after_login):
    require(read(IGPU / "vendor") == "0x1002" and read(IGPU / "device") == "0x1638"
            and read(IGPU / "boot_vga") == "1" and read(g.DEV / "boot_vga") == "0",
            "Expected the integrated AMD GPU as boot VGA")
    ig, mi = card(IGPU), card(g.DEV)
    outputs = connectors(ig, after_login)
    require(outputs and not connectors(mi, False), "Check monitor cabling. Use iGPU outputs only")
    if after_login:
        require(os.getenv("XDG_SESSION_TYPE") == "wayland" and
                "GNOME" in os.getenv("XDG_CURRENT_DESKTOP", "").upper(),
                "Use a terminal inside your normal GNOME Wayland login")
        log = t["get"]("/usr/bin/journalctl", "-q", "-b", "--no-pager", "-o", "cat",
                       "_COMM=gnome-shell", "_UID=" + str(os.getuid()))
        primary(log, ig)
    print("iGPU", ig, *outputs, "| MI50", mi, "no connected display", flush=True)


def protected():
    require(os.geteuid() != 0, "Run Python as your normal user")
    require(os.uname().release == t["K"] and
            read(t["FLAGS"].parent / "srcversion") == t["CANDIDATE"],
            "Protected AMDGPU 146 is absent. Select 'MI50 protected - stereo validation "
            "(146 console)' at the next boot. Ordinary 146 has no exclusion.")
    t["module_identity"](True)
    t["check_trial_parameters"](read(Path("/proc/cmdline")).split())


def target(active, *, before_check=False):
    state = "active" if active else "inactive"

    def query(unit, prop):
        return t["get"](CTL, "show", unit, "-p", prop, "--value")

    require(query("display-manager.service", "Id") == "gdm.service", "Expected GDM")
    units = ("display-manager.service", "graphical.target")
    for unit in units:
        require(query(unit, "LoadState") == "loaded", f"Cannot load {unit}")
    states = {unit: query(unit, "ActiveState") for unit in units}
    if before_check and set(states.values()) == {"inactive"}:
        raise ValueError("GNOME is off. 'check' is for after graphical login. "
                         "For the first start, press Ctrl+Alt+F3, log in and run "
                         "./gnome start directly on tty3 without the script recorder.")
    for unit, actual in states.items():
        require(actual == state, f"{unit} is {actual}, expected {state}. "
                "Inspect the GDM journal before continuing.")


def console():
    device = os.ttyname(0) if os.isatty(0) else "no terminal"
    require(re.fullmatch(r"/dev/tty[3-6]", device),
            f"Found {device}. Press Ctrl+Alt+F3 and log in locally. "
            "Run tty and look for /dev/tty3. GDM takes over tty1. "
            "Run ./gnome start directly. Do not use script, SSH, screen or tmux.")
    target(False)
    display(False)


def start():
    protected()
    console()
    print("Console ready. Checking MI50 protection, including 60 seconds at idle.", flush=True)
    subprocess.run(PRECHECK, check=True)
    protected()
    console()
    sample = g.sample()
    g.validate(sample)
    require(sample["gpu_busy_percent"] == 0 and
            max(sample["junction_c"], sample["memory_c"]) < 80,
            "MI50 no longer idle or above the idle thermal limit")
    print("Starting the normal graphical target for this boot only.", flush=True)
    subprocess.run(START, check=True)
    target(True)
    print("GDM started. Log in to GNOME, then run ./gnome check in this folder.")


def observe(seconds=10):
    end = time.monotonic() + seconds
    while True:
        require(not any(Path("/sys/class/kfd/kfd/proc").iterdir()),
                "Compute client present during the desktop check")
        sample = g.sample()
        g.validate(sample)
        require(max(sample["junction_c"], sample["memory_c"]) < 80,
                "Outside the idle thermal limits")
        require(sample["gpu_busy_percent"] < 90, "Unexpected heavy MI50 load")
        if time.monotonic() >= end:
            return
        time.sleep(0.5)


def check():
    # The original trial verifier deliberately requires an inactive desktop.
    # This separate inspection never issues a suite or boot-promotion receipt.
    protected()
    target(True, before_check=True)
    display(True)
    g.integrity()
    t["recovery"]()
    t["protections"]()
    g.check_topology()
    g.menu_ok(g.generate(g.CFG.read_text()))
    g.verify_image()
    t["check_journal"](True)
    t["read_table"]()
    g.allocator()
    observe()
    protected()
    target(True)
    display(True)
    t["check_journal"](True)
    print("Desktop check passed. GNOME on iGPU, MI50 4 pages and 64 MiB reserved, "
          "190 W auto. Snapshot only. No ongoing monitor or workload approval.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["start", "check"])
    args = parser.parse_args()
    try:
        (start if args.action == "start" else check)()
    except (Exception, KeyboardInterrupt) as exc:
        sys.exit("STOP. Keep the MI50 idle. " + str(exc))
