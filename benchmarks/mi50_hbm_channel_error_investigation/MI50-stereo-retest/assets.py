"""Shared input preparation for the CPU reference and guarded GPU worker."""

import hashlib
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[1] / "work"
REF = WORK / "mi50-stereo-cpu"
REPO = WORK / "LiteAnyStereo"
DATA = WORK / "eth3d/data"
CKPT = REPO / "checkpoints/LAS2_S.pth"
HASH = "dda5ad5495710466f7e5c5a2dff395223893ef68a17d57d88e7ea7dfbb9d08e1"
LAYER = "fnet.backbone.stages_1.blocks.0.mlp.0"
SHAPES = [(384, 768), (384, 1248), (512, 960)]
SCENES = sorted(p.parent for p in DATA.glob("*/disp0GT.pfm"))
HISTORY = json.loads((HERE.parent / "mi50-stereo-real-results.json").read_text())
sys.path[:0] = [str(WORK / "deps311"), str(REPO)]
os.environ.update(
    HF_HUB_OFFLINE="1",
    HF_HUB_DISABLE_TELEMETRY="1",
    OMP_NUM_THREADS="4",
    OPENBLAS_NUM_THREADS="1",
)
import numpy as np
import torch
import torch.nn.functional as F
from core.models import build_model, load_model_weights
from PIL import Image


def need(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sources():
    need(
        len(SCENES) == 27 and SCENES[0].name == "delivery_area_1l", "Wrong ETH3D inputs"
    )
    files = [CKPT, *sorted((REPO / "core").rglob("*.py"))]
    files += [
        scene / f
        for scene in SCENES
        for f in ["im0.png", "im1.png", "mask0nocc.png", "disp0GT.pfm"]
    ]
    return {str(p.relative_to(WORK)): sha(p) for p in files}


def model():
    need(
        sha(CKPT) == HASH == HISTORY["method"]["checkpoint_sha256"],
        "LAS2-S checkpoint mismatch",
    )
    net = build_model("las2", fnet_pretrained=False, model_size="s", max_disp=192)
    load_model_weights(
        net, torch.load(CKPT, map_location="cpu", weights_only=True), strict=True
    )
    return net.eval()


def pair(scene, shape=None, device="cpu", last=False):
    out = []
    for n in ("im0.png", "im1.png"):
        with Image.open(scene / n) as source:
            img = source.convert("RGB")
            if shape:
                img = img.resize(shape[::-1], Image.Resampling.BILINEAR)
            x = (
                torch.from_numpy(np.asarray(img).copy())
                .permute(2, 0, 1)[None]
                .float()
                .to(device)
            )
        out.append(
            x.contiguous(
                memory_format=torch.channels_last if last else torch.contiguous_format
            )
        )
    if shape:
        return out
    h, w = out[0].shape[-2:]
    ph, pw = (-h) % 32, (-w) % 32
    pad = [pw // 2, pw - pw // 2, ph // 2, ph - ph // 2]
    return [F.pad(v, pad, mode="replicate") for v in out], (
        slice(pad[2], pad[2] + h),
        slice(pad[0], pad[0] + w),
    )


def quality(scene, pred):
    with (scene / "disp0GT.pfm").open("rb") as f:
        need(f.readline().strip() == b"Pf", "Bad PFM")
        w, h = map(int, f.readline().split())
        endian = "<" if float(f.readline()) < 0 else ">"
        gt = np.flipud(np.fromfile(f, endian + "f4").reshape(h, w))
    with Image.open(scene / "mask0nocc.png") as im:
        mask = (np.asarray(im) == 255) & np.isfinite(gt)
    need(
        mask.any() and pred.shape == gt.shape and np.isfinite(pred).all(),
        "Invalid disparity or mask",
    )
    err = np.abs(pred[mask] - gt[mask])
    return dict(
        scene=scene.name,
        valid_pixels=int(mask.sum()),
        epe=float(err.mean()),
        bad1_percent=float(100 * (err > 1).mean()),
    )


def summary(rows):
    need(len(rows) == 27, "Incomplete scene set")
    return {k: float(np.mean([r[k] for r in rows])) for k in ("epe", "bad1_percent")}
