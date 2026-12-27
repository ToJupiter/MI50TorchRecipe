# MI50 memory failures and AMDGPU page restoration

27 December 2026 · Vega20, 16 GiB HBM2, Pro VII VBIOS · Linux 6.8.0-146-generic · AMD DKMS 6.14.14 · ROCm 7.0.2

**All four uncorrectable errors came from UMC 1, logical channel 20 (0x14), local channel instance 1.** Each hit a different GPU page. The leading explanation is a localized fault along the card’s memory path. Keep the card out of scientific production. If reliable operation is needed now, use a qualified replacement and arrange board diagnostics. Four events cannot isolate a particular HBM die, lane, interposer connection, controller circuit or firmware timing problem.

A separate defect in the installed AMDGPU driver can stop it from restoring previously retired pages at startup. A CPU replay with the actual four EEPROM records produced zero reservation requests with the stock code and four with the patch. The patch has only been tested offline. It cannot repair the initiating fault.

No GPU workload, reset, reboot, driver installation, flash, EEPROM write or power change was performed during this investigation. The active card still reports 190 W, automatic DPM, 198 corrected errors, four uncorrected errors, zero deferred errors and four reserved pages. All three PCIe AER totals and both graphics-block error counts were zero at inspection. These readings cannot exclude intermittent power or signal faults. Boost after the fourth reset remains untested.

## Why the workload is a trigger

The [last guarded run](mi50-ecc-guarded-test-report.md) ended in SIGBUS. The [phase log](mi50-ecc-guard-workload.log) places the start of FP32 NCHW pointwise expansion at 09:50:54.900459 UTC. The first recorded shader error (not included in this collection) arrived at 09:50:56.900813 UTC, a difference of **2.000354 seconds**. The script ran synchronized 1×1 convolutions for two seconds, then evaluated `torch.isfinite(out).all().item()`. An output check, allocation or earlier operation could have exposed the error. The timestamps do not identify a GPU instruction. The full model had already run successfully to capture those tensors. The earliest two crashes lack matching phase traces.

The eight [samples](mi50-ecc-guard-telemetry.csv) in this phase ranged from 78 to 95 W, 48 to 52 °C junction and 40 to 41 °C memory. The last sample preceded the error by 158 ms. There is no measured evidence that raising the cap would help. These samples do not measure transient rail voltage or local hot spots.

In the driver's [GFX9 interrupt handler](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdkfd/kfd_int_process_v9.c#L67-L72), error type 0 is EDC_FUE. Clients 12 and 13 identify the shader engines that consumed poisoned data. The [Vega20 UMC address handler](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/umc_v6_1.c#L295-L350) requires both valid status and UECC to construct an error record. Each of the four incidents included one newly saved page. This supports a real memory-path error reported by the controller. An ordinary numerical issue in a PyTorch convolution does not explain that evidence. HBM cells, package/interconnect, controller, training or board-level margin remain possible. The current evidence does not isolate one of them.

## What the EEPROM establishes

I reconstructed the 116-byte version 1 table from the [supplied debugfs output](mi50-eeprom.txt). Its checksum field is `0x9c`, and the byte sum modulo 256 is zero. The header shown by debugfs is cached, so this establishes consistency of the printed data rather than a separate raw hardware read. Each timestamp matches the UTC second of both poison consumption and one EEPROM save in the kernel journal. Each was followed by a successful automatic reset. All four addresses translate to the exact PFNs currently reserved. See the [matched records, kernel times and live settings](mi50-eeprom-verification.json).

| UTC on 27 Dec | UMC / channel | Channel address | Translated VRAM offset | Reserved GPU PFN |
|---|---|---|---|---|
| 03:43:35 | 1 / 20 | `0x1e8f0200` | `0x3d1e05400` | `0x003d1e05` |
| 03:44:02 | 1 / 20 | `0x1e851240` | `0x3d0a25440` | `0x003d0a25` |
| 07:11:41 | 1 / 20 | `0x1e8f2200` | `0x3d1e45400` | `0x003d1e45` |
| 09:50:56 | 1 / 20 | `0x1e8f4200` | `0x3d1e85400` | `0x003d1e85` |

