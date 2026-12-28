"""Generate reference data while ROCm device nodes are hidden."""

import json
import os
import sys
from pathlib import Path

if Path("/dev/kfd").exists() or Path("/dev/dri").exists():
    raise SystemExit("CPU reference requires isolated devices")
os.environ.update(
    ROCR_VISIBLE_DEVICES="", HIP_VISIBLE_DEVICES="", CUDA_VISIBLE_DEVICES=""
)
os.umask(0o077)
sys.path.insert(0, str(Path(__file__).resolve().parent))
# Load the pinned model dependencies and set CPU threading before torch.
import assets as a

# isort: split
import numpy as np
import torch


@torch.inference_mode()
def main():
    a.REF.mkdir(mode=0o700, exist_ok=False)
    report = dict(
        scope="CPU only",
        torch=torch.__version__,
        sources=a.sources(),
        scenes=[],
        pointwise=[],
    )
    net = a.model()
    seen = []

    def capture(mod, args, y):
        seen.append((args[0].clone().contiguous(), y.clone()))

    for shape in a.SHAPES:
        if shape == (384, 1248):
            hook = net.get_submodule(a.LAYER).register_forward_hook(capture)
        out = net(*a.pair(a.SCENES[0], shape), max_disp=192, test_mode=True)
        a.need(
            out.device.type == "cpu"
            and torch.isfinite(out).all()
            and list(out.shape) == [1, 1, *shape],
            "CPU model output invalid",
        )
        np.save(a.REF / f"timing-{shape[0]}x{shape[1]}.npy", out[0, 0].numpy())
        if shape == (384, 1248):
            hook.remove()
    a.need(len(seen) == 2, "Expected both views")
    layer = net.get_submodule(a.LAYER)
    a.need(
        layer.bias is None and list(layer.weight.shape) == [160, 80, 1, 1],
        "Unexpected layer",
    )
    for i, (x, y) in enumerate(seen):
        a.need(
            list(x.shape) == [1, 80, 48, 156] and torch.equal(y, layer(x)),
            "CPU pointwise mismatch",
        )
        ref = np.einsum(
            "oc,nchw->nohw",
            layer.weight[:, :, 0, 0].numpy(),
            x.numpy(),
            dtype=np.float64,
            optimize=False,
        )
        err = np.abs(y.numpy() - ref)
        a.need(np.isfinite(err).all() and err.max() < 0.001, "CPU FP64 discrepancy")
        report["pointwise"].append(
            dict(view=i, max_abs=float(err.max()), mean_abs=float(err.mean()))
        )
        np.savez(a.REF / f"layer-{i}.npz", x=x.numpy(), ref=ref)
    for scene in a.SCENES:
        imgs, crop = a.pair(scene)
        pred = net(*imgs, max_disp=192, test_mode=True)[0, 0].numpy()[crop]
        row = a.quality(scene, pred)
        report["scenes"].append(row)
        np.save(a.REF / (scene.name + ".npy"), pred)
        print(row, flush=True)
    report["macro"] = a.summary(report["scenes"])
    report["references"] = {p.name: a.sha(p) for p in sorted(a.REF.iterdir())}
    a.need(len(report["references"]) == 32, "Missing CPU reference")
    (a.HERE / "cpu-reference.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report["macro"], report["pointwise"])


if __name__ == "__main__":
    main()
