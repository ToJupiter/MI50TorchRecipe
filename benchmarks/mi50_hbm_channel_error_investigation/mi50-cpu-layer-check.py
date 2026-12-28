#!/usr/bin/env python3
"""Replay LAS2-S on CPU with the original assets. Requires isolated /dev (see report)."""

import hashlib
import json
import os
import sys
from pathlib import Path

if Path("/dev/kfd").exists() or Path("/dev/dri").exists():
    raise SystemExit(
        "Refusing to run with GPU device nodes visible. Use the documented CPU sandbox."
    )
os.environ.update(
    HF_HUB_OFFLINE="1",
    ROCR_VISIBLE_DEVICES="",
    HIP_VISIBLE_DEVICES="",
    CUDA_VISIBLE_DEVICES="",
    OMP_NUM_THREADS="4",
    OPENBLAS_NUM_THREADS="1",
)
work = Path(sys.argv[1]).resolve()
repo = work / "LiteAnyStereo"
sys.path[:0] = [str(work / "deps311"), str(repo)]
from contextlib import redirect_stdout

import numpy as np
import torch
from PIL import Image
from torch.utils._python_dispatch import TorchDispatchMode

with redirect_stdout(sys.stderr):
    from core.models import build_model, load_model_weights

layer = "fnet.backbone.stages_1.blocks.0.mlp.0"
ckpt = repo / "checkpoints/LAS2_S.pth"
digest = hashlib.sha256(ckpt.read_bytes()).hexdigest()
if digest != "dda5ad5495710466f7e5c5a2dff395223893ef68a17d57d88e7ea7dfbb9d08e1":
    raise SystemExit("Checkpoint differs from the benchmark.")
scene = sorted((work / "eth3d/data").glob("*/disp0GT.pfm"))[0].parent


def image(name):
    with Image.open(scene / name) as im:
        rgb = im.convert("RGB").resize((1248, 384), Image.Resampling.BILINEAR)
        return torch.from_numpy(np.asarray(rgb).copy()).permute(2, 0, 1)[None].float()


class Trace(TorchDispatchMode):
    def __init__(self):
        self.ops = []

    def __torch_dispatch__(self, op, types, args=(), kwargs=None):
        y = op(*args, **(kwargs or {}))
        self.ops.append(
            dict(
                op=str(op), result_bytes=y.nbytes if isinstance(y, torch.Tensor) else 0
            )
        )
        return y


def main():
    m = build_model("las2", fnet_pretrained=False, model_size="s", max_disp=192).eval()
    load_model_weights(
        m, torch.load(ckpt, map_location="cpu", weights_only=True), strict=True
    )
    target = m.get_submodule(layer)
    seen = []

    def capture(module, args, y):
        seen.append((args[0].clone(), y.clone()))

    h = target.register_forward_hook(capture)
    with torch.inference_mode():
        disp = m(image("im0.png"), image("im1.png"), max_disp=192, test_mode=True)
        h.remove()
        assert (
            len(seen) == 2 and disp.device.type == "cpu" and torch.isfinite(disp).all()
        )
        rows = []
        for i, (x, expected) in enumerate(seen):
            x = x.contiguous()
            w = target.weight
            assert list(x.shape) == [1, 80, 48, 156] and list(w.shape) == [
                160,
                80,
                1,
                1,
            ]
            y = target(x)
            with Trace() as tr:
                finite = torch.isfinite(y).all().item()
            # Explicit 80-term double-precision contraction, independent of ATen conv/GEMM.
            ref = np.einsum(
                "oc,nchw->nohw",
                w[:, :, 0, 0].numpy(),
                x.numpy(),
                dtype=np.float64,
                optimize=False,
            )
            if target.bias is not None:
                ref += target.bias.numpy().reshape(1, -1, 1, 1)
            residual = np.abs(y.numpy() - ref)
            assert finite and torch.equal(y, expected) and np.isfinite(ref).all()
            rows.append(
                dict(
                    view=("left", "right")[i],
                    x_bytes=x.nbytes,
                    w_bytes=w.nbytes,
                    y_bytes=y.nbytes,
                    output_count=y.numel(),
                    bias=target.bias is not None,
                    flops_excluding_bias=2 * y.numel() * w.shape[1],
                    finite=finite,
                    repeated_cpu_matches=True,
                    max_abs_vs_float64=float(residual.max()),
                    mean_abs_vs_float64=float(residual.mean()),
                    check_ops=tr.ops,
                )
            )
    print(
        json.dumps(
            dict(
                scope="CPU only. No GPU kernel or memory mapping is inferred.",
                torch=torch.__version__,
                checkpoint_sha256=digest,
                scene=scene.name,
                layer=layer,
                full_output_shape=list(disp.shape),
                full_finite=True,
                views=rows,
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
