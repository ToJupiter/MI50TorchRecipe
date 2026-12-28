"""Review a single saved MI50 trial offline. No Torch import, device actions or sudo.
Uses the original project environment with -IB, the adjacent kits and local journal.
Writes anonymized measurements and a compact plot dataset in the private run directory.
"""
from pathlib import Path
from datetime import datetime, timezone
from statistics import mean, median
from hashlib import sha256
import csv
import json
import math
import re
import runpy
import subprocess
import sys

HERE = Path(__file__).resolve().parent
KIT = HERE.parent / "MI50-stereo-retest"
WORK = HERE.parents[1] / "work"
REF = WORK / "mi50-stereo-cpu"
RUN = KIT / "runs" / json.loads((KIT / "runs/latest.json").read_text())["directory"]
sys.path.insert(0, str(WORK / "deps311"))
import numpy as np
from PIL import Image

if not __debug__:
    raise RuntimeError("Review requires enabled assertions")


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def read(file):
    return json.loads(file.read_text())


def stamp(s):
    return datetime.fromisoformat(s).timestamp()


g = runpy.run_path(str(KIT / "guard.py"))
g["integrity"]()
t = g["T"]
receipt = read(RUN / "guard.json")
assert receipt["directory"] == RUN.name and receipt["suite"] == "stereo-full"
assert receipt["result"] == "PASS" and receipt["exit_code"] == 0
assert receipt["image"] == t["IMAGE_HASH"]
assert (RUN / "finished").exists() and (RUN / "phase").read_text().strip() == "finished"
r = read(RUN / "results.json")
g["check_complete"](r)
old = read(HERE.parent / "mi50-stereo-real-results.json")
cpu = read(KIT / "cpu-reference.json")
assert old["method"]["checkpoint_sha256"] == r["checkpoint"] == cpu["sources"]["LiteAnyStereo/checkpoints/LAS2_S.pth"]
assert r["batch"] == 1 and r["max_disp"] == 192
assert r["hip"] == old["environment"]["hip"] and r["torch"] == old["environment"]["torch"]
for base, files in [(WORK, cpu["sources"]), (REF, cpu["references"])]:
    for name, sha in files.items():
        assert digest(base / name) == sha, name

log = (RUN / "guard_run.log").read_text()
assert log.count("Live allocator confirms the 64 MiB reservation.") == 2
assert log.count("All four decoded EEPROM records match, including checksum.") == 2
assert "PASS " in log and RUN.name in log
tables = re.findall(r"Signature +Version[\s\S]*?(?=All four decoded)", log)
before, after = [t["A"]["decode_table"](s) for s in tables]
assert before == after and len(before[2]) == 116
lo, hi, size = g["TARGET"]
assert len(before[1]) == 4 and all(lo <= p*4096 < hi for p in before[1])
assert all((x["umc"], x["channel"]) == (1, 20) for x in before[0]["rows"])
assert (RUN / "kernel.log").stat().st_size == 0
journal = subprocess.check_output(
    ["journalctl", "-k", "-b", receipt["boot"].replace("-", ""), "--no-pager", "-o", "cat"],
    text=True).splitlines()
gpu_lines = [s for s in journal if t["BDF"] in s]
assert any("MEM ECC is active." in s for s in gpu_lines)
assert sum(t["MARK"] in s for s in gpu_lines) == 1
assert [m for s in gpu_lines for m in re.findall(r"RAS records:(\d+)\b", s)] == ["4"]
assert not any(g["suspicious"](s) for s in journal)
start = datetime.strptime(RUN.name, "%Y%m%dT%H%M%S.%fZ").replace(tzinfo=timezone.utc).timestamp()
evidence = dict(run=RUN.name, end_utc=receipt["end_utc"], elapsed_s=stamp(receipt["end_utc"])-start,
                result=receipt["result"], image=receipt["image"], checkpoint=r["checkpoint"],
                source_hashes_checked=len(cpu["sources"]), cpu_hashes_checked=len(cpu["references"]),
                hashes={f.name: digest(f) for f in (RUN / "guard.json", RUN / "results.json",
                        RUN / "telemetry.csv", RUN / "worker.log", RUN / "guard_run.log")},
                journal=dict(ecc_active=True, range_confirmations=1, startup_records=4,
                             guard_fault_matches=0), allocator_checks=2,
                eeprom=dict(identical=True, reconstructed_bytes=len(before[2]), checksum=before[0]["checksum"],
                            channel=20, umc=1, pfns=[hex(p) for p in sorted(before[1])],
                            all_inside_range=True, bytes_excluded=size))

