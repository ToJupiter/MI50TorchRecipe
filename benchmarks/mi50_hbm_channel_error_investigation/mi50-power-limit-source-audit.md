# MI50 / Radeon Pro VII 190–200 W power limit: source audit

**Research focus:** whether MI50 cards sold or used with a Radeon Pro VII VBIOS can be stuck around 190–200 W, and whether that limit can be raised.

**Finding:** yes, the limit is real for some crossflashed 16 GB cards and VBIOS revisions. It is not a universal MI50 limit. There are firsthand reports and a current implementation documenting a rise to 300–310 W using runtime PowerPlay table changes. The evidence base is much smaller than 150 independent sources. Several webpages repeat the same forum or GitHub findings, while many Radeon VII power-mod sources are about a different retail board and do not prove MI50 compatibility.

## Conclusion and confidence

- **High confidence:** the Radeon Pro VII VBIOS `113-D1640600-104` can expose a power cap around 190 W on an MI50 crossflash. A user report, a forum report, and a recent project document this exact case.
- **High confidence:** some MI50 VBIOS configurations can accept higher power settings through a runtime PowerPlay table path. The Linux kernel documents writing a replacement `pp_table`; UPP implements PowerPlay table editing; independent MI50 reports describe 300–310 W settings.
- **Moderate confidence:** 300 W is attainable on the exact card discussed. The strongest direct write-up reports 300 W and repeated benchmark runs, but it is one test system and one 16 GB card. A separate Level1Techs user reports a 310 W PowerPlay table result.
- **Low confidence:** there is one universal “maximum boost” wattage. MI50 revisions, 16/32 GB variants, VBIOS versions, exposed driver limits, cooling, and board power delivery differ. A BIOS table’s software limit is not proof that every card can safely sustain that wattage.
- **Not supported:** the claim that every MI50 is locked at 190/200 W. AMD’s MI50 specification lists 300 W TDP; community reports include stock MI50 VBIOS limits around 225–250 W and Pro VII VBIOS values around 190–225 W.

The apparent 190 W versus 198 W discrepancy is likely a difference between observed/runtime cap reporting and the value decoded from the PowerPlay table, or a BIOS/driver variation. Treat these as separate measurements until the specific card’s VBIOS hash, `rocm-smi` max power, hwmon values, and loaded PowerPlay table are checked together.

## Best direct evidence

