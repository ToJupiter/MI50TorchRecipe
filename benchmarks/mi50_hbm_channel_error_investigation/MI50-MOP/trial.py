#!/usr/bin/env python3
"""One-boot MI50 maintenance. No automatic reboot, device writes, reset or test jobs.
Only 'stage' creates /boot files. 'verify', 'ready' and 'stage' use sudo for debugfs and hash reads.
Run from a normal local terminal, never with sudo in front of Python.
"""

import argparse
import hashlib
import os
import re
import runpy
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
A = runpy.run_path(str(HERE / "mi50-page-audit.py"))
read_sample = runpy.run_path(str(HERE / "mi50-ras-readonly.py"))["snapshot"]
BDF = "0000:03:00.0"
DEV = A["DEVICE"]
K = "6.8.0-146-generic"
STOCK = "49C10FFF38C2D15B6F1755E"
CANDIDATE = "9E7D2B974309C4B54B500FA"
BUILD_NOTE = Path("/sys/module/amdgpu/notes/.note.gnu.build-id")
STOCK_BUILD = "88ccd8b1cd4d9421a54ea38fdce886a8ebfba46d"
TEST_BUILD = "b64274d391b7515b4d52ad26550894e0c53d2ddb"
ORIG = Path("/boot/initrd.img-" + K)
DISK = Path("/usr/lib/modules") / K / "updates/dkms/amdgpu.ko.zst"
DEST = Path("/boot/mi50-lab146")
IMAGE = HERE.parent.parent / "work/boot-mop/trial.img"
IMAGE_HASH = "734ea26fd5902f5db78a10efb6300da9d3eeb879dd98ea79522ec91707151f5b"
ORIG_HASH = "70941d692f39ad56e1eef4a1be5f7d46455bf376f23b0442604c85aa42a7b016"
DISK_HASH = "284900dc188168aab73ae52093a3480bd4200e859aa69b8f4842a59d8f209cf8"
MARK = "Experimental MI50 VRAM exclusion committed [0x3d0000000,0x3d4000000)"
PARAMS = {"runpm": "0", "bapm": "0", "aspm": "0", "gpu_recovery": "1"}
EXTRA = [
    "amdgpu.mi50_quarantine_bdf=" + BDF,
    "systemd.unit=multi-user.target",
    "systemd.mask=mi50-hard-dpm.service",
    "systemd.mask=mi50-hard-dpm.timer",
]
FLAGS = Path("/sys/module/amdgpu/parameters")
BAD = re.compile(
    r"GPU reset|BACO reset|MODE[12] reset|poison|SIGBUS|sq_intr: error|wedged|"
    r"EEPROM data corruption|incorrect checksum|failed to (?:load|save).*EEPROM|"
    r"GPU fault|page fault|VM_L2_PROTECTION_FAULT|ring .*timeout|"
    r"Saved \d+ pages to EEPROM|DPM.*fail|PowerOffAsic.*fail|exclusion failed|"
    r"UNLOAD_TA.*fail|unknown parameter|failed to initialize|uncorrectable|"
    r"correctable error|RAS table recovery|page retirement.*fail|probe.*fail",
    re.I,
)


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def get(*args):
    return subprocess.run(
        args,
        check=True,
        stdout=subprocess.PIPE,
        text=True,
        errors="replace",
        timeout=15,
    ).stdout.strip()


def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def read(p):
    return p.read_text().strip()


def elevated(*command):
    print("Requesting: sudo", *map(str, command), flush=True)
    return subprocess.run(
        ["/usr/bin/sudo", "--", *command], check=True, stdout=subprocess.PIPE, text=True
    ).stdout.strip()


def module_identity(trial):
    expected, build = (CANDIDATE, TEST_BUILD) if trial else (STOCK, STOCK_BUILD)
    need(
        read(Path("/sys/module/amdgpu/srcversion")) == expected,
        "Unexpected loaded AMDGPU version",
    )
    note = BUILD_NOTE.read_bytes()
    need(
        len(note) == 36 and note[12:16] == b"GNU\0" and note[16:].hex() == build,
        "Wrong AMDGPU build ID",
    )


