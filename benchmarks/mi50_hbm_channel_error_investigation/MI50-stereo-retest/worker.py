"""Internal LAS2-S validation worker, launched by guard.py. No standalone GPU mode."""

import copy
import json
import os
import runpy
import socket
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
if __name__ != "__main__":
    raise SystemExit("Internal worker")
CPU = sys.argv[1:] == ["--cpu-rehearsal"]
if CPU:
    if Path("/dev/kfd").exists() or Path("/dev/dri").exists():
        raise SystemExit("Use a GPU-isolated CPU environment")
    os.environ.update(
        ROCR_VISIBLE_DEVICES="", HIP_VISIBLE_DEVICES="", CUDA_VISIBLE_DEVICES=""
    )
    folder = HERE / "rehearsal"
    folder.mkdir(exist_ok=True)
else:
    if len(sys.argv) != 3:
        raise SystemExit("Run python3 -IB guard.py run")
    folder = Path(sys.argv[1]).resolve()
    if folder.parent != HERE / "runs" or os.geteuid() == 0:
        raise SystemExit("Invalid worker invocation")
    from boot import T

    T["module_identity"](True)
    T["check_trial_parameters"](T["read"](Path("/proc/cmdline")).split())
    T["check_journal"](True)
    pipe = socket.socket(fileno=int(sys.argv[2]))
    pipe.settimeout(5)
    if pipe.recv(1) != b".":
        raise SystemExit("Missing guard")
    pipe.setblocking(False)
last = time.monotonic()


def gate():
    global last
    if CPU:
        return
    while True:
        try:
            data = pipe.recv(4096)
        except BlockingIOError:
            break
        if not data or data.strip(b"."):
            raise RuntimeError("Guard stopped")
        last = time.monotonic()
    if time.monotonic() - last > 3:
        raise RuntimeError("Telemetry heartbeat lost")


def phase(label):
    gate()
    tmp = folder / "next-phase"
    tmp.write_text(label)
    tmp.replace(folder / "phase")
    print(time.time_ns(), label, flush=True)


os.environ.pop("HSA_OVERRIDE_GFX_VERSION", None)
os.environ.pop("HIP_TRACE_API", None)
os.environ.update(
    HSA_ENABLE_SDMA="0",
    HSA_ENABLE_INTERRUPT="0",
    ROCBLAS_TENSILE_LIBPATH="/opt/rocm/lib/rocblas/library",
)
# Load the pinned model dependencies and set CPU threading before torch.
import assets as a

# isort: split
import numpy as np
import torch
from torch import nn

from assets import need

cpu = json.loads((HERE / "cpu-reference.json").read_text())
need(
    a.sources() == cpu["sources"],
    "Checkpoint, model code or test images differ from CPU reference",
)
need(
    all(a.sha(a.REF / name) == sha for name, sha in cpu["references"].items())
    and len(cpu["references"]) == 32,
    "CPU reference changed",
)
need(
    torch.__version__ == a.HISTORY["environment"]["torch"]
    and torch.version.hip == a.HISTORY["environment"]["hip"],
    "Different PyTorch/HIP version",
)
gate()
if CPU:
    device = torch.device("cpu")
    print("CPU REHEARSAL. Short LAS2-S FP32 checks. No ROCm timings or AMP claims.")
else:
    matches = [
        i
        for i in range(torch.cuda.device_count())
        if torch.cuda.get_device_properties(i).gcnArchName.startswith("gfx906")
    ]
    need(len(matches) == 1, "Expected a single visible gfx906")
    device = torch.device("cuda", matches[0])
    torch.cuda.set_device(device)
    need(
        torch.cuda.get_device_properties(device).gcnArchName
        == a.HISTORY["environment"]["arch"],
        "Architecture or ECC mode changed",
    )
