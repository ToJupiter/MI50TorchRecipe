# Vega20 offline VBIOS investigation

**Decision — stop the single-channel modification on this board.** The available ATOM code never read the enable mask in the tested paths, its bit ordering remains unknown, and the installed driver has no decoded 31-channel layout. The next useful input would be a complete matching ROM already on file or board-specific initialization documentation. A trial flash puts both the card and scientific results at risk without a validated memory map.

27 December 2026 · MI50 16 GiB · Radeon Pro VII 113-D1640600-104 · AMDGPU 6.14.14 · UMC 6.1.1 · DF 3.6.0

## What the saved firmware contains

The 59,904-byte legacy image is checksum-consistent and matches the earlier capture. Its last byte is `0xe9ff`. The [UMC_Info v3.3 fields](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/include/atomfirmware.h#L3169-L3190) at `0xe4aa` specify a microcode start of **`0x48000`** and length **33,144 bytes**. An independent entry in the image’s PSP directory points to the same location and allocates 33,280 bytes. The cached file contains zero bytes of that payload. The project documents a 512 KiB reference ROM, but the file was absent from the supplied project and its tracked history. A reference ROM would also need comparison with this board.

The [three v9 memory descriptors](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/include/atomfirmware.h#L3224-L3259) each show 16,384 MiB, 32 channels, 128 bits per channel and all 32 enable bits set. For Hynix profile 1, the size occupies `0xd8d5–0xd8d8` and the mask immediately follows at `0xd8d9–0xd8dc`. The reserved DRAM-remap offset is zero. The [UMC flags](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/include/atomfirmware.h#L3139-L3147) request ECC and HBM lane repair. They provide no evidence of successful lane repair or independent channel removal.

## Which fields are actually read?

A static decoder followed control flow from all **45 populated ATOM command slots**, covering 2,838 reachable instructions. Two commands explicitly select the VRAM information table. Their data pointers explain why an apparent read at offset four can be misleading.

| Commands | Finding |
|---|---|
| 0, ASIC initialization | No direct ROM operand in the entry routine. Its calls were followed in the replay. |
| 14 and 62, profile lookup | 62 selects VRAM info, moves past the header and walks descriptors using their lengths. 14 reads the selected four-byte memory size. The read ends immediately before the mask. |
| 11, 63 and 18, clock and timing selection | 63 reads the table’s clock-patch offset and redirects the pointer to timing records at `0xd98e`. Its subsequent offset-four operands are timing data. |
| 64, memory training | Issues requests and polls status. Contains no direct ROM operand. The response of the external controller was simulated. |

The CPU test compiled the matching [AMDGPU ATOM interpreter](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/atom.c#L1221-L1306) with simulated registers, byte-read logging and bounds checks. It used AddressSanitizer and UndefinedBehaviorSanitizer. No GPU calls, firmware execution on the board or modified ROM files were involved.

| Test | Result |
|---|---|
| Baseline scenarios across three profiles and six entry commands | 123 scenarios, 22 commands reached including callees |
| Every mask bit in every profile, varied independently for each scenario | 11,808 comparisons, zero reads of the mask and zero differences |
| Change one descriptor’s channel count from 32 to 31 in simulated reads | 369 comparisons, zero differences |
| Change the memory size for each profile and one Hynix timing value | 4 of 4 controls produced the expected differences |

The comparison included instruction paths, output parameters, final data pointer and simulated register write sequences. Nine synthetic clock inputs included 350, 800 and 1,000 MHz. Other inputs exercised timing-table boundaries on the CPU. The clock requests were never sent to hardware. The [raw log](mi50-atom-replay.log) shows that the Hynix size was fetched and its mask skipped. Each comparison changes what the interpreter would see on a read.

**Limit of the result.** These tests cover the available ATOM bytecode under mock conditions. They cannot determine what the absent UMC firmware, another boot component, or a physical controller does. The legacy x86 portion was inspected for direct references, without a full boot emulation. Indirect accesses remain possible. The installed [Vega20 SMU header](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/pm/powerplay/inc/vega20_ppsmc.h#L72-L82) includes a message named `SetMemoryChannelConfig`. I found no corresponding call in the installed Vega20 PowerPlay implementation and no validated argument format or evidence of rerouting. No SMU message was sent.

## Why neither bit 5 nor bit 20 is established

[AMDGPU’s permutation](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/umc_v6_1.c#L36-L42) maps the four local instances of UMC 1 to 4, 20, 13 and 29. The [driver indexes this array](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/umc_v6_1.c#L295-L305) at 1 × 4 + 1 = **5**. The value returned is **20**, which is also the bit the [RAS bookkeeping code](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/amdgpu_ras_eeprom.c#L645-L655) uses. These are distinct numbering systems. All four recorded uncorrectable errors match this location. None identifies a VBIOS bit. Every available profile has the same all-ones mask, so comparing them cannot distinguish any permutation.

## Can 31 channels work?

The [four-bit interleave field](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/include/asic_reg/df/df_3_6_sh_mask.h#L44-L54) has 16 possible inputs. The [driver’s table](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/df_v3_6.c#L42-L43) yields positive counts of 1, 2, 4, 8, 16 or 32. Several inputs yield zero and [code 15 falls back to index zero](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/df_v3_6.c#L276-L302). No input decodes as 31. This is a reporting fallback, so it cannot establish a physical silicon limit. [The normal driver path](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/gmc_v9_0.c#L1878-L1904) can calculate a width from descriptor fields alone. Even a displayed 3,968-bit bus would not prove a working remap.

- With an ideal 31-way redistribution, the arithmetic gives 15.5 GiB and 992 GB/s at 1 GHz, a 3.125% loss. This is unverified.
- Keeping [the current stripe model](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/umc_v6_1.c#L340-L346) and limiting address space to 15.5 GiB would still send **496 MiB** of that range to channel 20. All four known fault offsets are below that cutoff.
- Even if firmware packed the other 31 channels contiguously, the driver’s page translation would need verification. For example, channel 0 at local offset `0x100` maps to `0x2000` (page 2) today. A simple dense 31-way layout would put that same block at `0x1f00` (page 1). Retiring the wrong page could leave a failing location available. This is a counterexample, not an observed alternate layout.

## Further effort and risk

These are planning estimates, conditional on having appropriate evidence and equipment. They are not measured repair times or commitments.

| Stage | Estimated time | Decision |
|---|---:|---|
| Verify a pre-existing full matching image, directory and board identity | 30–60 minutes | Worth doing if the file becomes available |
| Trace the missing initialization code and look for explicit mask ordering and a supported 31-way layout | 4–12 engineering hours initially | Stop if the payload cannot be interpreted or there is no documented remap. The answer could remain unresolved indefinitely. |
| Controlled test of a proven configuration on a recoverable spare | Half a day to set up and check, then 24–48 hours of initial qualification | Only after confirming mapping, ECC translation and recovery. No such configuration is established. |
| Recovery after a failed initialization | Hours with suitable recovery equipment, days for outside service, possibly permanent loss | No dependable upper bound |

A boot failure can leave the GPU inaccessible to software recovery. A hang can force a reset and interrupt other jobs. The project records a failed S3 transition preceding the 859 MHz under-load lock. It does not establish that a mask change causes the same latch or that a reset will clear it. The most serious research risk is a board that appears to work while two addresses alias or the wrong pages are retired. Plausible but incorrect results can survive ordinary smoke tests.

Keep ECC and existing page reservations, the 190 W cap and suspend protections intact. Avoid a live experiment on the research card. Use a qualified spare and seek board-level diagnostics for the recurring UMC 1, local channel 1 errors. Any future qualification should include full-address uniqueness checks, ECC monitoring and independent numerical comparisons.

## Reproducing the offline checks

Use a saved legacy file and matching AMD source tree containing `amdgpu/` and `include/`. Run as a normal user on this Linux host. Both scripts check the legacy file digest. The replay also checks source digests and requires GCC with sanitizers. The bundle excludes BIOS and firmware binaries.

```bash
python3 mi50-atom-inspect.py "$LEGACY_FILE" "$AMD_SOURCE_ROOT"
python3 mi50-atom-replay.py "$LEGACY_FILE" "$AMD_SOURCE_ROOT"
```

The [static inspection](mi50-atom-inspection.json) and [replay log](mi50-atom-replay.log) can be read without the input files. The board was left untouched throughout this investigation.
