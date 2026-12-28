#!/usr/bin/env python3
"""User-started guard. No auto-start, GPU control write, reboot or driver reset."""

import argparse
import csv
import json
import os
import re
import resource
import signal
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from boot import (
    BOOT_ID,
    CFG,
    HERE,
    T,
    generate,
    integrity,
    menu_ok,
    mop,
    need,
    sudo,
    venv,
    verify_image,
)

DEV = T["DEV"]
RUNS = HERE / "runs"
READ = T["read"]
TARGET = (0x3D0000000, 0x3D4000000, 67108864)


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def check_topology():
    hits = []
    for file in Path("/sys/class/kfd/kfd/topology/nodes").glob("*/properties"):
        props = dict(
            row.split(maxsplit=1) for row in READ(file).splitlines() if " " in row
        )
        if props.get("gfx_target_version") == "90006":
            hits.append(props)
    need(len(hits) == 1, "Expected exactly one gfx906 in KFD")
    h = hits[0]
    need(
        [h[k] for k in ("domain", "location_id", "device_id")] == ["0", "768", "26273"]
        and (DEV / "drm" / ("renderD" + h["drm_render_minor"]) / "device").resolve()
        == DEV.resolve(),
        "Unexpected KFD PCI location",
    )


def check_range(text):
    before, tag, tail = text.partition("reserved:")
    need(tag and tail, "Missing VRAM allocator reservation list")
    ranges = [
        (int(a, 16), int(b, 16), int(c))
        for a, b, c in re.findall(
            r"(0x[0-9a-f]+)\s*-\s*(0x[0-9a-f]+)\s*:\s*(\d+)", tail, re.I
        )
    ]
    need(ranges.count(TARGET) == 1, "No unique, exact 64 MiB allocator reservation")


def allocator():
    (card,) = [
        p for p in (DEV / "drm").glob("card*") if re.fullmatch(r"card\d+", p.name)
    ]
    dbg = Path("/sys/kernel/debug/dri") / card.name[4:]
    need(T["BDF"] in sudo("cat", dbg / "name"), "DRM identity changed")
    check_range(sudo("cat", dbg / "amdgpu_vram_mm"))
    print("Live allocator confirms the 64 MiB reservation.")


def validate(s):
    need(
        all(
            s[k] == 0
            for k in (
                "ce",
                "ue",
                "de",
                "gfx_ce",
                "gfx_ue",
                "fatal",
                "creation",
                "consumption",
                "pending_pages",
                "failed_pages",
            )
        ),
        "RAS, poison, ECC or reservation event",
    )
    need(s["reserved_pages"] == 4 and s["pfns_ok"], "Reserved PFNs changed")
    need(
        s["power_cap_w"] == 190 and s["performance_level"] == "auto" and s["policy_ok"],
        "Power policy or module changed",
    )
    need(
        0 < s["junction_c"] < 85 and 0 < s["memory_c"] < 85,
        "Thermal cutoff or telemetry failure",
    )
    need(
        0 <= s["gpu_busy_percent"] <= 100
        and 0 <= s["mhz"] < 3000
        and 0 <= s["power_w"] < 500,
        "Invalid sensor values",
    )


def sample():
    s = T["read_sample"](DEV)
    s["time_utc"] = utc()
    (hw,) = (DEV / "hwmon").glob("hwmon*")
    s["mhz"] = int(READ(hw / "freq1_input")) / 1e6
    gfx = dict(re.findall(r"^(ce|ue):\s*(\d+)$", READ(DEV / "ras/gfx_err_count"), re.M))
    events = dict(
        re.findall(
            r"^(Fatal Error|Poison Creation|Poison Consumption): count:(\d+)",
            READ(DEV / "ras/event_state"),
            re.M,
        )
    )
    info, pages = T["A"]["live"]()
    s.update(
        gfx_ce=int(gfx["ce"]),
        gfx_ue=int(gfx["ue"]),
        fatal=int(events["Fatal Error"]),
        creation=int(events["Poison Creation"]),
        consumption=int(events["Poison Consumption"]),
        pfns_ok=(pages == T["A"]["BASE"] and not info["unreserved_pages"]),
        policy_ok=(
            info["driver_source_id"] == T["CANDIDATE"]
            and info["powerplay_match"]
            and info["power_cap_w"] == 190
            and info["dpm"] == "auto"
            and READ(T["FLAGS"] / "mi50_quarantine_bdf") == T["BDF"]
        ),
    )
    return s


def suspicious(line):
    return (T["BDF"] in line and T["BAD"].search(line)) or re.search(
        r"(?:amdgpu|kfd).*(?:GPU reset|poison|SIGBUS|ring .*timeout|VM_L2_PROTECTION_FAULT|page fault|hardware error|failed to recover)|BUG: unable|Oops:|kernel panic",
        line,
        re.I,
    )