torch.manual_seed(17)
report = dict(
    platform="CPU rehearsal" if CPU else "MI50",
    complete=False,
    checkpoint=a.HASH,
    torch=torch.__version__,
    hip=torch.version.hip,
    batch=1,
    max_disp=192,
    pointwise=[],
    smoke={},
    configs=[],
    replay=[],
    convs=[],
    synthetic={},
)


def save():
    temp = folder / "results.tmp"
    temp.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    temp.replace(folder / "results.json")


def sync():
    if not CPU:
        torch.cuda.synchronize(device)
    gate()


def autocast(amp):
    return torch.amp.autocast("cuda", enabled=amp and not CPU, dtype=torch.float16)


def check_finite(y):
    gate()
    need(torch.isfinite(y).all().item(), "Nonfinite tensor")
    gate()


def stats(times, elapsed):
    return dict(
        calls=len(times),
        seconds=elapsed,
        median_ms=statistics.median(times),
        p95_ms=sorted(times)[int((len(times) - 1) * 0.95)],
        mean_ms=statistics.mean(times),
        fps=len(times) / elapsed,
    )


def timed(fn, seconds=0, count=0, interval=0):
    times = []
    start = time.perf_counter()
    while not times or (
        not CPU and (len(times) < count or time.perf_counter() - start < seconds)
    ):
        gate()
        t = time.perf_counter()
        y = fn()
        sync()
        times.append(1000 * (time.perf_counter() - t))
        if interval and len(times) % interval == 0:
            check_finite(y)
            if len(times) % 500 == 0:
                compare_map(
                    y[0, 0].float().cpu().numpy(), a.REF / "timing-384x1248.npy", False
                )
    elapsed = time.perf_counter() - start
    check_finite(y)
    return y, stats(times, elapsed)


def compare_map(pred, path, amp):
    ref = np.load(path, allow_pickle=False)
    need(np.isfinite(pred).all() and pred.shape == ref.shape, "Invalid disparity")
    err = np.abs(pred - ref)
    out = dict(
        mae=float(err.mean()),
        max_abs=float(err.max()),
        bad1_percent=float(100 * (err > 1).mean()),
    )
    need(
        out["mae"] <= (0.25 if amp else 0.01), "CPU disparity disagreement " + str(out)
    )
    return out


def cool():
    if CPU:
        return
    phase("cooldown")
    (hw,) = (T["DEV"] / "hwmon").glob("hwmon*")
    start = time.monotonic()
    while int((hw / "temp2_input").read_text()) > 50000:
        gate()
        need(time.monotonic() - start < 120, "Cooling timeout")
        time.sleep(0.5)


def fuse(model):
    n = sum(fuse(m) for m in model.children())
    if isinstance(model, nn.Sequential):
        keys = list(model._modules)
        for first, second in zip(keys, keys[1:]):
            x, y = model._modules[first], model._modules[second]
            if (
                isinstance(x, nn.Conv2d)
                and isinstance(y, nn.BatchNorm2d)
                and x.out_channels == y.num_features
            ):
                model._modules[first] = torch.nn.utils.fusion.fuse_conv_bn_eval(x, y)
                model._modules[second] = nn.Identity()
                n += 1
    return n


def predict(net, imgs, amp=False):
    gate()
    with autocast(amp):
        y = net(*imgs, max_disp=192, test_mode=True)
    need(tuple(y.shape) == (1, 1, *imgs[0].shape[-2:]), "Wrong output shape")
    return y


def checked_layer_output(y, ref, amp):
    pred = y.detach().float().cpu().numpy()
    need(pred.shape == ref.shape and np.isfinite(pred).all(), "Invalid layer output")
    err = np.abs(pred - ref)
    rel = float(np.linalg.norm(err.ravel()) / max(np.linalg.norm(ref.ravel()), 1e-12))
    row = dict(mae=float(err.mean()), max_abs=float(err.max()), relative_l2=rel)
    need(rel <= (0.04 if amp else 0.001), "Large layer disagreement " + str(row))
    return row


