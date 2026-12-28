#!/usr/bin/env python3
"""Simulated supervisor checks using synthetic samples and dummy child processes."""

import time
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

s = spec_from_file_location(
    "testmod", Path(__file__).with_name("mi50-service-check.py")
)
mod = module_from_spec(s)
s.loader.exec_module(mod)
state = dict(
    ue=0,
    ce=0,
    de=0,
    reserved_pages=4,
    pending_pages=0,
    failed_pages=0,
    gpu_busy_percent=0,
    power_cap_w=190,
    junction_c=45,
    memory_c=40,
    performance_level="auto",
    event_counts={"Fatal Error": 0, "Poison Creation": 0, "Poison Consumption": 0},
)
mod.sample = lambda: state
mod.check = lambda: True
assert mod.validate(state, True) == []
for k, v in dict(
    ue=1,
    ce=1,
    de=1,
    event_counts={},
    power_cap_w=200,
    performance_level="low",
    gpu_busy_percent=5,
    reserved_pages=0,
    pending_pages=1,
    failed_pages=1,
    junction_c=85,
    memory_c=85,
).items():
    assert mod.validate(dict(state, **{k: v}), True)
print("PASS. Twelve stop conditions on synthetic samples.")
for err in ["Error found.", "llvmpipe", "Bus=0x0C:00 DevId=0x6789"]:
    start = time.monotonic()
    try:
        mod.supervise(
            [
                "/usr/bin/python3",
                "-c",
                f"import time; print({err!r}, flush=True); time.sleep(5)",
            ]
        )
        raise AssertionError("false positive")
    except RuntimeError:
        assert time.monotonic() - start < 2
mod.sample = lambda: dict(state, ue=1)
try:
    mod.supervise(["/usr/bin/sleep", "5"])
    raise AssertionError("UE was ignored")
except RuntimeError as e:
    assert "UMC" in str(e)
print(
    "PASS. Child process terminated on output error, CPU renderer, wrong device, new UE."
)
mod.sample = lambda: state
mod.supervise(
    [
        "/usr/bin/python3",
        "-c",
        "print('Bus=0x03:00 DevId=0x66A1\\n1 iteration. Passed'); raise SystemExit(124)",
    ]
)
print("PASS. Simulated normal timeout path. No GPU nodes used.")
