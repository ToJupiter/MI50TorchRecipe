#!/usr/bin/env python3
"""CPU-only follow-up using the previous DKMS allocator replay and the trial log.

No GPU, kernel loading, sysfs, debugfs, or sudo. Only simulated addresses.
Run beside the original MI50-MOP directory on the same driver source version.
"""
import hashlib
import json
import runpy
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT = HERE.parent / "MI50-MOP"


def require(condition, explanation):
    if not condition:
        raise ValueError(explanation)


def check_inputs():
    for line in (KIT / "SHA256SUMS").read_text().splitlines():
        hexdigest, name = line.split("  ")
        require(hashlib.sha256((KIT / name).read_bytes()).hexdigest() == hexdigest, name)
    audit = runpy.run_path(str(KIT / "mi50-page-audit.py"))
    log = (KIT / "trial_verify.log").read_text()
    table = log[log.index("Signature "):log.index("All four decoded")]
    records, pages, data = audit["decode_table"](table)
    require(data == audit["decode_table"]((KIT / "mi50-eeprom.txt").read_text())[2],
            "Changed EEPROM table")
    require(pages == audit["BASE"], "Page set changed")
    timeline = [int(row["page"], 16) for row in records["rows"]]
    require(timeline == [0x3d1e05, 0x3d0a25, 0x3d1e45, 0x3d1e85], "Page order changed")
    prior = json.loads((HERE.parent / "mi50-ecc-guard-summary.json").read_text())
    require((prior["baseline"]["reserved"], prior["final"]["reserved"]) == (3, 4),
            "Unexpected baseline for the fourth failure")
    layer = json.loads((HERE.parent / "mi50-cpu-layer-check.json").read_text())
    view = layer["views"][0]
    sizes = [view["x_bytes"], view["w_bytes"], view["y_bytes"],
             view["check_ops"][0]["result_bytes"]]
    require(sizes == [2396160, 51200, 4792320, 1198080], "Layer sizes differ")
    return timeline, sizes


