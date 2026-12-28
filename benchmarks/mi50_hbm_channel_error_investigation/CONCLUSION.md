# Earlier performance conclusion

**Update — 28 December 2026.** [Protected GNOME login and stereo validation passed on separate boots](RECOVERY.md). Keep the MI50 idle on the stock driver. The following text records the earlier investigation.

## Historical findings

The latest measured runs show that this 16 GiB `gfx906` Radeon Pro VII/MI50 is a capable single-image stereo inference card for compact models. It ran the released, pretrained LAS2-S model and completed the full 27-scene ETH3D training-split evaluation in FP32 and mixed FP16. Its measured 384×1248 forward latency was 24.7 ms in FP32 and 24.9 ms in mixed precision, about 40 pairs/second for the network forward pass. The accuracy stayed effectively unchanged between the two modes: mean scene EPE was 0.3220 px in FP32 and 0.3222 px in mixed precision; mean scene Bad-1 was 3.3437% and 3.3413%, respectively. This agrees with the LAS2-S paper’s rounded ETH3D report of 0.32 EPE and 3.34% Bad-1.

The card has real compute capacity, though it does not reach its FP16 peak in a stereo model. A repeated 8192×8192 FP16 matrix multiply measured 16.40 TFLOP/s, and the FP32 version measured 9.18 TFLOP/s. AMD lists 26.5 TFLOP/s FP16, 13.3 TFLOP/s FP32 and 1 TB/s HBM2 bandwidth for MI50; this unit reports 16 GiB and is identified by the driver as Radeon Pro VII/gfx906. The 8192-square rates are about 62% and 69% of those published peaks. A GPU-copy test measured 774 GB/s when counting both the source read and destination write; it is not an independent HBM hardware-counter measurement.

LAS2-S is the strongest evidence for the requested task because it uses released weights and we checked its disparity against ground truth, instead of timing only a synthetic or randomly initialized network. It has 6,040,420 parameters in the tested implementation. At the paper’s KITTI-shaped input dimensions of 384×1248, the measured 24.7 ms is roughly 3.7 times slower than the paper’s H200 result of 6.6 ms and about 3.3 times faster than its Orin result of 81 ms. The timing input came from a repository example image that was resized nonuniformly to match those dimensions, so the comparison is a shape-based latency comparison. It is not a KITTI accuracy result. Use your actual camera image shape and desired disparity range before settling a production rate.

The 384×768 LAS2-S run was 19.5 ms in FP32 and 19.0 ms in mixed FP16. The 384×1248 run did not get faster with mixed FP16: 24.9 ms versus 24.7 ms. Mixed precision reduced allocator-reported peak PyTorch memory from about 517 MiB to 292 MiB at 384×1248, with per-scene ETH3D error essentially unchanged. This is useful when memory headroom matters, but it did not create a consistent speedup on this model. FP16 here means autocast mixed precision; some operations remain at other dtypes.

The model’s scene-averaged ETH3D result hides meaningful variation: `playground_2l`, `playground_3l`, `playground_3s`, and `terrains_2s` were among the hardest scenes, with EPE around 0.47–0.74 px and Bad-1 around 7–10%. ETH3D’s 27 training scenes are useful public ground truth, but they do not establish accuracy for reflective and transparent Booster scenes or for a new camera system.

ARStereo is a substantially less certain target. Its paper reports 23.23 TFLOPs and 0.56 seconds per Booster-quarter pair on an RTX 3090, using 32 inference refinement iterations, with 2.56 GB reported memory. It builds on a frozen Depth Anything 3 monocular-large backbone. If “23.23 TFLOPs” means 23.23 trillion operations under the same multiply-add counting convention, dividing by this MI50’s measured 16.40 TFLOP/s large-GEMM rate gives an idealized compute-only time of about 1.42 seconds per pair. That is a rough planning anchor, not a measured ARStereo forecast: its operations will not all run at GEMM speed or in FP16, and the paper’s operation-count convention and exact input accounting need to be verified. The paper’s 2.56 GB on an RTX 3090 suggests its inference footprint could fit in 16 GiB, but only a real MI50 run can confirm that.

ARStereo training is more demanding. The paper describes 200,000 optimizer steps with global batch 8 and 16 refinement iterations, trained for 3–4 days on four RTX 3090 GPUs. The available results do not establish that batch 8 fits on one MI50 or how much slower each training step will be. For a concrete wall-time budget, time the complete ARStereo training step at the largest stable batch and with the intended gradient accumulation, then multiply by 200,000: 2 seconds/step is 4.63 days, 5 seconds is 11.57 days, and 10 seconds is 23.15 days before validation, checkpointing, data stalls and interruptions. Do not plan a full training schedule from the LAS2-S inference timings.

There was one unresolved stability signal: the first combined microbenchmark process exited with SIGBUS during the FP32 CNN test and one isolated retry did too. Two subsequent isolated FP32 runs passed, including a 15-iteration run. The FP32 training step, LAS2-S runs and both 27-scene ETH3D runs also passed. The cause of the earlier bus errors was not diagnosed, so the evidence supports that these workloads run, not a claim of long-duration stack stability.

## Verdict

For compact stereo inference at moderate resolutions, this MI50 is strong enough to be practically useful: around 40 network-only pairs per second at 384×1248 with LAS2-S, about 16.4 FP16 TFLOP/s on a large matrix multiply, and public ETH3D accuracy close to the model paper. It is clearly behind a current high-end accelerator, but compares favorably with an Orin-class edge device on the published latency reference. Mixed FP16 saves memory and retains ETH3D accuracy, while speed gains depend on the model and shape. For ARStereo, fit looks plausible and inference may be in the seconds-per-pair range, but no actual MI50 ARStereo result exists yet; training time and memory remain open measurements.

## Latest run details

- PyTorch 2.10.0+rocm7.0, HIP 7.0.51831; device is `gfx906:sramecc+:xnack-`, 60 CUs and 17,163,091,968 bytes reported VRAM.
- 8192×8192 matmul: 16.399 TFLOP/s FP16, 9.175 TFLOP/s FP32, 15 measured iterations after 5 warmups.
- LAS2-S 384×1248: 24.720 ms FP32, 24.887 ms mixed FP16, 10 measured iterations after 3 warmups.
- ETH3D 27-scene macro means: FP32 0.322021 px EPE / 3.343694% Bad-1; mixed FP16 0.322174 px EPE / 3.341276% Bad-1.
- The detailed measurements and per-scene values are in `results/` (not included in this collection); the scripts and reproduction procedure are in `README.md` (not included in this collection).

## Sources

- [AMD accelerator specifications](https://www.amd.com/en/products/specifications/accelerators.html)
- [Lite Any Stereo V2 paper and benchmark tables](https://arxiv.org/html/2606.24457)
- [Lite Any Stereo source and checkpoints](https://github.com/TomTomTommi/LiteAnyStereo)
- [ARStereo paper, efficiency and training details](https://arxiv.org/html/2612.21621)
- [ARStereo code and released checkpoint instructions](https://github.com/alexxx-yyer/ARStereo)
- [ETH3D datasets](https://www.eth3d.net/datasets)