@torch.inference_mode()
def smoke(net):
    layer = copy.deepcopy(net.get_submodule(a.LAYER)).to(device)
    for idx in range(2):
        phase("pointwise_reference_" + str(idx))
        with np.load(a.REF / f"layer-{idx}.npz", allow_pickle=False) as saved:
            x = torch.from_numpy(saved["x"]).to(device)
            gate()
            y = layer(x)
            sync()
            ref = saved["ref"]
            row = checked_layer_output(y, ref, False)
            np.testing.assert_allclose(
                y.float().cpu().numpy(), ref, atol=1e-3, rtol=1e-4
            )
            phase("pointwise_finite_" + str(idx))
            check_finite(y)
            report["pointwise"].append(row)
            save()
    phase("single_pair_fp32")
    pair = a.pair(a.SCENES[0], (384, 1248), device)
    model = copy.deepcopy(net).to(device)
    out = predict(model, pair)
    sync()
    check_finite(out)
    report["smoke"] = compare_map(
        out[0, 0].cpu().numpy(), a.REF / "timing-384x1248.npy", False
    )
    save()


def attach(net, captured):
    def hook(name):
        def capture(m, args):
            k = tuple(m.kernel_size)
            tag = None
            if "partial_conv3" in name:
                tag = "partial_3x3"
            elif k == (1, 1) and m.in_channels >= 48 and m.out_channels >= 96:
                tag = "pointwise_expand"
            elif k == (1, 21) and m.groups == m.in_channels:
                tag = "depthwise_1x21"
            elif k == (3, 3) and m.in_channels >= 48 and m.out_channels >= 96:
                tag = "downsample_3x3"
            elif k == (3, 3) and m.in_channels in (3, 16):
                tag = "stem_3x3" if m.in_channels == 3 else "stem_16_3x3"
            if tag and tag not in captured:
                captured[tag] = (
                    name,
                    copy.deepcopy(m).eval(),
                    args[0].detach().clone(),
                )

        return capture

    return [
        m.register_forward_pre_hook(hook(n))
        for n, m in net.named_modules()
        if isinstance(m, nn.Conv2d)
    ]


@torch.inference_mode()
def layers(captured, kind):
    need(
        list(captured)
        == [
            "partial_3x3",
            "pointwise_expand",
            "downsample_3x3",
            "depthwise_1x21",
            "stem_3x3",
            "stem_16_3x3",
        ]
        and captured["pointwise_expand"][0] == a.LAYER,
        "Captured layers differ from failing workload",
    )
    for tag, (name, module, x) in captured.items():
        # CPU arithmetic uses the same captured activations, independent of GPU convolution.
        gate()
        cpu_ref = copy.deepcopy(module).cpu()(x.float().cpu().contiguous()).numpy()
        for mode in [
            "fp32_nchw",
            "amp_nchw",
            "fp32_channels_last",
            "amp_channels_last",
        ]:
            if kind == "convs":
                cool()
            phase(kind + "_" + tag + "_" + mode)
            amp = mode.startswith("amp")
            fmt = (
                torch.channels_last
                if mode.endswith("channels_last")
                else torch.contiguous_format
            )
            inp = x.contiguous(memory_format=fmt)
            conv = copy.deepcopy(module)
            if fmt == torch.channels_last:
                conv = conv.to(memory_format=fmt)

            def call():
                with autocast(amp):
                    return conv(inp)

            if kind == "convs":
                ref = module(x.contiguous()).float()
                sync()
                for _ in range(1 if CPU else 5):
                    gate()
                    call()
                sync()
            y, row = timed(call, seconds=2 if kind == "replay" else 1.5)
            row.update(
                tag=tag,
                layer=name,
                mode=mode,
                input=list(x.shape),
                weight=list(module.weight.shape),
                cpu=checked_layer_output(y, cpu_ref, amp),
            )
            if kind == "convs":
                diff = (y.float() - ref).abs()
                row.update(
                    mae_vs_fp32=float(diff.mean()), max_abs_vs_fp32=float(diff.max())
                )
            report[kind].append(row)
            save()


