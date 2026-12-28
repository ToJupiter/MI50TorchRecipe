#!/usr/bin/env python3
"""Read-only by default. Never installs a driver or changes GPU settings.
The optional supervised Vulkan test is for a reviewed maintenance session only.
An ECC error can reset the GPU before monitoring can react. No retry.
"""

import argparse
import hashlib
import json
import os
import re
import runpy
import selectors
import signal
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
audit = runpy.run_path(str(HERE / "mi50-page-audit.py"))
sampler = runpy.run_path(str(HERE / "mi50-ras-readonly.py"))
DEV = audit["DEVICE"]
COMBINED = "9E7D2B974309C4B54B500FA"
BINARY = "eb9d518170e43700e97abc5df4f14d3bfc31c79366ea0c311fd5581192664760"
MARK = "Experimental MI50 VRAM exclusion committed [0x3d0000000,0x3d4000000)"
FAIL = re.compile(
    r"poison is consumed|GPU reset|SIGBUS|sq_intr: error|EEPROM data corruption|"
    r"failed to load EEPROM|incorrect checksum|device wedged|page fault|"
    r"VM_L2_PROTECTION_FAULT|ring .*timeout|GPU fault",
    re.I,
)


def sample():
    state = sampler["snapshot"](DEV)
    events = (DEV / "ras/event_state").read_text()
    state["event_counts"] = {
        k: int(v)
        for k, v in re.findall(
            r"^(Fatal Error|Poison Creation|Poison Consumption): count:(\d+)",
            events,
            re.M,
        )
    }
    return state


def validate(state, idle):
    issues = []
    if any(state[k] != 0 for k in ("ue", "ce", "de")):
        issues.append("UMC counter nonzero or missing on this boot")
    if state["event_counts"] != {
        "Fatal Error": 0,
        "Poison Creation": 0,
        "Poison Consumption": 0,
    }:
        issues.append("RAS event or incomplete counters")
    if (state["reserved_pages"], state["pending_pages"], state["failed_pages"]) != (
        4,
        0,
        0,
    ):
        issues.append("Expected four reserved pages with none pending or failed")
    if state["power_cap_w"] != 190 or state["performance_level"] != "auto":
        issues.append("Power settings differ")
    if any(not (0 < state[k] < 80) for k in ("junction_c", "memory_c")):
        issues.append("Temperature out of test bounds")
    if idle and state["gpu_busy_percent"] != 0:
        issues.append("Device busy")
    return issues


def check():
    info, pages = audit["live"]()
    expected = audit["BASE"]
    _, saved = audit["parse_table"]((HERE / "mi50-eeprom.txt").read_text())
    state = sample()
    problems = validate(state, True)
    if pages != expected or saved != expected or info["unreserved_pages"]:
        problems.append("Missing or changed baseline PFNs")
    if not info["powerplay_match"]:
        problems.append("PowerPlay table changed")
    if info["driver_source_id"] != COMBINED:
        problems.append("This lab build with both changes is not loaded")
    if (DEV / "ras/features").read_text().strip() != "feature mask: 0x105":
        problems.append("RAS mask changed")
    if Path("/sys/module/amdgpu/parameters/runpm").read_text().strip() != "0":
        problems.append("Runtime PM differs from baseline")
    if any(Path("/sys/class/kfd/kfd/proc").iterdir()):
        problems.append("Active KFD processes")
    out = subprocess.run(
        [
            "/usr/bin/journalctl",
            "-k",
            "-b",
            "-o",
            "short-iso-precise",
            "--utc",
            "--no-pager",
            "--no-hostname",
        ],
        check=True,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=8,
    ).stdout
    board = [line for line in out.splitlines() if DEV.name in line]
    select = [
        line
        for line in board
        if any(
            x in line
            for x in (
                "MEM ECC is active",
                "RAS records:",
                MARK,
                "RAS INFO: ras initialized",
            )
        )
    ]
    if not any("MEM ECC is active" in line for line in board):
        problems.append("No current boot ECC confirmation")
    if not any(MARK in line for line in board):
        problems.append("No confirmed 64 MiB exclusion on this boot")
    if any(FAIL.search(line) for line in board):
        problems.append("GPU fault, reset or EEPROM error in journal")
    result = dict(
        scope="Conservative lab checks for this board and these two patches only. No health certification.",
        boot_evidence=select,
        active=info,
        telemetry=state,
        blockers=problems,
    )
    print(json.dumps(result, indent=2), flush=True)
    return not problems