# Validate every saved row against the release guard and measure the coverage.
rows = []
with (RUN / "telemetry.csv").open() as file:
    for raw in csv.DictReader(file):
        row = {}
        for k, v in raw.items():
            if k.endswith("_ok"):
                assert v in ("True", "False")
                row[k] = v == "True"
            elif k in ("time_utc", "performance_level", "phase"):
                row[k] = v
            else:
                row[k] = float(v)
        g["validate"](row)
        row["utc"] = stamp(row["time_utc"])
        rows.append(row)
gaps = [b["utc"] - a["utc"] for a,b in zip(rows, rows[1:])]
assert min(gaps)>0 and rows[-2]["phase"] == rows[-1]["phase"] == "finished"
busy = [s["mhz"] for s in rows if s["gpu_busy_percent"] >= 90]
events = ("ce ue de gfx_ce gfx_ue fatal creation consumption pending_pages failed_pages").split()
evidence["telemetry"] = dict(samples=len(rows), max_counters={k:max(v[k] for v in rows) for k in events},
    pfn_matches=sum(v["pfns_ok"] for v in rows), policy_matches=sum(v["policy_ok"] for v in rows),
    max_gap_before_final_s=max(gaps[:-1]), final_gap_s=gaps[-1], median_gap_s=median(gaps),
    cap_W=sorted(set(x["power_cap_w"] for x in rows)), busy_ge_90_samples=len(busy),
    busy_ge_90_mhz=[min(busy),max(busy)], max_junction_C=max(x["junction_c"] for x in rows),
    max_hbm_C=max(x["memory_c"] for x in rows))
worker = (RUN / "worker.log").read_text()
phases = [(int(ns)*1e-9, phase) for ns,phase in re.findall(r"^(\d{19}) (\w+)$",worker,re.M)]
name = "soak_fp32_384x1248"
origin = dict((n,v) for v,n in phases)[name]
soak = [s for s in rows if s["phase"] == name]
for s in soak:
    s["sec"] = s["utc"] - origin
assert 0 <= soak[0]["sec"] and soak[-1]["sec"] < r["soak"]["seconds"]
keys = ["junction_c","memory_c","mhz","power_w","gpu_busy_percent"]


def describe(samples):
    return {k:dict(mean=mean(x[k] for x in samples), median=median(x[k] for x in samples),
                   minimum=min(x[k] for x in samples), maximum=max(x[k] for x in samples)) for k in keys}


def window(a,b):
    sub=[x for x in soak if a <= x["sec"] < b]
    return dict(start_s=a, stop_s=b, samples=len(sub), **{k:mean(x[k] for x in sub) for k in keys})


def power_split(high):
    sub = [s["mhz"] for s in soak if (s["power_w"]>=190)==high]
    return dict(count=len(sub), mean_mhz=mean(sub))


assert math.isclose(r["soak"]["fps"], r["soak"]["calls"]/r["soak"]["seconds"])
evidence["soak"] = dict(**r["soak"], samples=len(soak), sensors=describe(soak),
    junction_ge_C={str(c):sum(x["junction_c"]>=c for x in soak) for c in (80,83,84,85)},
    first_84_s=min(x["sec"] for x in soak if x["junction_c"]>=84),
    ge_190W=power_split(True), lt_190W=power_split(False),
    gt_190W=sum(x["power_w"]>190 for x in soak),
    first_30=window(0,30), last_30=window(90,120), bins=[window(i,i+10) for i in range(0,120,10)])

# Re-score the CPU maps from raw ETH3D ground truth and masks.
cpu_scores = {}
for scene in cpu["scenes"]:
    n = scene["scene"]
    d = WORK / "eth3d/data" / n
    with (d/"disp0GT.pfm").open("rb") as f:
        assert f.readline().strip() == b"Pf"
        w,h = map(int, f.readline().split())
        scale = float(f.readline())
        assert abs(scale) == 1
        gt = np.fromfile(f, "<f4" if scale<0 else ">f4").reshape(h,w)[::-1]
    with Image.open(d/"mask0nocc.png") as f:
        mask = np.isfinite(gt) & (np.asarray(f)==255)
    pred = np.load(REF / (n+".npy"),allow_pickle=False)
    assert np.isfinite(pred).all() and pred.shape == gt.shape
    diff = abs(pred[mask]-gt[mask])
    scores = dict(epe=float(diff.mean()),bad1_percent=100*float((diff>1).mean()),valid_pixels=diff.size)
    assert all(math.isclose(scene[k],v, abs_tol=1e-12) for k,v in scores.items())
    cpu_scores[n] = scores
assert len(cpu_scores) == 27
evidence["cpu_recomputed"] = dict(scenes=len(cpu_scores),valid_pixels=sum(s["valid_pixels"] for s in cpu_scores.values()),
    **{k:mean(x[k] for x in cpu_scores.values()) for k in ("epe","bad1_percent")})