@torch.inference_mode()
def replay(net):
    phase("capture_previously_failing_sequence")
    scene = a.SCENES[0]
    # The original guarded replay used the permuted input without an explicit NCHW copy.
    imgs = a.pair(scene, (384, 1248), device, True)
    captured = {}
    handles = attach(net, captured)
    out = predict(net, imgs)
    sync()
    for h in handles:
        h.remove()
    check_finite(out)
    layers(captured, "replay")


@torch.inference_mode()
def accuracy(net, info, old, amp, last):
    previous = {s["scene"]: s for s in old["scenes"]}
    for scene in a.SCENES[:1] if CPU else a.SCENES:
        phase(info["name"] + "_eth3d_" + scene.name)
        imgs, crop = a.pair(scene, device=device, last=last)
        out = predict(net, imgs, amp)
        sync()
        check_finite(out)
        pred = out[0, 0].float().cpu().numpy()[crop]
        row = a.quality(scene, pred)
        row["vs_cpu"] = compare_map(pred, a.REF / (scene.name + ".npy"), amp)
        base = previous[scene.name]
        need(row["valid_pixels"] == base["valid_pixels"], "Mask mismatch")
        row.update(
            delta_epe=row["epe"] - base["epe"],
            delta_bad1_pp=row["bad1_percent"] - base["bad1_percent"],
        )
        info["scenes"].append(row)
        save()
        need(
            abs(row["delta_epe"]) <= 0.02 and abs(row["delta_bad1_pp"]) <= 0.2,
            "Scene outside historical screen " + scene.name,
        )
    if not CPU:
        avg = a.summary(info["scenes"])
        avg.update(
            delta_epe=avg["epe"] - old["accuracy"]["mean_scene_epe"],
            delta_bad1_pp=avg["bad1_percent"]
            - old["accuracy"]["mean_scene_bad1_percent"],
        )
        info["accuracy"] = avg
        save()
        need(
            abs(avg["delta_epe"]) <= 0.005 and abs(avg["delta_bad1_pp"]) <= 0.05,
            "Macro metrics outside screen",
        )


@torch.inference_mode()
def benchmark(base):
    captured = {}
    for i, old in enumerate(a.HISTORY["configs"]):
        cool()
        name = old["name"]
        amp, last = old["amp"], old["channels_last_model_and_input"]
        net = copy.deepcopy(base)
        fused = fuse(net) if old["fused_sequential_conv_bn_pairs"] else 0
        need(fused == old["fused_sequential_conv_bn_pairs"], "Fusion count changed")
        if last:
            net = net.to(memory_format=torch.channels_last)
        info = dict(name=name, times=[], scenes=[], fused_pairs=fused)
        report["configs"].append(info)
        for h, w in a.SHAPES:
            cool()
            label = f"{name}_{h}x{w}"
            phase(label + "_warmup")
            imgs = a.pair(a.SCENES[0], (h, w), device, last)
            handles = attach(net, captured) if i == 0 and w == 1248 else []
            for _ in range(1 if CPU else 3):
                predict(net, imgs, amp)
                sync()
            for hook in handles:
                hook.remove()
            phase(label + "_timing")
            out, row = timed(lambda net=net: predict(net, imgs, amp), seconds=5)
            row.update(
                height=h,
                width=w,
                vs_cpu=compare_map(
                    out[0, 0].float().cpu().numpy(), a.REF / f"timing-{h}x{w}.npy", amp
                ),
            )
            baseline = next(
                t for t in old["timings"] if (t["height"], t["width"]) == (h, w)
            )
            if not CPU:
                row.update(
                    old_ms=baseline["median_ms"],
                    delta_percent=100 * (row["median_ms"] / baseline["median_ms"] - 1),
                )
            info["times"].append(row)
            save()
        accuracy(net, info, old, amp, last)
        del net
    layers(captured, "convs")