def save(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
    tmp.replace(path)


def check_complete(r):
    need(
        r["complete"] is True
        and r["platform"] == "MI50"
        and r["smoke"]
        and len(r["pointwise"]) == 2
        and len(r["replay"]) == 24
        and len(r["convs"]) == 24
        and len(r["configs"]) == 6
        and all(len(c["scenes"]) == 27 and len(c["times"]) == 3 for c in r["configs"])
        and len(r["synthetic"]) == 5
        and r["soak"]["seconds"] >= 120
        and r["soak"]["calls"] > 0,
        "Incomplete stereo suite",
    )


def launch(path, receipt):
    abort = threading.Event()
    stopping = threading.Event()

    def trip(msg):
        if not abort.is_set():
            receipt["stop_reason"] = msg
            abort.set()
            print("STOP", msg, flush=True)

    def on_interrupt(sig, frame):
        trip("Operator requested graceful stop")

    signal.signal(signal.SIGINT, on_interrupt)
    signal.signal(signal.SIGTERM, on_interrupt)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    (path / "phase").write_text("setup")
    journal = subprocess.Popen(
        ["/usr/bin/journalctl", "-k", "-b", "-n", "0", "-f", "-o", "cat", "--no-pager"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
    )

    def follow():
        try:
            with (path / "kernel.log").open("w", buffering=1) as f:
                for line in journal.stdout:
                    if stopping.is_set():
                        return
                    bad = suspicious(line)
                    if bad or T["BDF"] in line:
                        f.write(utc() + " " + line)
                    if bad:
                        trip("Kernel fault. Inspect kernel.log")
        finally:
            if not stopping.is_set():
                trip("Journal monitor lost")

    thread = threading.Thread(target=follow, daemon=True)
    thread.start()
    parent, child = socket.socketpair()
    parent.setblocking(False)
    proc = None
    try:
        time.sleep(0.5)
        T["check_journal"](True)
        validate(sample())
        need(
            thread.is_alive() and journal.poll() is None and not abort.is_set(),
            "Monitor unavailable before start",
        )
        with (
            (path / "worker.log").open("w", buffering=1) as log,
            (path / "telemetry.csv").open("w", newline="", buffering=1) as out,
        ):
            proc = subprocess.Popen(
                [venv, "-IBu", HERE / "worker.py", path, str(child.fileno())],
                pass_fds=[child.fileno()],
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            child.close()
            writer = None
            prior = None
            low_since = None

            def record():
                nonlocal writer, prior, low_since
                s = sample()
                s["phase"] = READ(path / "phase")
                if writer is None:
                    writer = csv.DictWriter(out, fieldnames=list(s))
                    writer.writeheader()
                writer.writerow(s)
                if prior != s["phase"]:
                    prior = s["phase"]
                    print(s["time_utc"], prior, flush=True)
                validate(s)
                if s["gpu_busy_percent"] >= 90 and s["mhz"] <= 900:
                    if low_since is None:
                        low_since = time.monotonic()
                    need(
                        time.monotonic() - low_since < 5,
                        "Sustained low clock under high load. Review for possible latch.",
                    )
                else:
                    low_since = None

            try:
                while proc.poll() is None:
                    if not abort.is_set():
                        try:
                            need(
                                journal.poll() is None and thread.is_alive(),
                                "Journal monitor lost",
                            )
                            record()
                            if not abort.is_set():
                                parent.sendall(b".")
                        except (BrokenPipeError, ConnectionResetError):
                            # The worker closes this socket during normal interpreter teardown.
                            if not (path / "finished").is_file():
                                trip("Worker connection lost")
                        except Exception as e:
                            trip(str(e))
                    if abort.is_set():
                        parent.close()
                    time.sleep(0.25)
                receipt["exit_code"] = proc.returncode
                if proc.returncode != 0:
                    trip("Worker failed. Inspect worker.log")
                time.sleep(2)
                record()
                T["check_journal"](True)
                need(not abort.is_set(), receipt.get("stop_reason", "Aborted"))
                check_complete(json.loads((path / "results.json").read_text()))
            finally:
                parent.close()
                proc.wait()
    finally:
        child.close()
        parent.close()
        stopping.set()
        if journal.poll() is None:
            journal.terminate()
        journal.wait()
        thread.join(timeout=3)
    need(not abort.is_set(), "Run stopped")
    T["idle"](True, 2)
    allocator()
    T["read_table"]()
    T["check_journal"](True)
    need(not abort.is_set(), "Run stopped")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["check", "run"])
    args = p.parse_args()
    os.umask(0o077)
    integrity()
    need(
        READ(Path("/sys/module/amdgpu/srcversion")) == T["CANDIDATE"],
        "Protected AMDGPU is not loaded. No GPU test started. Use the MI50 protected GRUB entry.",
    )
    T["module_identity"](True)
    check_topology()
    menu_ok(generate(CFG.read_text()))
    verify_image()
    mop("verify")
    allocator()
    if args.action == "check":
        print("Protected boot confirmed. No workload launched.")
        return
    RUNS.mkdir(exist_ok=True, mode=0o700)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    path = RUNS / stamp
    path.mkdir()
    receipt = dict(
        boot=READ(BOOT_ID),
        result="INCOMPLETE",
        suite="stereo-full",
        image=T["IMAGE_HASH"],
        directory=stamp,
    )
    save(RUNS / "latest.json", receipt)
    print(
        "Supervised run.",
        path,
        "Press Ctrl+C once to request a graceful stop.",
        flush=True,
    )
    try:
        launch(path, receipt)
        receipt["result"] = "PASS"
    except BaseException as e:
        receipt["result"] = "STOP"
        receipt.setdefault("stop_reason", str(e))
        raise
    finally:
        receipt["end_utc"] = utc()
        save(path / "guard.json", receipt)
        save(RUNS / "latest.json", receipt)
        print(receipt["result"], path, flush=True)
    from report import render

    render(path)
    print("Results:", path / "comparison.md")
    print(
        "Completed the bounded stereo suite. This does not certify long-term stability."
    )


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt) as exc:
        sys.exit("STOP. " + str(exc))
