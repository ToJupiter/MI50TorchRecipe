"""Check the public case using Python 3.11+ without sudo, ROCm, model files or a GPU."""
import csv
import hashlib
import json
import re
import runpy
from pathlib import Path
from statistics import mean

if not __debug__:
    raise SystemExit("Run without -O so every assertion executes")

root = Path(__file__).resolve().parent
kit = root / "MI50-stereo-retest"
archive = kit / "recorded"
for folder in (root / "MI50-MOP", kit, root / "MI50-gnome"):
    for line in (folder / "SHA256SUMS").read_text().splitlines():
        expected, name = line.split("  ")
        assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == expected, name

guard = runpy.run_path(str(kit / "guard.py"))
decode = guard["T"]["A"]["decode_table"]
baseline = decode((root / "mi50-eeprom.txt").read_text())
lo, hi, size = guard["TARGET"]
assert hi - lo == size == 64 << 20
assert len(baseline[1]) == 4 and all(lo <= page << 12 < hi for page in baseline[1])
for name, count, final in [
    (archive / "guard_run.log", 2, "PASS ./"),
    (root / "MI50-gnome/start-example.txt", 1, "GDM started."),
    (root / "MI50-gnome/check-example.txt", 1, "Desktop check passed."),
]:
    log = name.read_text()
    tables = re.findall(r"Signature +Version[\s\S]*?(?=All four decoded)", log)
    assert len(tables) == count and all(decode(t)[2] == baseline[2] for t in tables)
    assert log.count("Live allocator confirms the 64 MiB reservation.") == count and final in log

evidence = json.loads((root / "MI50-stereo-audit/evidence.json").read_text())
for name in ("results.json", "worker.log", "telemetry.csv"):
    assert hashlib.sha256((archive / name).read_bytes()).hexdigest() == evidence["hashes"][name]
r = json.loads((archive / "results.json").read_text())
guard["check_complete"](r)
old = json.loads((root / "mi50-stereo-real-results.json").read_text())
assert r["checkpoint"] == old["method"]["checkpoint_sha256"] == evidence["checkpoint"]


def scores(result):
    return {(c["name"], s["scene"]): (s["valid_pixels"], s["epe"], s["bad1_percent"])
            for c in result["configs"] for s in c["scenes"]}


assert len(scores(r)) == 162 and scores(r) == scores(old)
with (archive / "telemetry.csv").open() as f:
    samples = list(csv.DictReader(f))
for row in samples:
    for key, value in row.items():
        if key.endswith("_ok"):
            assert value == "True"
            row[key] = True
        elif key not in ("time_utc", "phase", "performance_level"):
            row[key] = float(value)
    guard["validate"](row)
    assert row["gpu_busy_percent"] < 90 or row["mhz"] > 900
soak = [s for s in samples if s["phase"] == "soak_fp32_384x1248"]
assert len(samples) == 1571 and len(soak) == 471
fps = r["soak"]["calls"] / r["soak"]["seconds"]
assert round(fps, 2) == 40.45
print("Verified four pages, allocator checks, recorded desktop login and 162 scene comparisons.")
print(f"{len(samples)} clean samples. FP32 {fps:.2f} FPS, "
      f"{mean(s['mhz'] for s in soak):.1f} MHz, peak junction {max(s['junction_c'] for s in soak):g} C.")
