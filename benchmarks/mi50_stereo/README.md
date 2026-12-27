# MI50 / Radeon Pro VII stereo evaluation

Read [CONCLUSION.md](CONCLUSION.md) for the assessment of model speed, accuracy, mixed precision and ARStereo planning.

Measured on 2026-12-27 using PyTorch 2.10.0+rocm7.0, HIP 7.0.51831 and the `gfx906` Radeon Pro VII at PCI 03:00.0. It reports 60 compute units and 17,163,091,968 bytes (15.98 GiB) of VRAM. The project repository describes earlier measurements; the results below were made in this session. All inference times are synchronized, batch 1, warmed-up model forward passes, and exclude loading, image decode, resizing, transfers, visualization and file I/O. Median FPS is 1000 / median milliseconds; it is not whole-application throughput.

## Measured results

| Workload | Result | Details |
|---|---:|---|
| FP16 matrix multiply | 16.40 TFLOP/s | 8192³, 67.05 ms, 15 iterations; FLOPs = 2N³ |
| FP32 matrix multiply | 9.18 TFLOP/s | 8192³, 119.83 ms, 15 iterations |
| FP16 matrix multiply | 9.96 TFLOP/s | 4096³, 13.80 ms; size matters |
| GPU memory copy | 774 GB/s | 256 MiB read + 256 MiB write / time, not measured DRAM transactions |
| FP16 3D convolution | 0.96 TFLOP/s | 1×8×24×96×160 input, 16 output channels, 3³ kernel; counted multiply-add as 2 FLOPs |
| LAS2-S, 384×768 stereo input | 19.54 ms FP32; 18.98 ms mixed FP16 | pretrained, 192-pixel maximum disparity |
| LAS2-S, 384×1248 stereo input | 24.72 ms FP32; 24.89 ms mixed FP16 | pretrained, 192-pixel maximum disparity |
| ETH3D LAS2-S FP32 | 0.3220 px EPE; 3.3437% Bad-1 | 27 scenes, mean of scene means, valid non-occluded pixels |
| ETH3D LAS2-S mixed FP16 | 0.3222 px EPE; 3.3413% Bad-1 | same 27 scenes and averaging |

LAS2-S has 6.6 million parameters in the original paper; the JSON gives the exact parameter count of the loaded implementation. FP16 is autocast mixed precision, not a guarantee that every operation uses FP16. On the 384×1248 example input, the FP16 versus FP32 absolute disparity difference was 0.0091 pixels on average, 0.0682 at the 99th percentile and 0.247 at maximum. The example stereo image was resized nonuniformly to both profile shapes, so those runs measure model execution at those tensor dimensions and make no accuracy claim for the source image. Process peak PyTorch allocated memory during that test was 517 MiB in FP32 and 292 MiB in mixed precision; this is allocator-reported live tensor memory, not total VRAM consumption, reserved memory, or a peak for every possible image.

The ETH3D training split is public and has ground truth; the implementation uses original image dimensions, replicate padding to multiples of 32, the `mask0nocc.png` mask and finite ground-truth disparities. `Bad-1` is the percentage with absolute error > 1 pixel. The published LAS2-S result is 0.32 EPE and 3.34% Bad-1 on ETH3D, rounded, consistent with this test. ETH3D is not the hidden test set and does not characterize reflective/glass-heavy scenes or your own cameras. Inspect the per-scene JSON: terrain and playground scenes have substantially higher errors than some others.

The synthetic tests include an FP16 matmul comparison with a CPU FP32 reference, a known-shift stereo matching check (0.0 px error on its valid synthetic area), an untrained small stereo-shaped CNN forward pass, a 3D cost-volume convolution, and a PyTorch FP32 CNN training step that checks loss and parameter updates. The synthetic SAD and untrained-CNN timings are not trained-model benchmarks and cannot be used to infer ARStereo speed.

