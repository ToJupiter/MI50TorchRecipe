"""Build a short comparison from a completed guarded run."""

import csv
import json
import statistics
import sys
from pathlib import Path


def render(run):
    receipt = json.loads((run / "guard.json").read_text())
    r = json.loads((run / "results.json").read_text())
    if (
        receipt["result"] != "PASS"
        or r["platform"] != "MI50"
        or r["complete"] is not True
    ):
        raise ValueError("Run did not pass. Preserve raw logs.")
    with (run / "telemetry.csv").open() as f:
        telemetry = list(csv.DictReader(f))

    def mean(rows, k):
        return f"{statistics.mean(float(x[k]) for x in rows):.1f}" if rows else "—"

    lines = [
        "# MI50 protected boot • stereo rerun",
        "",
        "All bounded checks passed. A longer deployment and independent validation of scientific results remain separate decisions.",
        "",
        "LAS2-S • batch 1 • max disparity 192 • 190 W cap • 27 ETH3D training scenes per configuration. Each timing block used a resized resident pair. Accuracy used the native images. The old comparison run later ended with a memory error.",
        "",
        "## Speed, accuracy and telemetry",
        "",
        "| Mode | H × W | Median ms | Old ms | Δ time % | FPS | MHz | W | EPE px | Bad-1 % | Δ EPE px | Δ Bad-1 pp |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for config in r["configs"]:
        a = config["accuracy"]
        for row in config["times"]:
            n = config["name"]
            shape = f"{row['height']}x{row['width']}"
            samples = [v for v in telemetry if v["phase"] == f"{n}_{shape}_timing"]
            lines.append(
                f"| {n} | {shape} | {row['median_ms']:.3f} | {row['old_ms']:.3f} | {row['delta_percent']:+.2f} | {row['fps']:.2f} | {mean(samples, 'mhz')} | {mean(samples, 'power_w')} | {a['epe']:.6f} | {a['bad1_percent']:.4f} | {a['delta_epe']:+.6f} | {a['delta_bad1_pp']:+.4f} |"
            )
    soak = r["soak"]
    block = [v for v in telemetry if v["phase"] == "soak_fp32_384x1248"]
    lines += [
        "",
        "## Sustained FP32 forward",
        "",
        f"{soak['calls']} frames in {soak['seconds']:.2f} s, {soak['fps']:.2f} FPS and {soak['median_ms']:.3f} ms median. The soak averaged {mean(block, 'mhz')} MHz and {mean(block, 'power_w')} W across {len(block)} samples. Elapsed time includes periodic checks.",
        "",
        f"Whole-run peak sampled junction and HBM temperatures were {max(float(v['junction_c']) for v in telemetry):.1f} and {max(float(v['memory_c']) for v in telemetry):.1f} °C. Telemetry can miss short events. Δ values use the earlier short GPU runs. Positive time changes mean slower forwards.",
        "",
        "## Previously failing sequence",
        "",
        "| Layer | Mode | Repeated calls | Mean ms | Relative L2 vs CPU |",
        "|---|---|---:|---:|---:|",
    ]
    for c in r["replay"]:
        lines.append(
            f"| {c['tag']} | {c['mode']} | {c['calls']} | {c['mean_ms']:.5f} | {c['cpu']['relative_l2']:.6g} |"
        )
    lines += [
        "",
        "[Full results](results.json) · [Telemetry](telemetry.csv) · [Guard status](guard.json)",
    ]
    (run / "comparison.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    render(Path(sys.argv[1]))
