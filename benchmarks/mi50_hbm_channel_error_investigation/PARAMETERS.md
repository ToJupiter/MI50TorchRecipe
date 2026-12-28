# Vega20 trial parameter register

[Outcome, evidence and decision sequence](RECOVERY.md) · [Build record](MI50-MOP/BUILD.md) · [Guard code](MI50-stereo-retest/guard.py) · [Login code](MI50-gnome/desktop.py)

Values below reproduce the reference experiment. In a port, derive new expectations from independent local evidence before changing code. Run the negative tests again. A match to published values cannot establish that another card is safe.

## Card and VRAM

| Parameter | Value and interpretation |
|---|---|
| Hardware | Vega20, PCI vendor/device 1002:66a1, subsystem 1002:081e, firmware 113-D1640600-104. The range excludes virtual functions. |
| PCI locations | MI50 0000:03:00.0, iGPU 0000:0c:00.0 device 1002:1638, iGPU boot VGA. Resolve DRM nodes at runtime. The KFD gate expects one gfx906, domain 0, location 768 and device 26273. |
| Geometry | 4 KiB pages, 4,096-bit HBM, 16,368 MiB total, 256 MiB visible on this host. The patch rejects visible VRAM extending into the range. |
| RAS | Feature mask 0x105, bad_page_threshold −1, memory ECC active. Historical records were uncorrectable errors on UMC 1, logical channel 0x14 (20). The startup threshold warning occurred on both builds. |
| Table | Signature 0x414d4452, version 0x10000, header 20 bytes, four 24-byte records, 116 bytes total, checksum 0x9c. Require the reconstructed byte sum modulo 256 to be zero. The decoder rejects unsupported layouts. |
| GPU PFNs | In incident order, 0x003d1e05, 0x003d0a25, 0x003d1e45, 0x003d1e85. Multiply each page number by 4096 for its relative start byte. The channel address column uses a different address space. |
| Range | Start 15,616 MiB, length 64 MiB or 67,108,864 bytes, end 15,680 MiB exclusive. One exact committed interval [0x3d0000000, 0x3d4000000). This is an experimental margin around observed errors, with no guarantee about the next error. |

[Decoder and interleave calculation](mi50-page-audit.py) · [sample table](mi50-eeprom.txt) · [allocator simulation](MI50-trial-review/allocator-check.py)

## Kernel, boot and power

| Setting | Role in this experiment |
|---|---|
| Ubuntu 24.04, 6.8.0-146-generic, AMD DKMS 6.14.14-2226257.24.04 | The AMD module was rebuilt privately for this exact kernel. The [assembler](MI50-MOP/make-trial.py) enforces local hashes and module compatibility. A kernel, firmware, module, GRUB or initrd update requires a fresh review. |
| trial.img | Separate initrd in /boot/mi50-lab146. Stock module and initrd retained. [trial.py](MI50-MOP/trial.py) pins stock and candidate IDs, platform policy, source files and recovery checks. The original host accepted an unsigned module. Never weaken signing policy for the example. |
| amdgpu.mi50_quarantine_bdf=0000:03:00.0 | Explicit per-device range activation. Empty by default. Check the exact punctuation and compare the live parameter to the boot line. |
| systemd.unit=multi-user.target | Text login before GPU verification. GDM conflicts with tty1. Use Ctrl+Alt+F3. The launcher accepts tty3–tty6, preserves stdin and logs output privately. |
| systemd.mask=mi50-hard-dpm.service and systemd.mask=mi50-hard-dpm.timer | Keep the local hard-clock override and periodic reapplication inactive on the trial boot. The verifier also checks persistent sleep, suspend, hibernate and hybrid-sleep masks. |
| amdgpu.gpu_recovery=1, runpm=0, bapm=0, aspm=0 | Existing recovery, runtime power management, bidirectional application power management and PCIe link power settings. All four names have the amdgpu. prefix. Recovery can reset the GPU automatically. No latch prevention guarantee. |
| acpi_enforce_resources=lax | Inherited from the reference boot, outside the memory fix. Do not copy this resource-policy override to another host by default. |
| 190 W and auto | Cap 190000000 microwatts. Original PowerPlay digest in BUILD.md. Expected SCLK levels in MHz are 859, 860, 1153, 1316, 1425, 1514, 1583, 1654 and 1700. A reading near 859 at idle is inconclusive. |
| GRUB | [boot.py](MI50-stereo-retest/boot.py) hashes the local GRUB file, validates a separate custom menu and checks staged ownership and permissions. Optional preference needs a successful full suite in the same boot. It selects the console, with a 10 s menu. Never use archived data as a receipt. |

