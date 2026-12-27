# Can the MI50 run with HBM channel 20 disabled?

**No supported method was found for this Vega20 board.** I would keep this card out of scientific runs and use a tested spare while it is diagnosed. The cost of one channel would be modest if the memory hardware could redistribute its addresses. There is no verified way to make this board do that through AMDGPU or the crossflashed Radeon Pro VII firmware.

27 December 2026 · MI50 with 16 GiB HBM2 · VBIOS 113-D1640600-104 · UMC 6.1.1 · DF 3.6.0 · AMD DKMS 6.14.14 · ROCm 7.0.2

## What the four errors establish

All four uncorrectable memory errors identify **UMC 1, local instance 1, logical channel 20 (0x14)**. AMD’s [Vega20 channel table](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/umc_v6_1.c#L36-L42) assigns logical channels 4, 20, 13 and 29 to UMC 1, in that order. The indices start at zero. The [EEPROM and journal comparison](mi50-eeprom-verification.json) connects four different physical pages to four poison events and automatic resets.

The newly checked live list still shows all four pages [reserved, flag R](https://docs.kernel.org/gpu/amdgpu/ras.html). That protects 16 KiB in this driver session. The four addresses are within a roughly 21 MiB region. The sample cannot establish the extent of the fault, distinguish HBM cells from the controller, interconnect or memory training, or localize the 198 corrected errors from the earlier aggregate counter.

## Cost of isolation

[AMD specifies 4,096 bits at 1 GHz](https://www.amd.com/en/support/downloads/drivers.html/accelerators/instinct/instinct-mi-series/instinct-mi50.html). The [driver defines eight controllers, four channels per controller and 128 bits per channel](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/umc_v6_1.h#L29-L36). The card lists a maximum 1,000 MHz memory clock. With two transfers per clock, the theoretical peak is 4,096 × 2 × 1 GHz ÷ 8 = **1,024 GB/s**. The driver reports 16,368 MiB total against 16,384 MiB nominal. Free space will be lower.

| Case | Nominal memory cost | Peak bandwidth at the same clock | Status |
|---|---:|---:|---|
| Four retired 4 KiB pages | 16 KiB | 1,024 GB/s | Already reserved, full physical interface |
| Redistribute addresses over 31 channels | 512 MiB, leaving 15.5 GiB | 992 GB/s | Arithmetic only, 3,968 bits, 3.125% loss |
| Exclude every 4 KiB page overlapping channel 20 | Half the pages, about 8 GiB | At most 512 GB/s for those remaining pages under the model | Offline estimate only, unsuitable for general operation |

The second and third rows describe different assumptions. No throughput was measured in these modes. The bandwidth difference cannot predict stereo inference latency or the change in compute throughput.

## Why each proposed control falls short

**AMDGPU.** The [bad-channel bitmap](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/amdgpu_ras_eeprom.c#L645-L655) tracks which channels have generated retirement records. The [power management notification](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/pm/amdgpu_dpm.c#L740-L751) returns an unsupported-operation error when the software SMU path is unavailable. The [Vega20 check](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/pm/swsmu/amdgpu_smu.c#L582-L586) explicitly excludes this GPU, as does [upstream Linux](https://github.com/torvalds/linux/blob/master/drivers/gpu/drm/amd/pm/swsmu/amdgpu_smu.c#L593-L600). The [DF 3.6 channel-count decoder](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/df_v3_6.c#L42-L43) has no entry for 31. That is evidence about driver support only. Suppressing RAS reports or changing the channel lookup table would leave memory traffic exposed.

**VBIOS.** All three memory profiles in the [cached image analysis](mi50-channel20-model.json), including Hynix profile 1, show 32 × 128 bits and `channel_enable = 0xffffffff`. The [ATOM v9 descriptor](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/include/atomfirmware.h#L3224-L3259) defines that field. The v2.3 DRAM remap offset is reserved and zero here. The [driver’s parser](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/amdgpu_atomfirmware.c#L446-L466) calculates the width from count and width fields. No verified documentation maps RAS channel 20 to a specific mask bit or shows how this firmware could train and interleave 31 channels. An incorrect map could cause address aliasing, data corruption or failure to initialize. The cached legacy image is incomplete as a recovery backup. Do not flash an edited copy.

**Limiting VRAM.** The [driver’s size limit](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/amdgpu_gmc.c#L213-L229) truncates a range. The four offsets span 15,626.15 to 15,646.52 MiB, so a 15.5 GiB cutoff (15,872 MiB) leaves all four within the range. A 15 GiB cutoff would omit the four observed locations in a simple range calculation. Both ranges still use channel 20. A PyTorch allocation limit offers even less control over physical placement.

**Skipping pages.** The [UMC error handler](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/umc_v6_1.c#L330-L348) and [address macros](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/amdgpu_umc.h#L31-L44) place channel 20 at bytes `0x1400–0x14ff` in an 8 KiB stripe. All four supplied records reconstruct exactly to their retired pages at offsets `0x1400` or `0x1440` in the stripe.

```text
8 KiB stripe in the driver's error-address model
0x0000–0x0fff    4 KiB page    channels  0–15
0x1000–0x1fff    4 KiB page    channels 16–31, including 20
```

Applying this model to the entire reported range counts 2,095,104 overlapping pages out of 4,190,208, leaving 8,184 MiB before other reservations. This would break contiguous multi-page allocations and far exceeds the [version 1 EEPROM format’s](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/amdgpu_ras_eeprom.c#L66-L94) maximum of 10,921 records. The error decoder alone cannot prove every hardware access follows this pattern. A custom allocator could not guarantee protection for firmware or other GPU clients. Do not populate the EEPROM with synthetic entries.

## Lowest-risk course

1. Preserve ECC, the four reservations, automatic DPM, the 190 W cap and the existing suspend protections. Avoid S3, resets, driver reloads, PowerPlay uploads, direct register changes and flashing. The project recovery log associates the prior 859 MHz under-load lock with a failed S3 transition. An idle 859 MHz reading alone is inconclusive.
2. When maintenance is independently necessary, check all four original page numbers for `R` before any GPU job. Run `python3 mi50-page-audit.py --table mi50-eeprom.txt` from the outputs directory as a normal user. Stop if any page is missing, pending or failed, or if new errors appear. The [earlier CPU replay](MI50-ROOT-CAUSE.md) found a startup reservation issue. The candidate fix remains uninstalled and cannot isolate a channel.
3. Give a qualified service technician the [four records](mi50-eeprom.txt), channel mapping and firmware identity. Request a comparison against a known-good matching board and verification of HBM training and the UMC 1 memory path. Require independent numerical checks and stable ECC counters after any repair before returning to research use.

No GPU workload, reboot, reset, firmware write, driver change or power adjustment was performed for this investigation. The live cap remained 190 W and DPM remained automatic. Boost under load after the last automatic reset remains unverified.