def synthetic():
    old = runpy.run_path(str(HERE.parents[1] / "mi50_stereo/mi50_stereo_bench.py"))
    tiny = old["TinyStereo"]
    torch.manual_seed(17)
    runs = report["synthetic"]

    def test(name, fn):
        phase(name)
        with torch.inference_mode():
            y = fn()
            sync()
            check_finite(y)
            for _ in range(1 if CPU else 5):
                gate()
                fn()
            sync()
            return timed(fn, count=15)

    with torch.inference_mode():
        x = torch.randn(1, 8, 24, 96, 160, device=device, dtype=torch.float16)
        conv = nn.Conv3d(8, 16, 3, padding=1).eval().to(device, dtype=torch.float16)
        name = "cost_volume_conv3d_fp16"
        y, runs[name] = test(name, lambda: conv(x))
        need(tuple(y.shape) == (1, 16, 24, 96, 160), "Cost volume mismatch")
        save()
        gate()
        left = torch.rand(1, 1, 256, 512, device=device)
        right = torch.zeros_like(left)
        right[..., :-7] = left[..., 7:]
        name = "synthetic_sad_stereo"
        y, runs[name] = test(name, lambda: old["sad"](left, right, 16))
        error = float((y[..., 4:-4, 20:-4].float() - 7).abs().mean())
        need(error < 0.05, "Seven-pixel disparity test failed")
        runs[name]["epe"] = error
        save()
        for dtype in [torch.float16, torch.float32]:
            gate()
            model = tiny().to(device, dtype=dtype).eval()
            x = torch.randn(1, 6, 384, 768, device=device, dtype=dtype)
            name = "tiny_untrained_stereo_cnn_" + (
                "fp16" if dtype == torch.float16 else "fp32"
            )
            y, runs[name] = test(name, lambda: model(x))
            need(tuple(y.shape) == (1, 1, 96, 192), "TinyStereo shape changed")
            save()
    name = "cnn_training_step_fp32"
    phase(name)
    m = tiny().to(device).train()
    optim = torch.optim.Adam(m.parameters(), lr=0.001)
    x = torch.randn(1, 6, 128, 256, device=device)
    target = torch.randn(1, 1, 32, 64, device=device)
    before = m.net[0].weight.detach().clone()

    def step():
        gate()
        optim.zero_grad(set_to_none=True)
        loss = torch.nn.functional.mse_loss(m(x), target)
        gate()
        loss.backward()
        gate()
        optim.step()
        return loss

    check_finite(step())
    delta = float((m.net[0].weight.detach() - before).abs().max())
    need(delta > 0, "No training update")
    for _ in range(1 if CPU else 5):
        step()
    sync()
    y, runs[name] = timed(step, count=10)
    runs[name].update(loss=float(y.detach()), weight_delta=delta)
    save()


@torch.inference_mode()
def soak(net):
    cool()
    phase("soak_warmup")
    imgs = a.pair(a.SCENES[0], (384, 1248), device)
    for _ in range(1 if CPU else 3):
        predict(net, imgs)
    sync()
    phase("soak_fp32_384x1248")
    out, row = timed(lambda: predict(net, imgs), seconds=120, interval=100)
    row.update(
        vs_cpu=compare_map(
            out[0, 0].float().cpu().numpy(), a.REF / "timing-384x1248.npy", False
        )
    )
    report["soak"] = row
    save()


def main():
    phase("strict_load")
    net = a.model()
    smoke(net)
    gate()
    net.to(device)
    replay(net)
    benchmark(net)
    synthetic()
    soak(net)
    sync()
    report["complete"] = True
    save()
    phase("finished")
    (folder / "finished").touch()


main()