AMD’s [Vega20 channel map](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/umc_v6_1.c#L36-L42) gives channel index 20 at controller 1, instance 1, using zero-based indices. The [record writer](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/amdgpu_umc.c#L381-L388) writes zero into the shared Bank/CU field for this path. The zeros provide no evidence about bank 0. The aggregate 198 corrected errors have no channel attribution in these records.

Events 1, 3 and 4 are exactly 8 KiB apart in the channel’s address space and 256 KiB apart after [interleaving](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/amdgpu_umc.h#L31-L44). They share offset `0x400` within their pages. Event 2 has offset `0x440` and falls outside that sequence. Repeated allocations and access patterns can bias which addresses are exposed. The spacing cannot identify a DRAM row or justify predicting and blacklisting a fifth page. The translated offsets use the driver’s masked addresses, without an exact failing bit or ECC syndrome.

The live `bad_page_threshold` parameter is `-1`. The [default formula](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/amdgpu_ras.c#L3243-L3276) uses a reserved-space field [initialized for other chips](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/amdgpu_ras.c#L4018-L4037). That yields the warning about threshold zero on this MP0 11.0.2 board. It is distinct from explicitly setting the module parameter to zero, which would disable retirement. [Linux defines R as reserved](https://docs.kernel.org/gpu/amdgpu/ras.html). All four entries currently show R.

## A reproducible driver defect

The eight relevant local files compared byte for byte with AMD's [ROCm 7.0.2 driver source](https://github.com/ROCm/amdgpu/tree/9a5705f42d162ff57607f887009fe21a4d31942b/drivers/gpu/drm/amd). They include the RAS core and EEPROM code, UMC core and 6.1 implementation, GMC core and v9 setup, GFX9 KFD interrupt handler and ATOM firmware header.

1. The [UMC 6.1.1 configuration](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/gmc_v9_0.c#L1412-L1426) retires one 4 KiB page per record. It supplies no address-conversion callback. A live event takes the physical page directly to the reservation path.
2. During initialization, [the EEPROM loader](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/amdgpu_ras.c#L3009-L3075) checks whether consecutive records share an address and channel. These PFNs imply different address blocks. The code falls through to single-record conversion. The board reports unsupported partition queries, yielding mode zero. With matching saved mode zero, [the converter](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/amdgpu_ras.c#L2966-L3006) calls [amdgpu_umc_pages_in_a_row](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/amdgpu_umc.c#L496-L511), which returns `-EINVAL` without the callback.
3. [The caller](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/amdgpu_ras.c#L3571-L3597) marks the table invalid **in RAM** and returns success. This can leave old PFNs unreserved and block later saves for that initialization. The test did not erase or corrupt the physical EEPROM.

All four recorded events happened in one boot and produced different PFNs. The live list still contains all four. The startup defect therefore does not explain the initial event or establish that old pages were reused during these crashes.

## Candidate fix and verification

The [patch](mi50-vega20-ras-restore.patch) targets version 1 EEPROM records on UMC 6.1.1 with one page per record and no conversion callback. It removes partition tags from the in-memory copy and passes the stored PFNs through the existing locked reservation path. It leaves the EEPROM format and writes, reset handling, voltage, power, clocks and ECC policy unchanged. Apply it only to a disposable copy of the matching AMD DKMS source for review. The active machine still runs the original module.

| CPU simulation | Original reservation calls | Patched reservation calls |
|---|---:|---:|
| Four new pages in the live path | 4 | 4 |
| Empty table at startup | 0 | 0 |
| Four saved pages at startup | **0, table marked invalid** | **4, table valid** |

The updated CPU replay (not included in this collection) reconstructs the supplied records, checks the checksum, and uses AMD’s [C decoder](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/amdgpu/amdgpu_ras_eeprom.c#L524-L550). It asserts every timestamp, address, channel, controller, PFN and error type before testing. All four saved partition tags are zero. It extracts the matching C functions from the installed source and applies the patch to a temporary copy. Storage, locks, allocation, hardware callbacks and the actual reservation are simulated. The patched path also passed single-record, partition-tag and duplicate variations under AddressSanitizer and UndefinedBehaviorSanitizer. The duplicate test covers suppression of repeated reservation requests only. See the [test log](mi50-ras-replay.log).

To reproduce the two offline checks on this machine, run these commands from the unpacked directory as a normal user. The first only requires Python. The replay also requires the matching AMD DKMS sources, a compiler with sanitizer support and the patch utility.

```bash
python3 mi50-page-audit.py --offline --table mi50-eeprom.txt
python3 mi50-ras-replay.py
```

The full DKMS build succeeded offline with matching kernel headers. Rebuilding the original RAS file produced the running module's source ID `49C10FFF38C2D15B6F1755E`. Relinking the candidate reproduced `74DF36DE6DE3E1CF3E35F87`. Both have the same kernel vermagic. The build emitted compiler-name and compatibility-layer prototype warnings also present in the original build, and skipped BTF for lack of vmlinux. The candidate is unsigned and has never run on hardware. The separate local 6.8.0-149 kernel lacks this DKMS build due to a PCI API mismatch, so booting it would also change drivers. [Evidence and source hashes](mi50-diagnosis-evidence.json).

## VBIOS assessment

The read-only DRM query returned the 59,904-byte legacy image cached by AMDGPU. A complete flash backup would require a separate read. Its checksum is valid and its digest matches the previous repository dump. The embedded PowerPlay bytes, active table and saved reference agree. In the [ATOM definitions](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/include/atomfirmware.h#L3139-L3147), UMC configuration `0x06` requests default memory ECC and HBM lane repair. That flag cannot establish whether a repair was performed. Module 1 is Hynix `H5VR32ESA4H_CL24`, consistent with the reported vendor. Both values can depend on firmware, so the physical parts remain unverified. The [low firmware capability bit](https://github.com/ROCm/amdgpu/blob/rocm-7.0.2/drivers/gpu/drm/amd/include/atomfirmware.h#L501-L510) means firmware posted. The cached differences from a reference ROM are insufficient to establish a deliberate edit. There is no evidence supporting a specific VBIOS patch.

## Next steps in order

1. **Preserve the current page list.** The baseline capture is complete. No additional sudo command is needed for this analysis. Use `python3 mi50-page-audit.py --table mi50-eeprom.txt` to compare the saved records to the current public driver state (not included in this collection) on the same card. A match confirms page accounting only. Do not clear the table, disable ECC, force another reset, or increase power. No further stress run is needed to establish recurrence.
2. **Validate the startup fix separately.** Use a spare test environment or a reviewed, reversible maintenance boot with a known bootable fallback. Driver replacement requires downtime and risks the documented clock latch. Before any GPU use, confirm the loaded source ID, all four exact PFNs marked R, no new pages or EEPROM errors, 190 W and automatic DPM. Running `python3 mi50-page-audit.py` checks the public state without a workload. Stop if any page is missing, pending or failed. Keep the original EEPROM intact.
3. **Isolate the initiating failure.** Give the service technician the four records and ask for diagnostics of UMC 1, logical channel 20, including a known-good comparison and board-specific memory training verification. Under controlled service conditions, compare the suspect board with a known-good equivalent on the same validated host and software. A further comparison of the suspect board on an independent validated platform can show whether errors follow it. A supported original board image would need an exact board and HBM match plus a full verified recovery backup. No blind flash is indicated.
4. **Require accuracy and stability before return to service.** Any new load needs explicit acceptance of automatic reset risk. Begin with one bounded known-input run and an independent reference. Record separate synchronization markers around convolution, finite-value reduction and host transfer. Stop on any ECC increment, new page, mismatch, signal or reset. Only after clean short tests should sustained representative workloads be considered. Recurring uncorrectable errors following the card warrant board service or replacement. A successful replay or one clean hour cannot establish permanent reliability.
