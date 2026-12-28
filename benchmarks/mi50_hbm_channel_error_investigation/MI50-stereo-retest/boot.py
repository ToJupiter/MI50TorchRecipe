#!/usr/bin/env python3
"""Manage a separate MI50 console menu entry. Always run as a normal user."""

import argparse
import hashlib
import json
import os
import re
import runpy
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MOP = HERE.parent / "MI50-MOP"
T = runpy.run_path(str(MOP / "trial.py"))
need = T["need"]
CFG = Path("/boot/grub/grub.cfg")
CUSTOM = CFG.with_name("custom.cfg")
DEST = T["DEST"]
IMAGE = DEST / "trial.img"
DEFAULT = DEST / "prefer-guarded-console"
CFG_HASH = "c299d19a4963eab0dc985ebd83c05d5ed87e9c9d4b4c829d4a53216dd63849ff"
NAME = "MI50 protected - stereo validation (146 console)"
ID = "mi50-stereo-146"
BOOT_ID = Path("/proc/sys/kernel/random/boot_id")
venv = HERE.parents[2] / ".venv/bin/python"


def integrity():
    need(os.geteuid() != 0, "Do not run Python as root")
    for folder in [HERE, MOP]:
        for line in (folder / "SHA256SUMS").read_text().splitlines():
            sha, name = line.split("  ", 1)
            need(T["digest"](folder / name) == sha, "Changed file " + name)
    need(
        T["digest"](HERE.parents[1] / "mi50_stereo/mi50_stereo_bench.py")
        == "e238f1991005507d51df422ceec0c6f16579d1162891d092cb8e9a1d22302478",
        "Stereo tests changed",
    )
    need(
        T["digest"](HERE.parent / "mi50-stereo-real-results.json")
        == "8aa9ee67518456b8da75bad66b5d166a9744efd1b502fd90af8e39f32cf71f05",
        "Old GPU results changed",
    )
    need(venv.is_file(), "Missing original virtual environment")


def generate(cfg):
    # Read the known working entry from this machine. No disk UUID in the kit.
    need(
        hashlib.sha256(cfg.encode()).hexdigest() == CFG_HASH,
        "Base GRUB configuration changed. Re-review the menu.",
    )
    need(
        "source ${config_directory}/custom.cfg" in cfg and ID not in cfg,
        "GRUB custom hook missing or duplicate entry",
    )
    base = "menuentry 'Ubuntu, with Linux " + T["K"] + "'"
    need(cfg.count(base) == 1, "146 entry mismatch")
    body = cfg.split(base, 1)[1].split("{\n", 1)[1].split("\n\t}", 1)[0]
    need(
        body.count("quiet splash") == 1 and body.count(str(T["ORIG"])) == 1,
        "Unexpected GRUB body",
    )
    body = body.replace("quiet splash", " ".join(T["EXTRA"])).replace(
        str(T["ORIG"]), str(IMAGE)
    )
    # The optional directory is created only by the explicit make-default command.
    content = f"""# MI50 guarded console. Primary Ubuntu entries and boot image remain intact.
if [ -f /boot/vmlinuz-{T["K"]} -a -f {IMAGE} -a -f {T["ORIG"]} ]; then
  menuentry '{NAME}' --class ubuntu --class gnu-linux --id {ID} {{
{body}
  }}
  if [ -d {DEFAULT} -a -z "$boot_once" -a "$recordfail" != 1 ]; then
    set default="{ID}"
    set timeout_style=menu
    set timeout=10
  fi
fi
"""
    for s in (
        content,
        cfg.replace("source ${config_directory}/custom.cfg", content, 1),
    ):
        subprocess.run(["/usr/bin/grub-script-check"], input=s, text=True, check=True)
    return content.encode()


def sudo(*args, data=None):
    need(
        "NoNewPrivs:\t1" not in Path("/proc/self/status").read_text(),
        "Use a normal host terminal for sudo",
    )
    print("Requesting sudo", *args, flush=True)
    r = subprocess.run(
        ["/usr/bin/sudo", "--", "/usr/bin/" + args[0], *args[1:]],
        input=data,
        stdout=subprocess.PIPE,
        check=True,
    )
    return r.stdout.decode().strip()


def root_hash(path):
    return sudo("sha256sum", "--", path).split()[0]