def recovery():
    need(os.uname().release == K, "Use only the original 146 kernel")
    need(
        digest(ORIG) == ORIG_HASH and digest(DISK) == DISK_HASH,
        "Stock module or initrd changed",
    )
    need(Path("/boot/vmlinuz-" + K).stat().st_size > 0, "Missing stock kernel")
    need(
        get("/usr/sbin/modinfo", "-F", "srcversion", DISK) == STOCK,
        "Stock module mismatch",
    )
    cfg = read(Path("/boot/grub/grub.cfg"))
    need(
        re.search(
            r'set default="gnulinux-advanced-[^"\n]+>gnulinux-6\.8\.0-146-generic-advanced-[^"\n]+"',
            cfg,
        ),
        "GRUB default changed",
    )
    need(
        not re.search(
            r"^next_entry=.+",
            get("/usr/bin/grub-editenv", "/boot/grub/grubenv", "list"),
            re.M,
        ),
        "Pending GRUB next_entry",
    )
    title = "menuentry 'Ubuntu, with Linux " + K + "'"
    need(cfg.count(title) == 1, "Normal 146 entry missing or duplicated")
    block = cfg.split(title, 1)[1].split("\n\t}", 1)[0]
    need(
        re.search(r"^\s*initrd\s+" + re.escape(str(ORIG)) + r"\s*$", block, re.M),
        "Stock initrd stanza changed",
    )
    (cmd,) = [
        s.strip()
        for s in block.splitlines()
        if s.strip().startswith("linux\t") or s.strip().startswith("linux ")
    ]
    need(
        cmd.split()[1] == "/boot/vmlinuz-" + K
        and "root=" in cmd
        and "nomodeset" not in cmd,
        "Wrong stock kernel stanza",
    )
    need(
        all("amdgpu." + k + "=" + v in cmd.split() for k, v in PARAMS.items()),
        "Boot options have changed",
    )
    need(
        "mi50_quarantine_bdf" not in cfg and str(DEST) not in cfg,
        "Unexpected persistent trial configuration",
    )
    # Parse a disposable version of the one-time GRUB edit without saving it.
    need(
        cmd.count("quiet splash") == 1 and block.count(str(ORIG)) == 1,
        "Unexpected GRUB 146 entry",
    )
    edited = cfg.replace(
        block,
        block.replace("quiet splash", " ".join(EXTRA), 1).replace(
            str(ORIG), str(DEST / "trial.img"), 1
        ),
        1,
    )
    need(" ".join(EXTRA) in edited, "Unexpected command line")
    subprocess.run(
        ["/usr/bin/grub-script-check"],
        input=edited,
        text=True,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    print("Stock 146 files, GRUB entry and default verified.")


def protections():
    need(
        "SecureBoot disabled" in get("/usr/bin/mokutil", "--sb-state"),
        "Secure Boot state changed. Stop, do not disable security.",
    )
    need(
        "[none]" in read(Path("/sys/kernel/security/lockdown"))
        and read(Path("/sys/module/module/parameters/sig_enforce")) == "N"
        and read(Path("/proc/sys/kernel/modules_disabled")) == "0",
        "Kernel module policy changed. Stop.",
    )
    for name in ("sleep", "suspend", "hibernate", "hybrid-sleep"):
        need(
            get(
                "/usr/bin/systemctl",
                "show",
                name + ".target",
                "-p",
                "UnitFileState",
                "--value",
            )
            == "masked",
            name + " target is not persistently masked",
        )
    for unit in ("mi50-hard-dpm.service", "mi50-hard-dpm.timer"):
        props = get(
            "/usr/bin/systemctl", "show", unit, "-p", "ActiveState,UnitFileState"
        ).splitlines()
        need(
            "ActiveState=inactive" in props
            and set(props)
            & {
                "UnitFileState=disabled",
                "UnitFileState=masked",
                "UnitFileState=masked-runtime",
            },
            unit + " might override DPM",
        )
    need(
        all(read(FLAGS / key) == value for key, value in PARAMS.items()),
        "AMDGPU startup options differ",
    )
    need(read(FLAGS / "bad_page_threshold") == "-1", "Unexpected bad-page threshold")
    need(read(DEV / "ras/features") == "feature mask: 0x105", "Unexpected RAS mask")
    need(
        read(DEV / "subsystem_vendor") == "0x1002"
        and int(read(DEV / "mem_info_vram_total")) == 16368 << 20
        and int(read(DEV / "mem_info_vis_vram_total")) == 256 << 20,
        "Board geometry changed",
    )
    clocks = [
        int(m)
        for m in re.findall(r"^\d+:\s*(\d+)Mhz", read(DEV / "pp_dpm_sclk"), re.M | re.I)
    ]
    need(
        clocks == [859, 860, 1153, 1316, 1425, 1514, 1583, 1654, 1700],
        "SCLK levels changed. Do not force boost.",
    )


def check_journal(trial):
    buf = get("/usr/bin/journalctl", "-k", "-b", "-o", "cat", "--no-pager")
    lines = [s for s in buf.splitlines() if BDF in s]
    need(
        any("MEM ECC is active." in s for s in lines),
        "No ECC confirmation for this device",
    )
    need(
        [m for s in lines for m in re.findall(r"RAS records:(\d+)\b", s)] == ["4"],
        "Expected exactly one four-record startup notice",
    )
    need(
        not any(BAD.search(s) for s in lines),
        "Boot shows a GPU fault. Inspect the kernel journal",
    )
    need(
        sum(MARK in s for s in lines) == int(trial),
        "Wrong or missing range confirmation",
    )
    need(
        not re.search(
            r"amdgpu.*(?:unknown symbol|disagrees about version|unknown parameter.*mi50)",
            buf,
            re.I,
        ),
        "Kernel reported a module problem",
    )
    need(
        not re.search(
            r"BUG: (?:kernel|unable|KASAN)|Oops:|kernel panic|WARNING: CPU:.*(?:amd|drm)|amdgpu.*(?:GPU reset|ring .*timeout|VM_L2_PROTECTION_FAULT)",
            buf,
            re.I,
        ),
        "Inspect GPU or kernel fault messages",
    )


def check_state(info, pages, sample, events, trial):
    need(
        info["driver_source_id"] == (CANDIDATE if trial else STOCK),
        "Wrong loaded driver ID",
    )
    need(
        info["powerplay_match"]
        and info["power_cap_w"] == 190
        and info["dpm"] == "auto",
        "PowerPlay, power cap or DPM differs",
    )
    need(
        sample["power_cap_w"] == 190 and sample["performance_level"] == "auto",
        "Power policy changed",
    )
    need(
        pages == (A["BASE"] if trial else set()) and not info["unreserved_pages"],
        "Unexpected live RAS page list",
    )
    need(
        (sample["reserved_pages"], sample["pending_pages"], sample["failed_pages"])
        == ((4 if trial else 0), 0, 0),
        "Unexpected RAS page counts",
    )
    need(
        all(sample[k] == 0 for k in ("ue", "ce", "de")),
        "ECC count is nonzero or unreadable",
    )
    counters = dict(
        re.findall(
            r"^(Fatal Error|Poison Creation|Poison Consumption): count:(\d+)",
            events,
            re.M,
        )
    )
    need(
        len(counters) == 3 and set(counters.values()) == {"0"},
        "RAS event or missing counters",
    )
    need(sample["gpu_busy_percent"] == 0, "GPU busy. Stop competing work normally")
    need(
        all(0 < sample[k] < 80 for k in ("memory_c", "junction_c")),
        "Temperature outside idle safety policy",
    )


def check_trial_parameters(args):
    """Require an unambiguous target in both the boot line and the live module."""
    key = "amdgpu.mi50_quarantine_bdf="
    values = [
        arg.split("=", 1)[1] for arg in args if arg.replace("-", "_").startswith(key)
    ]
    if values != [BDF] or EXTRA[0] not in args:
        received = ", ".join(ascii(v[:32]) for v in values) or "(missing)"
        raise ValueError(
            f"GRUB must contain {EXTRA[0]} exactly once. "
            f"Received PCI address {received}. Use a colon after 03. "
            "Keep the MI50 idle and return to unedited 146."
        )
    for arg in EXTRA[1:]:
        need(
            args.count(arg) == 1,
            f"Expected {arg} exactly once in the boot arguments, found {args.count(arg)}.",
        )
    active = read(FLAGS / "mi50_quarantine_bdf")
    need(
        active == BDF,
        f"Boot arguments match but live AMDGPU target is {ascii(active)}, expected {BDF}.",
    )


def idle(trial, seconds):
    module_identity(trial)
    need(
        not any(Path("/sys/class/kfd/kfd/proc").iterdir()),
        "Another compute client is present",
    )
    args = read(Path("/proc/cmdline")).split()
    if trial:
        check_trial_parameters(args)
        need(
            get(
                "/usr/bin/systemctl",
                "show",
                "graphical.target",
                "-p",
                "ActiveState",
                "--value",
            )
            == "inactive",
            "Graphical session active",
        )
    else:
        need(
            not (FLAGS / "mi50_quarantine_bdf").exists()
            and not any("mi50_quarantine_bdf" in s for s in args),
            "Unexpected experimental option",
        )
    for i in range(seconds + 1):
        need(
            not any(Path("/sys/class/kfd/kfd/proc").iterdir()),
            "Unexpected compute client",
        )
        info, pages = A["live"]()
        sample = read_sample(DEV)
        check_state(info, pages, sample, read(DEV / "ras/event_state"), trial)
        need(
            sorted(read(DEV / "ras/gfx_err_count").splitlines()) == ["ce: 0", "ue: 0"],
            "GFX ECC counters changed",
        )
        if i in (0, seconds):
            print(
                sample["time_utc"],
                info["driver_source_id"],
                "190 W auto, ECC counts zero, reserved:",
                info["pages"],
                flush=True,
            )
        if i < seconds:
            time.sleep(1)
    need(not any(Path("/sys/class/kfd/kfd/proc").iterdir()), "Compute client appeared")
    check_journal(trial)


def compare_table(text):
    _, _, a = A["decode_table"](text)
    _, _, b = A["decode_table"](read(HERE / "mi50-eeprom.txt"))
    need(
        a == b, "EEPROM records differ from the saved four. Preserve the new evidence."
    )


def read_table():
    (card,) = [
        p for p in (DEV / "drm").glob("card*") if re.fullmatch(r"card\d+", p.name)
    ]
    need((card / "device").resolve() == DEV.resolve(), "DRM card mismatch")
    folder = Path("/sys/kernel/debug/dri") / card.name[4:]
    need(BDF in elevated("/usr/bin/cat", folder / "name"), "debugfs device mismatch")
    table = elevated("/usr/bin/cat", folder / "ras/ras_eeprom_table")
    print(table, flush=True)
    compare_table(table)
    print("All four decoded EEPROM records match, including checksum.")


def verify_stage():
    need(
        elevated("/usr/bin/sha256sum", DEST / "trial.img").split()[0] == IMAGE_HASH,
        "Staged file hash differs. Do not boot it.",
    )


def check_image():
    need(
        IMAGE.is_file() and not IMAGE.is_symlink() and digest(IMAGE) == IMAGE_HASH,
        "Prepared image missing or different",
    )
    need(not os.path.lexists(DEST), "Trial directory exists. Do not overwrite.")
    need(
        shutil.disk_usage("/boot").free > IMAGE.stat().st_size + 512 * 1024**2,
        "Insufficient headroom on /boot",
    )
    print("Ready image SHA256 verified. Original files unchanged.")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("check", "stage", "ready", "verify", "stock"))
    args = p.parse_args()
    need(os.geteuid() != 0, "Run Python WITHOUT sudo")
    recovery()
    if args.action == "stock":
        module_identity(False)
        need(
            not (FLAGS / "mi50_quarantine_bdf").exists()
            and "mi50_quarantine_bdf" not in read(Path("/proc/cmdline")),
            "Unexpected trial option on stock boot",
        )
        info, pages = A["live"]()
        print("Stock driver is loaded. RAS pages:", info["pages"])
        need(
            info["power_cap_w"] == 190
            and info["dpm"] == "auto"
            and info["powerplay_match"],
            "Power baseline changed. Do not force settings.",
        )
        protections()
        print(
            "Stock boot and power policy verified. Range exclusion is OFF. Keep MI50 idle."
        )
        return
    protections()
    trial = args.action == "verify"
    idle(trial, 1)
    if args.action in ("check", "stage"):
        check_image()
    if args.action == "check":
        print(
            "Preflight only. Original driver has zero reservations. Keep this MI50 idle."
        )
        return
    need(
        "NoNewPrivs:\t1" not in read(Path("/proc/self/status")),
        "Use a normal local terminal that permits sudo",
    )
    if args.action == "stage":
        read_table()
        idle(False, 1)
        recovery()
        check_image()
        elevated("/usr/bin/mkdir", "-m", "0700", "--", DEST)
        elevated(
            "/usr/bin/install",
            "-T",
            "-o",
            "root",
            "-g",
            "root",
            "-m",
            "0600",
            "--",
            IMAGE,
            DEST / "trial.img",
        )
        elevated("/usr/bin/sync", "-f", DEST / "trial.img")
    verify_stage()
    if trial:
        read_table()
        print("Checking 60 seconds at idle. No GPU work will be submitted.", flush=True)
        idle(True, 60)
        print(
            "PASS: reservations and exclusion confirmed at idle only. No stability or boost claim."
        )
    else:
        if args.action == "ready":
            read_table()
        idle(False, 1)
        print(
            "Staged trial verified. No boot selection changed. Read the MOP before rebooting."
        )
        print("GRUB reference only. Use a colon after 03 and a dot before the final 0.")
        print(" ".join(EXTRA))
        print("initrd", DEST / "trial.img")


if __name__ == "__main__":
    try:
        main()
    except (
        ValueError,
        IndexError,
        KeyError,
        RuntimeError,
        OSError,
        OverflowError,
        struct.error,
        subprocess.SubprocessError,
        KeyboardInterrupt,
    ) as exc:
        sys.exit("STOP. Do not proceed to the next step. " + str(exc))