def command(exe):
    if (
        not exe.is_file()
        or exe.stat().st_size != 846136
        or hashlib.sha256(exe.read_bytes()).hexdigest() != BINARY
    ):
        raise ValueError(
            "Expected the verified upstream v0.5.0 Linux x86_64 executable"
        )
    (node,) = (DEV / "drm").glob("renderD*")
    render = Path("/dev/dri") / node.name
    if (
        not render.is_char_device()
        or (Path("/sys/class/drm") / node.name / "device").resolve() != DEV.resolve()
    ):
        raise ValueError("Render node mismatch")
    # Hide the iGPU and KFD. Leave just the MI50 render node for RADV.
    return [
        "/usr/bin/bwrap",
        "--ro-bind",
        "/",
        "/",
        "--dev",
        "/dev",
        "--proc",
        "/proc",
        "--tmpfs",
        "/tmp",
        "--dir",
        "/dev/dri",
        "--dev-bind",
        str(render),
        str(render),
        "--ro-bind",
        str(exe),
        "/tmp/test",
        "--unshare-net",
        "--unshare-pid",
        "--die-with-parent",
        "--setenv",
        "HOME",
        "/tmp",
        "--setenv",
        "XDG_RUNTIME_DIR",
        "/tmp",
        "--setenv",
        "VK_DRIVER_FILES",
        "/usr/share/vulkan/icd.d/radeon_icd.json",
        "--chdir",
        "/tmp",
        "/usr/bin/timeout",
        "--foreground",
        "--signal=INT",
        "--kill-after=2s",
        "6s",
        "/tmp/test",
        "1",
        "536870912",
    ]


def supervise(cmd):
    # A second time bound covers launcher problems. Interrupt on a bad sample,
    # device mismatch, tester failure or loss of telemetry.
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        env={"PATH": "/usr/bin:/bin", "LANG": "C"},
        start_new_session=True,
    )
    end = time.monotonic() + 9
    output = b""
    try:
        with selectors.DefaultSelector() as sel:
            sel.register(proc.stdout, selectors.EVENT_READ)
            while True:
                ready = sel.select(0.1)
                if ready:
                    block = os.read(proc.stdout.fileno(), 8192)
                    if not block and proc.poll() is not None:
                        break
                    output += block
                    if block:
                        print(block.decode(errors="replace"), end="", flush=True)
                    if re.search(
                        rb"error|invalid|failed|llvmpipe|device lost", output, re.I
                    ):
                        raise RuntimeError("Tester reported an error or wrong device")
                    if (
                        b"DevId=" in output
                        and b"Bus=0x03:00 DevId=0x66A1" not in output
                    ):
                        raise RuntimeError("Unexpected GPU")
                state = sample()
                problems = validate(state, False)
                if problems or time.monotonic() > end:
                    raise RuntimeError(str(problems or ["outer timeout"]))
        if (
            proc.returncode != 124
            or b"Bus=0x03:00 DevId=0x66A1" not in output
            or b"iteration. Passed" not in output
        ):
            raise RuntimeError("No confirmed test interval. Treat as inconclusive.")
    finally:
        if proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
                proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(timeout=2)
            except ProcessLookupError:
                pass
        proc.stdout.close()
    time.sleep(2)
    if not check():
        raise RuntimeError("Post-test checks blocked further use")
    print("Bounded sample completed. No full VRAM coverage or stability certification.")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--service-vulkan",
        type=Path,
        metavar="EXE",
        help="After independent review only. Runs 6 seconds on the MI50. Risk of automatic reset.",
    )
    ap.add_argument("--accept-reset-risk", action="store_true")
    a = ap.parse_args()
    if os.geteuid() == 0:
        raise SystemExit("Run without sudo.")
    if not check():
        print("STOP. No GPU workload launched.", file=sys.stderr)
        return 2
    if a.service_vulkan is not None:
        if not a.accept_reset_risk:
            ap.error(
                "No test launched. A hardware run requires explicit risk acceptance."
            )
        supervise(command(a.service_vulkan.resolve()))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (
        OSError,
        ValueError,
        RuntimeError,
        subprocess.SubprocessError,
        KeyboardInterrupt,
    ) as e:
        sys.exit("STOP. Do not retry automatically. " + str(e))