**Reliability:** The initial all-in-one microbenchmark process exited with SIGBUS (exit 135) while starting the FP32 CNN after earlier tests passed, and one isolated FP32 retry also exited 135. Two later isolated FP32 runs passed, including a 15-iteration run, as did FP32 training, both LAS2 precisions, and the two complete ETH3D evaluations. The root cause was not determined; do not assume long-run stability from these short tests. JSON written before the crash contains only the completed tests. We did not change drivers, firmware, clock, power caps, or the project's virtual environment.

## Hardware and ARStereo context

The AMD published MI50 specification lists peak 26.5 TFLOP/s FP16, 13.3 FP32, 6.6 FP64, 53 INT8 TOP/s, and 1 TB/s HBM2 bandwidth for the 32 GB SKU; this physical card reports itself as a 16 GiB Radeon Pro VII/gfx906. Its documented 1700 MHz maximum and 60 CUs imply approximately 26.11 FP16 and 13.06 FP32 TFLOP/s with packed FP16 operations and two FLOPs per multiply-add. Peaks assume maximum clocks and fully utilized instructions. Matrix throughput does not predict convolution, matching, interpolation or end-to-end stereo throughput.

The ARStereo paper reports 23.23 “TFLOPs” per Booster-quarter pair, 0.56 seconds and 2.56 GB on an RTX 3090, using the same iteration count as its FoundationStereo comparison. The paper uses 32 inference iterations. Treat the FLOP-count convention and exact input shape as unresolved; the 2.56 GB measurement is not a guarantee of MI50 memory use. Conditionally interpreting that quantity as 23.23×10¹² FLOPs, a peak-only arithmetic lower bound at 26.11 TFLOP/s is 0.89 s; dividing by our best 8192-square FP16 GEMM gives 1.42 s. Neither is a real latency forecast: a network includes memory-bound, non-FP16 and non-matmul operations and may have additional overhead, and the numerator could use a different counting convention. We have not run ARStereo or validated its kernels on gfx906. Measure it with its released weights and your actual resolution and refinement count before promising a frame rate.

For training, the ARStereo paper describes 200,000 optimizer steps, batch 8, 16 refinement iterations, and 3–4 days on four RTX 3090s. That is not an MI50 training estimate. To budget your own run, measure the complete training step with the desired effective batch size (including any gradient accumulation), then multiply by 200,000: 1, 2, or 5 seconds per optimizer step correspond to 2.31, 4.63, or 11.57 days respectively, before validation, checkpointing, data loading, and interruptions. Memory needs and numerical stability must be measured separately.

## Reproduce the tests

The three Python scripts beside this file are self-contained entry points. They discover `gfx906` automatically and configure the rocBLAS Tensile path before importing torch, following the local recipe. They preserve existing `HSA_ENABLE_SDMA` and `HSA_ENABLE_INTERRUPT` values, default both to 0, and unset `HSA_OVERRIDE_GFX_VERSION` and `HIP_TRACE_API`. Read the scripts and adapt those choices to your machine. They do not require activating the venv. Run on the host with access to `/dev/kfd` and `/dev/dri/render*` and membership in `render`/`video` as appropriate.

```bash
PY=../../.venv/bin/python
$PY mi50_stereo_bench.py --output microbench.json
$PY mi50_stereo_bench.py --tests fp16_matmul,fp32_matmul --matmul-size 8192 --output matmul_8192.json
```

Run the scripts from their containing directory, or replace each script filename with its path. To reproduce the LAS2-S tests, get the reference code, small checkpoint, and minimal dependencies in a scratch directory, leaving the existing torch environment untouched. The checked revision was `9976f49e2fd31874fd1d14b68695d74ad178c957`; checkpoint SHA-256 was `dda5ad5495710466f7e5c5a2dff395223893ef68a17d57d88e7ea7dfbb9d08e1`. The dependency installation below intentionally uses `--no-deps` to avoid replacing or downloading PyTorch; versions are the ones used for this evaluation. A Hugging Face hub `httpcore2` import warning appeared during initialization but did not stop the tests.