| Source | What it supports | Weight / caveat |
| --- | --- | --- |
| [srvr-farm/mi50-gaming](https://github.com/srvr-farm/mi50-gaming) | Documents a 16 GB MI50 with Pro VII `113-D1640600-104`: 190 W reported current/max cap, overdrive rejected, then 300 W after a Lenovo Pro VII VBIOS plus runtime UPP table injection. Reports 1800 MHz and repeated benchmark stability. | Strongest detailed firsthand write-up. One card/system; the project says not to transfer values to 32 GB cards. It is not independent replication. |
| [Level1Techs: MI25 / MI50 Stable Diffusion thread, page 15](https://forum.level1techs.com/t/mi25-stable-diffusions-100-hidden-beast/194172?page=15) | User reports MI50 at 190 W with Pro VII VBIOS and about 310 W using a Radeon VII PowerPlay table, with workload throughput figures. | Useful independent firsthand report; older post and limited setup details. |
| [evilJazz: MI50 VBIOS and hardware reference](https://gist.github.com/evilJazz/14a4c82a67f2c52a6bb5f9cea02f5e13) | BIOS-specific table: AMD Pro VII `113-D1640600-104` is shown around 198 W; Lenovo Pro VII table lists 350 W hardware ceiling / 198 W driver default. Includes UPP runtime-edit examples and MI50 measurements. | Valuable technical reference, but one evolving gist. Some comments and mirrors are not independent sources. |
| [Reddit: MI50 BIOS Flash](https://www.reddit.com/r/Amd/comments/16oiecw) | Reports that a Pro VII firmware can leave an MI50 at a 190 W cap; discusses different firmware and higher-limit possibilities. | Firsthand community discussion, but some claims are tentative and user BIOS/card variants differ. |
| [Hive OS: Radeon PRO VII core clock not applied](https://hiveon.com/forum/t/radeon-pro-vii-coreclock-not-applied/45639) | User identifies `power_cap_max` as 190 and says UPP can change it. | Supports the observed cap and software path; mining-era driver/environment. |
| [Hive OS: Radeon Pro VII](https://hiveon.com/forum/t/radeon-pro-vii/25717) | Multiple users report mining around 189–190 W and difficulty applying overclock settings to Pro VII. | Corroborates the common observed operating point, but does not establish a universal hard cap or a successful unlock. |
| [MiningClub.ru: MI50 / Radeon Pro VII settings](https://miningclub.info/threads/mi50-radeon-pro-vii-ne-primenjajutsja-nastrojki-v-hive-os.107567/) | Russian users describe cards staying around 190 W despite HiveOS power-limit changes. | Corroborating behavior report, not a validated fix. |
| [V2EX: local 70B model build](https://hk.v2ex.com/t/1102193) | Chinese-language author says the Pro VII BIOS defaults to 190 W while original MI50 is 250 W. | Helpful Chinese-language corroboration; appears to repeat a commonly circulated figure rather than document a controlled power measurement. |
| [Yahoo! Japan Flea Market listing](https://paypayfleamarket.yahoo.co.jp/item/z586187008) | Seller describes a crossflashed 16 GB MI50 / Pro VII card and reports about 190 W TGP, ~1700 MHz. | A real-world listing with seller measurements, but not lab-controlled and not an unlock demonstration. |
| [Igor’sLAB community: Radeon VII with Pro VII BIOS](https://www.igorslab.de/community/threads/radeon-vii-mit-radeon-pro-vii-bios.2966/) | German-language report of an MI50 flashed to Pro VII and operating below 200 W; user discusses inability to edit/flash BIOS. | Relevant crossflash corroboration; no successful cap increase shown. |
| [Chinese Bilibili: MI50 industrial modeling and gaming tests](https://www.bilibili.com/opus/926871564732858377) | Reports MI50 test power between 180 and 240 W. | Context that measured draw varies by workload; does not support a fixed 190 W maximum or an unlock. |
| [CSDN community: MI50 Qwen3 inference setup](https://adg.csdn.net/695236a55b9f5f31781b33de.html) | Covers MI50 setup and VBIOS/driver use. | Search found no direct 190 W limit or successful power-unlock evidence here. Included to mark the Chinese-source boundary, not as proof. |

## Technical documentation and context

These sources support how power tables work or establish product-level limits. They do **not** independently prove that a particular MI50 can sustain an unlocked limit.

| Source | Relevance |
| --- | --- |
| [Linux kernel amdgpu power/thermal documentation](https://www.kernel.org/doc/html/latest/gpu/amdgpu/thermal.html) | Documents `pp_table` and says writing a table attempts to upload it and reinitialize PowerPlay. This supports the software mechanism. |
| [Linux kernel amdgpu driver implementation](https://github.com/torvalds/linux/blob/master/drivers/gpu/drm/amd/pm/amdgpu_pm.c) | Driver code implementing the `pp_table` write path. |
| [UPP (Uplift Power Play) on GitHub](https://github.com/sibradzic/upp) | Open-source parser/editor for Radeon PowerPlay tables. It is the relevant tool family; the exact MI50 compatibility and values still depend on the table and firmware. |
| [UPP issue: table behavior and GPU-specific capabilities](https://github.com/sibradzic/upp/issues/20) | Explains that VBIOS can change which overdrive features are available even on the same silicon. This is directly relevant to why a single universal number is misleading. |
| [AMD Radeon Instinct MI50 datasheet (PDF mirror)](https://content.ekatalog.biz/katalog/2078603/radeon-instinct-mi50-datasheet.pdf) | Lists the MI50 as a 300 W TDP product and peak FP16/FP32 figures. The PDF is an AMD datasheet hosted by a third party. |
| [AMD Radeon Pro VII official specifications](https://www.amd.com/en/support/downloads/drivers.html/graphics/radeon-pro/radeon-pro-vii-series/radeon-pro-vii.html) | Lists 250 W TBP for the Pro VII. This differs from the 190/198 W limit reported on some Pro VII BIOS configurations. |
| [AMD WattMan tuning FAQ](https://www.amd.com/en/resources/support-articles/faqs/DH-020.html) | Says the Power Limit control changes how much headroom the GPU has to maintain high clocks. General Radeon guidance, not MI50-specific unlock evidence. |
| [TechPowerUp-derived Pro VII BIOS metadata mirrored by MODBIOS](https://modbios.io/v2/vgabios/amd-radeon-pro-vii-16384-1737769392) | Identifies the 16 GB AMD Pro VII ROM as `113-D1640600-104`, VBIOS `016.004.000.064.015319`; useful for matching reports to a ROM. It does not establish a runtime cap by itself. |
| [AMD Radeon Pro VII launch and board power context, ServeTheHome](https://www.servethehome.com/amd-radeon-pro-vii-launches-as-a-dp-workstation-monster/) | Reports the Pro VII as a 250 W card versus 300 W for MI50-class peers. Product rating, not a crossflash test. |
| [Igor’sLAB Radeon Pro VII overview](https://www.igorslab.de/amd-radeon-pro-vii-als-workstation-grafikkarte-die-interessante-wiederbelebung-der-radeon-vii/) | Compares Radeon VII / Pro VII / MI50 board-power ratings and describes their common Vega 20 basis. |

## Adjacent Radeon VII modding sources

These establish that PowerPlay/soft-power-table tuning exists in the Vega/Radeon VII ecosystem. They are **not** proof that the same BIOS or setting is safe or functional on an MI50.

- [Igor’sLAB RTG Radeon Tweaker Group guide](https://www.igorslab.de/rtg-radeon-tweaker-group-amd-radeon-vii-mods-tweaks-fuer-neueinsteiger-und-profis-igorslab/6/) — Radeon VII custom PowerPlay tables with large raised limits; these are extreme table values, not validated MI50 operating recommendations.
- [GamersNexus Radeon VII PowerPlay overclocking and liquid cooling](https://gamersnexus.net/guides/3450-amd-radeon-vii-powerplay-overclocking-results-liquid-cooling-mod) — retail Radeon VII power target and PowerPlay registry-mod testing; discusses thermal and longevity risk.
- [MacRumors: Radeon VII downvolt / PowerPlay table](https://forums.macrumors.com/threads/how-to-downvolt-a-radeon-vii.2194899/page-2) — user reports board-power measurements and PowerPlay table use on a Radeon VII.
- [AnandTech Radeon VII owners thread](https://forums.anandtech.com/threads/radeon-vii-owners-buyers-thread.2560389/page-14) — MorePowerTool and power-limit table reports for retail Radeon VII.
- [Overclockers UK Radeon VII owners thread](https://forums.overclockers.co.uk/threads/the-radeon-vii-owners-thread.18845346/page-111) — soft PowerPlay mod reports, including 50%–100% limit slider range.
- [Reddit: MorePowerTool now supports Radeon VII](https://www.reddit.com/r/Amd/comments/cogt7v) — Radeon VII users discuss MPT and soft-power table modifications.
- [YouTube: MI50 crossflashed Pro VII and MorePowerTool](https://www.youtube.com/watch?v=lJi_fBr_nYc) — reports Windows MPT did not expose useful tuning for one Pro VII crossflash; useful counterexample to assuming MPT alone works.

## Other MI50 source leads

- [sixvolts/reinstinct](https://github.com/sixvolts/reinstinct) describes a different limit model (225 W workstation ROM to 300 W). This conflicts with any claim that all Pro VII VBIOSes are capped at 190 W, and reinforces the importance of naming the exact ROM and measuring the loaded table.
- [johncoffee715 MI50 profile gist](https://gist.github.com/johncoffee715/0f48bff6de99898738866fa6e759e8fb) reports 225 W to 300–320 W. It is a related profile write-up, but the material appears derivative of the same UPP / MI50 tuning ecosystem and should not be counted as independent confirmation without provenance.
- [Cloud Atlas Chinese MI50 VBIOS guide](https://cloud-atlas.readthedocs.io/zh-cn/latest/machine_learning/hardware/amd_gpu/amd_mi50_flash_vbios.html) is a useful Chinese-language synthesis of VBIOS variants, crossflash limits, and safety caveats. It cites community references rather than providing a separate 190 W unlock experiment.
- [Reddit: MI50 Linux / gaming / Stable Diffusion](https://www.reddit.com/r/LocalAIServers/comments/1n8irv4) links the MI50 VBIOS gist and discusses increased power headroom. The thread is related to the same source family, so it should not be counted as an independent validation.

## Why 150 supporting sources is not an honest count

Searches included GitHub, Reddit, Linux kernel documentation, AMD documentation, Level1Techs, Hive OS, MiningClub, Igor’sLAB, Bilibili, CSDN, V2EX, Baidu Tieba, and Yahoo Japan. Only a small set directly discusses the exact 190–200 W MI50/Pro VII case. A larger list would mostly count:

1. crossposts of the same Reddit topic;
2. forks or mirrors of the same MI50 VBIOS gist;
3. general Radeon VII overclocking posts that do not test an MI50;
4. unrelated MI50 gaming/inference posts that mention power but not unlocking;
5. search-result pages or sellers repeating a specification without a measurement.

I found around a dozen direct or near-direct sources, with only a few independent first-person reports of the exact cap and higher settings. The rest above are mechanism/specification context or adjacent modding evidence. I would not label these 150 independent confirmations.

## What would settle the exact card’s case

Record the physical MI50 variant (16/32 GB and board/revision), active VBIOS part number/version and hash, `rocm-smi --showmaxpower` and live power readings under a repeatable load, the decoded active `pp_table`, and whether an overdrive write is refused or accepted. Then change only one variable at a time and re-check the active table and sustained load. A reported 300 W software ceiling should not be treated as a safe sustained target without validating the card’s airflow, junction temperature, VRM temperature, power delivery, and stability.