def menu_ok(menu):
    need(
        CUSTOM.is_file() and not CUSTOM.is_symlink(),
        "Custom menu absent or not a regular file",
    )
    need(
        root_hash(CUSTOM) == hashlib.sha256(menu).hexdigest(),
        "Custom menu changed. Leave it intact.",
    )


def has_default():
    need(
        sudo("stat", "-c", "%u:%g:%f", "--", DEST) == "0:0:41c0",
        "Unexpected staging directory",
    )
    return DEFAULT.name in sudo("ls", "-1A", "--", DEST).splitlines()


def verify_image():
    need(
        sudo("stat", "-c", "%u:%g:%f", "--", DEST) == "0:0:41c0",
        "Unexpected staging directory",
    )
    need(
        sudo("stat", "-c", "%u:%g:%f", "--", IMAGE) == "0:0:8180",
        "Unexpected image permissions",
    )
    need(root_hash(IMAGE) == T["IMAGE_HASH"], "Staged image changed")


def mop(action):
    subprocess.run(["/usr/bin/python3", "-IB", MOP / "trial.py", action], check=True)


def install(menu):
    need(
        not os.path.lexists(CUSTOM),
        "custom.cfg already exists. Use status. Never overwrite it.",
    )
    need(not has_default(), "Unexpected preference flag")
    # Atomic hard link without replacement. Temporary file and target share /boot.
    tmp = Path(sudo("mktemp", str(DEST / "menu.XXXXXXXXXXXX")))
    need(
        tmp.parent == DEST and re.fullmatch(r"menu\.[A-Za-z0-9]{12}", tmp.name),
        "Unexpected temporary name",
    )
    try:
        sudo("tee", "--", tmp, data=menu)
        need(
            root_hash(tmp) == hashlib.sha256(menu).hexdigest(),
            "Temporary menu mismatch",
        )
        sudo("ln", "-T", "--", tmp, CUSTOM)
        sudo("sync", "-f", CUSTOM)
        menu_ok(menu)
    finally:
        sudo("unlink", "--", tmp)
    print("INSTALLED. Stock 146 remains default. Select this entry manually:", NAME)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "action",
        choices=[
            "preview",
            "install",
            "status",
            "make-default",
            "stock-default",
            "remove-menu",
        ],
    )
    action = p.parse_args().action
    need(os.geteuid() != 0, "Use a normal user account")
    if action == "stock-default":
        if has_default():
            sudo("rmdir", "--", DEFAULT)
            sudo("sync", "-f", DEST)
        print("Preference flag absent. Select unedited normal 146 for rollback.")
        return
    integrity()
    menu = generate(CFG.read_text())
    if action == "preview":
        print(
            re.sub(
                r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}",
                "<local UUID>",
                menu.decode(),
            )
        )
        print("Syntax checked. No boot file written.")
        return
    if action == "remove-menu":
        mop("stock")
        menu_ok(menu)
        need(not has_default(), "Use stock-default first")
        sudo("unlink", "--", CUSTOM)
        sudo("sync", "-f", CUSTOM.parent)
        print("Removed the matching extra menu. Staged image retained.")
        return
    if action == "install":
        need(not os.path.lexists(CUSTOM), "Menu exists. Use status, not install.")
        mop("ready")
        verify_image()
        install(menu)
        return
    menu_ok(menu)
    verify_image()
    if action == "status":
        if T["read"](Path("/sys/module/amdgpu/srcversion")) == T["STOCK"]:
            mop("ready")
        else:
            T["module_identity"](True)
            T["check_journal"](True)
        print("Menu and image match. Console preference flag:", has_default())
        return
    # Change the default only from a clean, independently reverified test boot.
    receipt = json.loads((HERE / "runs" / "latest.json").read_text())
    need(
        receipt["boot"] == BOOT_ID.read_text().strip()
        and receipt["result"] == "PASS"
        and receipt["suite"] == "stereo-full"
        and receipt["image"] == T["IMAGE_HASH"],
        "A complete same-boot PASS is required",
    )
    need(not has_default(), "Already selected")
    mop("verify")
    sudo("mkdir", "-m", "0700", "--", DEFAULT)
    sudo("sync", "-f", DEST)
    print(
        "Guarded console preferred on subsequent boots. No desktop on that entry. Check at GRUB."
    )


if __name__ == "__main__":
    try:
        main()
    except (
        OSError,
        ValueError,
        KeyError,
        IndexError,
        subprocess.SubprocessError,
        KeyboardInterrupt,
    ) as exc:
        sys.exit("STOP. " + str(exc))