```bash
PY="$(realpath ../../.venv/bin/python)"
SCRATCH="$(mktemp -d)"
git clone https://github.com/TomTomTommi/LiteAnyStereo.git "$SCRATCH/LiteAnyStereo"
git -C "$SCRATCH/LiteAnyStereo" checkout 9976f49e2fd31874fd1d14b68695d74ad178c957
mkdir -p "$SCRATCH/LiteAnyStereo/checkpoints"
curl -L --fail -o "$SCRATCH/LiteAnyStereo/checkpoints/LAS2_S.pth" https://huggingface.co/tomtomtommi/LiteAnyStereoV2/resolve/main/LAS2_S.pth
uv pip install --python "$PY" --target "$SCRATCH/deps" --no-deps 'timm==1.0.22' 'scipy==1.17.1' 'safetensors==0.8.0' 'huggingface_hub==2.8.0' 'pyyaml==6.0.5' 'tqdm==4.70.2' 'requests==2.34.2' 'httpx==0.29.0' 'packaging==26.4' 'filelock==4.7.0' 'fsspec==2026.9.0' 'typing_extensions==4.16.0' 'charset_normalizer==3.5.3' 'idna==3.22' 'certifi==2026.11.20' 'urllib3==2.8.1' 'httpcore==1.0.9' 'h11==0.16.0' 'anyio==4.16.0' 'sniffio==1.3.1'
```

Run the next command from this directory. The first PNG in the repository is used as a timing input; its name is resolved at runtime so the notes do not record device-specific filenames.

```bash
PYTHONPATH="$SCRATCH/deps" "$PY" las2_pretrained_bench.py \
  --repo "$SCRATCH/LiteAnyStereo" \
  --checkpoint "$SCRATCH/LiteAnyStereo/checkpoints/LAS2_S.pth" \
  --image "$(find "$SCRATCH/LiteAnyStereo/assets" -maxdepth 1 -type f -name '*.png' -print -quit)" \
  --height 384 --width 1248 --output las2_384x1248.json --disparity disparity.npy
```

For ETH3D, download and extract the two public archives so each scene folder contains `im0.png`, `im1.png`, `disp0GT.pfm`, and `mask0nocc.png`. The [ETH3D page](https://www.eth3d.net/datasets) documents terms and data. With `7z` installed:

```bash
mkdir -p "$SCRATCH/eth3d"
curl -L --fail -o "$SCRATCH/eth3d/images.7z" https://www.eth3d.net/data/two_view_training.7z
curl -L --fail -o "$SCRATCH/eth3d/gt.7z" https://www.eth3d.net/data/two_view_training_gt.7z
7z x "$SCRATCH/eth3d/images.7z" -o"$SCRATCH/eth3d/data"
7z x "$SCRATCH/eth3d/gt.7z" -o"$SCRATCH/eth3d/data"
PYTHONPATH="$SCRATCH/deps" "$PY" las2_eth3d_eval.py --repo "$SCRATCH/LiteAnyStereo" \
  --checkpoint "$SCRATCH/LiteAnyStereo/checkpoints/LAS2_S.pth" --data "$SCRATCH/eth3d/data" --output eth3d_fp32.json
PYTHONPATH="$SCRATCH/deps" "$PY" las2_eth3d_eval.py --repo "$SCRATCH/LiteAnyStereo" \
  --checkpoint "$SCRATCH/LiteAnyStereo/checkpoints/LAS2_S.pth" --data "$SCRATCH/eth3d/data" --output eth3d_amp.json --amp
```

### Sources

- [AMD accelerator specifications](https://www.amd.com/en/products/specifications/accelerators.html)
- [LAS2 paper and benchmark tables](https://arxiv.org/html/2606.24457)
- [Lite Any Stereo implementation and model checkpoints](https://github.com/TomTomTommi/LiteAnyStereo)
- [ARStereo paper](https://arxiv.org/html/2612.21621), especially sections 4.1 and A.3
- [ARStereo reference implementation and released checkpoints](https://github.com/alexxx-yyer/ARStereo)
- [OpenStereo multi-model benchmarking framework](https://github.com/XiandaGuo/OpenStereo)