## Monitoring and numerical checks

| Gate | Details |
|---|---|
| Idle | 60 s, no KFD compute clients, 0% MI50 busy, junction and HBM above 0 and below 80 °C. Both before and after desktop login, compare the EEPROM, four reserved PFNs, allocator and journal. Post-login sampling spans 10 s at 0.5 s intervals and rejects heavy MI50 activity at 90% or above. |
| During compute | About 0.25 s between samples, kernel journal follow, 3 s worker heartbeat timeout. Check zero UMC CE/UE/DE, graphics CE/UE, poison creation and consumption, fatal, pending and failed counts. Verify power policy, page identity and driver. Stop at 85 °C on either sensor or at least 5 s at ≥90% busy and ≤900 MHz. These are conservative study limits. |
| Runtime | ROCm 7.0.2, PyTorch 2.10.0+rocm7.0, HIP 7.0.51831, gfx906:sramecc+:xnack-. HSA_ENABLE_SDMA=0 and HSA_ENABLE_INTERRUPT=0, ROCBLAS_TENSILE_LIBPATH=/opt/rocm/lib/rocblas/library. Remove architecture override and HIP tracing. Offline Hugging Face mode, four OMP threads, one OpenBLAS thread, worker seed 17. |
| Model | LAS2-S commit 9976f49e2fd31874fd1d14b68695d74ad178c957, checkpoint SHA-256 dda5ad5495710466f7e5c5a2dff395223893ef68a17d57d88e7ea7dfbb9d08e1. Strict weights, eval mode, batch 1, max disparity 192. |
| Timing | One resident delivery_area_1l pair resized bilinearly to 384×768, 384×1248 and 512×960. Three warmups then five seconds per synchronized block. FP32 and FP16 autocast NCHW, both with and without 30 Conv/BN fusions, plus two channels-last modes. Six captured layers × four modes, 2 s replay and 1.5 s follow-up. |
| Accuracy | Native ETH3D training scenes padded to multiples of 32, crop back, finite GT and non-occluded mask 255. EPE is mean absolute disparity error. Bad-1 counts errors strictly above 1 px. Average each scene equally. Historical limits per scene 0.02 px and 0.20 percentage points, macro 0.005 px and 0.05 points. |
| CPU agreement | Both pointwise views against FP64 with atol 0.001 and rtol 0.0001. Relative L2 limits 0.001 FP32 and 0.04 AMP. Map MAE limits 0.01 and 0.25 px respectively. Isolated blocks check final outputs. During the 120 s FP32 soak check finite values every 100 forwards and CPU maps every 500 plus final checks. |

## Rebuilding a private workspace

The [existing stereo setup](../mi50_stereo/README.md) links the upstream model, checkpoint and data. Use the repository .venv and an ignored benchmarks/work directory next to the case directory. The [input loader](MI50-stereo-retest/assets.py) expects LiteAnyStereo/checkpoints/LAS2_S.pth, LiteAnyStereo/core, eth3d/data/SCENE with im0.png, im1.png, disp0GT.pfm and mask0nocc.png, plus optional Python dependencies in deps311. The worker imports the existing TinyStereo implementation from the sibling mi50_stereo directory.

In a private checkout with GPU device nodes hidden and networking disabled, run cpu-reference.py once to create work/mi50-stereo-cpu and the CPU manifest. Compare 122 source hashes and 32 reference hashes before accepting any change. The CPU rehearsal uses worker.py --cpu-rehearsal. Never run the GPU worker directly. The [worker](MI50-stereo-retest/worker.py) requires a live parent guard. Rebuilding references changes files protected by SHA256SUMS. Review changes before regenerating the two kit manifests and their pinned digests in desktop.py, then the desktop manifest. Do not remove the checks.

The [full audit](MI50-stereo-audit/audit.py) needs the private latest run, original boot journal, CPU arrays, NumPy and Pillow. Save its console transcript as guard_run.log inside the timestamped run directory. Public evidence uses recorded/ instead of runs/ and omits the boot UUID and private receipt. The historical evidence hashes refer to original inputs, including the unredacted transcript. Use [verify_case.py](verify_case.py) for public data. Do not publish raw journals, terminal recordings, boot files, personal paths, serials or identifiers.