historic = {x["name"]:x for x in old["configs"]}
modes = {}
deltas = []
for conf in r["configs"]:
    mode = conf["name"]
    baseline = historic[mode]
    prev = {x["scene"]:x for x in baseline["scenes"]}
    scenes = conf["scenes"]
    assert set(prev) == set(cpu_scores) == {s["scene"] for s in scenes}
    for s in scenes:
        assert s["valid_pixels"] == cpu_scores[s["scene"]]["valid_pixels"]
        assert all(s[k] == prev[s["scene"]][k] for k in ("valid_pixels","epe","bad1_percent"))
    peak = max(scenes, key=lambda s:s["vs_cpu"]["max_abs"])
    m = dict(scene_matches=len(scenes), epe=mean(s["epe"] for s in scenes),
        bad1_percent=mean(s["bad1_percent"] for s in scenes),
        mean_scene_mae_cpu_px=mean(s["vs_cpu"]["mae"] for s in scenes),
        largest_error_scene=peak["scene"],peak_vs_cpu=peak["vs_cpu"], timings={})
    for z in conf["times"]:
        h,w = z["height"],z["width"]
        prior, = (s for s in baseline["timings"] if (s["height"],s["width"])==(h,w))
        dt = 100*(z["median_ms"]/prior["median_ms"]-1)
        if mode.endswith("_nchw"):
            deltas.append(dt)
        assert math.isclose(z["fps"], z["calls"]/z["seconds"])
        m["timings"][f"{h}x{w}"] = dict(median_ms=z["median_ms"],fps=z["fps"],old_ms=prior["median_ms"],delta_pct=dt)
    modes[mode] = m
assert len(modes)==6 and len(deltas)==12
evidence["modes"] = modes
evidence["short_tests"] = dict(timed_forwards=sum(s["calls"] for c in r["configs"] for s in c["times"]),
    nchw_latency_delta_pct=dict(min=min(deltas),median=median(deltas),max=max(deltas)))
evidence["layers"] = {}
for phase in ("replay","convs"):
    blocks = r[phase]
    assert len({(s["tag"],s["mode"]) for s in blocks}) == 24
    assert all(s["seconds"] >= (2 if phase=="replay" else 1.5) for s in blocks)
    assert [n for _,n in phases if n.startswith(phase+"_")]==[phase+"_"+s["tag"]+"_"+s["mode"] for s in blocks]
    item, = (s for s in blocks if s["tag"]=="pointwise_expand" and s["mode"]=="fp32_nchw")
    assert item["input"]==[1,80,48,156] and item["weight"]==[160,80,1,1]
    evidence["layers"][phase] = dict(calls=sum(x["calls"] for x in blocks),
        partial_calls=sum(x["calls"] for x in blocks if x["tag"]=="partial_3x3"),
        fp32_expand=item, peak_relative_l2={p:max(x["cpu"]["relative_l2"] for x in blocks if x["mode"].startswith(p))
                                           for p in ("fp32","amp")})
evidence["pointwise_vs_fp64"] = r["pointwise"]
evidence["synthetic"] = r["synthetic"]

# Align the last instrumented phase of the failed run to the new replay.
old_prefix = HERE.parent / "mi50-ecc-guard-workload.log"
history = old_prefix.read_text().splitlines()
assert history[-1].endswith("START pointwise_expand fp32_nchw")
failed_at = stamp(history[-1].split()[0])
prior_kernel = [json.loads(s) for s in (HERE.parent / "mi50-ecc-guard-kernel.jsonl").read_text().splitlines()]
fault = next(int(s["realtime_usec"])/1e6 for s in prior_kernel if "Send SIGBUS" in s["message"])
prior_keys = {"watts":"power_w", "busy":"gpu_busy_percent", "mhz":"mhz",
              "memory_c":"memory_c", "junction_c":"junction_c"}
with (HERE.parent / "mi50-ecc-guard-telemetry.csv").open() as file:
    previous = [{k:float(s[j]) for j,k in prior_keys.items()} for s in csv.DictReader(file)
                if failed_at <= stamp(s["utc"]) < fault]
current = [s for s in rows if s["phase"]=="replay_pointwise_expand_fp32_nchw"]
evidence["pointwise_windows"] = dict(
    prior_start_to_sigbus_s=fault-failed_at, prior_samples=len(previous), prior=describe(previous),
    protected_samples=len(current),protected=describe(current))
(RUN/"evidence.json").write_text(json.dumps(evidence,indent=2,allow_nan=False)+"\n")
series = [[round(x["sec"],3)]+[x[k] for k in keys] for x in soak]
(RUN/"soak.json").write_text(json.dumps(series,allow_nan=False,separators=(",",":"))+"\n")
print("Audit passed. CPU scores, sample guards, prior results, EEPROM and journal checked.")
