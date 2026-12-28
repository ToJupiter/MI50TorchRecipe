# Build record and offline verification

> **Historical procedure and evidence for one board.** Read the [final outcome and porting checklist](../RECOVERY.md) first. Boot images are private. The example addresses, boot files and identity checks require local review.

27 December 2026 UTC • AMDGPU 6.14.14-2226257.24.04 • Ubuntu kernel 6.8.0-146-generic • PCI 0000:03:00.0 • 1002:66a1 / 1002:081e • VBIOS 113-D1640600-104

The [maintenance procedure](MI50-MOP.md) uses a prepared private image. **Skip rebuilding for this trial.** Keep the image on the original host. Boot images may contain local system details. The ZIP contains source, evidence, checks and instructions only. The in-place kit resolves the image two directories above the kit, under `work/boot-mop`.

```text
$MI50_LAB/../work/boot-mop/trial.img
```

| Artifact | SHA-256 |
|---|---|
| Trial initrd, 176,935,992 bytes | `734ea26fd5902f5db78a10efb6300da9d3eeb879dd98ea79522ec91707151f5b` |
| Patched compressed AMDGPU module | `bdba8e29c5dcf1a565d5acdd828040d7ec02ce291df083c7b3af4407d1711e06` |
| Original 146 initrd | `70941d692f39ad56e1eef4a1be5f7d46455bf376f23b0442604c85aa42a7b016` |
| Original compressed DKMS module | `284900dc188168aab73ae52093a3480bd4200e859aa69b8f4842a59d8f209cf8` |
| PowerPlay baseline, read only | `3d341947c3b5613e296d768ad35b654a46b485f77576099c5a1c7d9920d9ffe6` |

| AMDGPU | Source ID | GNU build ID |
|---|---|---|
| Original | `49C10FFF38C2D15B6F1755E` | `88ccd8b1cd4d9421a54ea38fdce886a8ebfba46d` |
| Trial | `9E7D2B974309C4B54B500FA` | `b64274d391b7515b4d52ad26550894e0c53d2ddb` |

## What was checked

- The original driver loaded before the root filesystem mounted on the observed boot. Its on-disk compressed module matched the copy inside the original initrd. The running driver source ID and GNU build ID matched the original. Boot order can change. Always verify what actually loaded.
- Both patches applied without fuzz to a private source copy. The module build completed in 199 seconds. Compiler naming and compatibility prototype warnings were present and the build skipped BTF because vmlinux was absent. The locally built module is unsigned.
- [The assembler](make-trial.py) compares the module name, kernel vermagic, aliases, dependencies, firmware list, 1,086 symbol version entries and six exports. It checks the patched source hashes and the new module argument. These checks cannot prove runtime compatibility.
- Only the compressed AMDGPU module payload, its cpio length and required padding changed. The microcode and final compressed archive were preserved byte for byte. The procedure follows the [Linux initramfs buffer format](https://www.kernel.org/doc/html/latest/driver-api/early-userspace/buffer-format.html). Independent extraction with `unmkinitramfs` found the expected single driver and unchanged AMD companions. Two assemblies from the same compiled module produced identical files.
- The range patch checks board ID and geometry, the reservation at both ends and a 64 MiB decrease in allocator availability at probe. The [driver's reservation functions](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/amdgpu_vram_mgr.c) distinguish pending from committed allocations. The activation log is evidence from that check. It cannot guarantee that firmware will never touch the addresses.
- In CPU replay, stock restored 0/4 saved records and the patched path restored 4/4. Allocating the simulated remaining VRAM in both directions produced 8,152 distinct 2 MiB blocks in each pass, with no excluded addresses. One occupied page led to the expected busy refusal. The four individual records did not consume a second allocation inside the range.
- Ten offline tests checked simulated success, changed tables, faults, module identities, page sets, sensor thresholds, staged hash mismatches and the privileged command sequence. The stock preflight and stock rollback checks also passed against the running host. These were preparation checks, before the operator staged the image. On 28 December the verifier was updated after two trial boots with a malformed address. Three more offline tests cover PCI punctuation, missing or duplicated arguments and live target mismatches. The driver and trial image remain unchanged. The hardware exclusion and reservations still need verification.

## Optional offline review

Run in the kit folder as a normal user. The C replays use the exact installed source tree, `patch` and the system C compiler. They use simulated memory and callbacks.

```bash
python3 -IB test-trial.py &&
python3 -IB mi50-page-audit.py --offline --table mi50-eeprom.txt &&
python3 -IB mi50-ras-replay.py &&
python3 -IB mi50-range-replay.py
```

For maintainers only, the following reproduces the build method in a new private scratch directory. It does not install anything. Expect several GiB of scratch use. A fresh build may have different binary hashes. Never substitute a new build or relax the identity checks without a new review.

```bash
(
  set -eu
  umask 077
  kit="$PWD"
  scratch=$(mktemp -d "$HOME/mi50-build.XXXXXXXX")
  cd "$scratch"
  cp -a /usr/src/amdgpu-6.14.14-2226257.24.04 source
  patch -d source -p1 --fuzz=0 < "$kit/mi50-vega20-ras-restore.patch"
  patch -d source -p1 --fuzz=0 < "$kit/mi50-experimental-range.patch"
  bwrap --ro-bind / / --dev /dev --proc /proc --unshare-net --tmpfs /tmp \
    --dir /tmp/src --bind "$PWD/source" /tmp/src --chdir /tmp/src \
    --setenv HOME /tmp --setenv PATH /usr/sbin:/usr/bin:/sbin:/bin \
    /usr/bin/make KERNELVER=6.8.0-146-generic num_cpu_cores=7 >compile.log 2>&1
  python3 -IB "$kit/make-trial.py" source review.img
)
```