# This is a placement experiment. The synthetic arena is deliberately close
# to the reservation. No assumption about the actual PyTorch page layout.
PROBE = r"""
#define M (1UL << 20)
#define VRAM (16368*M)
#define BASE (15616*M)
#define END (BASE+64*M)
static const u64 pfns[] = {@PFNS@};
static const u64 bytes[] = {@SIZES@};

static void exact(struct drm_buddy *mm, u64 p, u64 size, bool expect_free) {
    u64 before=mm->avail;
    LIST_HEAD(blocks);
    int status=drm_buddy_alloc_blocks(mm,p,p+size,size,4096,&blocks,DRM_BUDDY_RANGE_ALLOCATION);
    if (expect_free) {
        assert(!status && mm->avail==before-size);
        drm_buddy_free_list(mm,&blocks,0);
    } else {
        assert(status==-ENOSPC && list_empty(&blocks));
    }
    assert(mm->avail==before);
}

static void churn(struct drm_buddy *mm, int mode) {
    // A 128 MiB address window. Its central 64 MiB must stay unavailable.
    const u64 lo=BASE-32*M, hi=END+32*M, before=mm->avail;
    unsigned long flags=mode==0 ? DRM_BUDDY_RANGE_ALLOCATION :
        (mode==1 ? 0 : DRM_BUDDY_TOPDOWN_ALLOCATION);
    // Restrict the free lists physically in the two unconstrained modes.
    LIST_HEAD(outside);
    if(mode!=0) {
        assert(!drm_buddy_alloc_blocks(mm,0,lo,lo,4096,&outside,DRM_BUDDY_RANGE_ALLOCATION));
        assert(!drm_buddy_alloc_blocks(mm,hi,VRAM,VRAM-hi,4096,&outside,DRM_BUDDY_RANGE_ALLOCATION));
        assert(mm->avail==64*M);
    }
    enum { slots=20, iterations=10000 };
    LH jobs[slots];
    for(int i=0;i<slots;i++) INIT_LIST_HEAD(&jobs[i]);
    unsigned int seed=546+mode, blocks=0;
    u64 low_bytes=0, high_bytes=0;
    for(int i=0;i<iterations;i++) {
        seed=seed*1664525u+1013904223u;
        int slot=(seed>>8)%slots;
        LH *job=&jobs[slot];
        if(!list_empty(job)) drm_buddy_free_list(mm,job,0);
        INIT_LIST_HEAD(job);
        u64 n=round_up(bytes[slot%4],4096);
        assert(!drm_buddy_alloc_blocks(mm,mode?0:lo,mode?VRAM:hi,n,4096,job,flags));
        struct drm_buddy_block *b;
        u64 sum=0;
        list_for_each_entry(b,job,link) {
            u64 p=drm_buddy_block_offset(b), len=drm_buddy_block_size(mm,b);
            assert(p>=lo && p+len<=hi);
            assert(p+len<=BASE || p>=END);
            if(p<BASE) low_bytes+=len; else high_bytes+=len;
            sum+=len;
            blocks++;
        }
        assert(sum==n);
    }
    for(int i=0;i<slots;i++) if(!list_empty(&jobs[i])) drm_buddy_free_list(mm,&jobs[i],0);
    if(mode!=0) drm_buddy_free_list(mm,&outside,0);
    assert(mm->avail==before && low_bytes && high_bytes);
    printf("%s: %u requests, %u blocks, both sides used, zero overlap\n",
           mode==0?"Bounded":(mode==1?"Default":"Top-down"),iterations,blocks);
}

static void replay(bool exclude) {
    struct amdgpu_device dev={0};
    struct pci_dev pci={"0000:03:00.0",0x1002,0x66a1,0x1002,0x081e};
    struct amdgpu_vram_mgr *mgr=&dev.mman.vram_mgr;
    struct drm_buddy *mm=&mgr->mm;
    INIT_LIST_HEAD(&mgr->reservations_pending);
    INIT_LIST_HEAD(&mgr->reserved_pages);
    assert(!drm_buddy_init(mm,VRAM,4096));
    dev.pdev=&pci;
    dev.asic_type=CHIP_VEGA20;
    dev.gmc.vram_type=AMDGPU_VRAM_TYPE_HBM;
    dev.gmc.visible_vram_size=256*M;
    dev.gmc.real_vram_size=VRAM;
    dev.gmc.vram_width=4096;
    strcpy(mi50_quarantine_bdf,exclude?pci.name:"");
    assert(!mi50_quarantine_range(&dev));
    for(int i=0;i<3;i++) assert(!amdgpu_ras_reserve_page(&dev,pfns[i]));
    for(int i=0;i<3;i++) exact(mm,pfns[i]*4096,4096,false);
    exact(mm,pfns[3]*4096,4096,!exclude);
    printf("First 3 PFNs reserved, range %s: exact page 4 request %s\n",
           exclude?"on":"off",exclude?"rejected (-ENOSPC)":"accepted");
    if(exclude) {
        assert(!amdgpu_ras_reserve_page(&dev,pfns[3]));
        assert(mm->avail==VRAM-64*M && mgr->manager.usage==64*M);
        for(u64 x=BASE;x<END;x+=4096) exact(mm,x,4096,false);
        exact(mm,BASE-4096,4096,true);
        exact(mm,END,4096,true);
        exact(mm,BASE-4096,8192,false);
        exact(mm,END-4096,8192,false);
        puts("All 16384 exact PFNs blocked. Both exterior neighbors available. Both crossing requests blocked.");
        for(int mode=0;mode<3;mode++) churn(mm,mode);
        assert(mm->avail==VRAM-64*M);
        for(int i=0;i<4;i++) exact(mm,pfns[i]*4096,4096,false);
    }
    struct amdgpu_vram_reservation *r,*tmp;
    list_for_each_entry_safe(r,tmp,&mgr->reserved_pages,blocks) {
        drm_buddy_free_list(mm,&r->allocated,0);
        list_del(&r->blocks);
        free(r);
    }
    assert(mm->avail==VRAM);
    drm_buddy_fini(mm);
}
int main(void) {
    replay(false);
    replay(true);
    puts("PASS. Simulated metadata only. No GPU access.");
    return 0;
}
"""


def main():
    pfns, sizes = check_inputs()
    harness = runpy.run_path(str(KIT / "mi50-range-replay.py"))
    # Replace the test body only in this process. Reuse the pinned source, shim,
    # patch application, compiler flags, and sanitizer checks without editing the kit.
    runner = harness["main"]
    runner.__globals__["TEST"] = (
        PROBE.replace("@PFNS@", ",".join(map(hex, pfns)))
        .replace("@SIZES@", ",".join(map(str, sizes)))
    )
    runner()


if __name__ == "__main__":
    main()
