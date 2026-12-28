#!/usr/bin/env python3
"""CPU-only experiment with the original DKMS buddy and VRAM reservation code.
No DRM nodes, PCI, kernel installs, sysfs or hardware. Simulated allocation metadata.
Run with the matching DKMS source tree, cc, and a normal user account.
"""

import hashlib
import subprocess
import tempfile
from pathlib import Path

SRC = Path("/usr/src/amdgpu-6.14.14-2226257.24.04")


def read(name, digest):
    b = (SRC / name).read_bytes()
    if hashlib.sha256(b).hexdigest() != digest:
        raise ValueError("Review changes to " + name)
    return b.decode()


# Single-threaded substitutes for kernel allocation, locking, list, and bit helpers.
SHIM = r"""
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>
#include <stdlib.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
typedef uint64_t u64;
struct drm_printer;
#define SZ_4K 4096UL
#define BUG_ON(x) assert(!(x))
#define WARN_ON(x) ({bool warn=!!(x); assert(!warn); warn;})
#define kunit_fail_current_test(x) abort()
#define EXPORT_SYMBOL(x)
#define unlikely(x) (x)
#define cond_resched() ((void)0)
#define kmemleak_update_trace(x) ((void)0)
#define kmem_cache_zalloc(c,g) calloc(1,sizeof(struct drm_buddy_block))
#define kmem_cache_free(c,b) free(b)
#define kmalloc_array(n,s,g) calloc(n,s)
#define kzalloc(s,g) calloc(1,s)
#define kfree(p) free(p)
#define ERR_PTR(x) ((void*)(intptr_t)(x))
#define IS_ERR(p) ((uintptr_t)(p)>=(uintptr_t)-4095)
#define BIT(x) (1UL<<(x))
#define GENMASK_ULL(h,l) ((~0ULL<<(l)) & (~0ULL>>(63-(h))))
#define min(x,y) ({typeof(x) a_=(x); typeof(y) b_=(y); a_<b_?a_:b_;})
#define max(x,y) ({typeof(x) a_=(x); typeof(y) b_=(y); a_>b_?a_:b_;})
#define hweight64(x) __builtin_popcountll(x)
#define ilog2(x) (63-__builtin_clzll(x))
#define fls(x) ((x)?32-__builtin_clz((unsigned)(x)):0)
#define round_down(x,y) ((x)&~((typeof(x))(y)-1))
#define round_up(x,y) round_down(((x)+(y)-1),y)
#define IS_ALIGNED(x,a) (!((x)&((a)-1)))
#define is_power_of_2(x) ((x)&&!((x)&((x)-1)))
#define rounddown_pow_of_two(x) BIT(ilog2(x))
#define roundup_pow_of_two(x) ((x)<=1?1UL:BIT(ilog2((x)-1)+1))
#define container_of(p,t,m) ((t*)((char*)(p)-offsetof(t,m)))
struct list_head {struct list_head *next,*prev;};
typedef struct list_head LH;
#define LIST_HEAD(n) LH n={&n,&n}
static void INIT_LIST_HEAD(LH *h){h->next=h->prev=h;}
static bool list_empty(LH *h){return h->next==h;}
static bool list_is_singular(LH *h){return !list_empty(h)&&h->next==h->prev;}
static void __list_add(LH *b,LH *l,LH *r){b->prev=l;b->next=r;l->next=r->prev=b;}
static void list_add(LH *b,LH *h){__list_add(b,h,h->next);}
static void list_add_tail(LH *b,LH *h){__list_add(b,h->prev,h);}
static void list_del(LH *b){b->prev->next=b->next;b->next->prev=b->prev;b->prev=b->next=NULL;}
static void list_move(LH *b,LH *h){list_del(b);list_add(b,h);}
static void splice(LH *s,LH *l,LH *r){
    if(!list_empty(s)){l->next=s->next;r->prev=s->prev;s->next->prev=l;s->prev->next=r;}
}
static void list_splice(LH *s,LH *h){splice(s,h,h->next);}
static void list_splice_tail(LH *s,LH *h){splice(s,h->prev,h);}
#define list_first_entry(h,t,m) container_of((h)->next,t,m)
#define list_last_entry(h,t,m) container_of((h)->prev,t,m)
#define list_first_entry_or_null(h,t,m) (list_empty(h)?NULL:list_first_entry(h,t,m))
#define list_prev_entry(i,m) container_of((i)->m.prev,typeof(*(i)),m)
#define advance(i,m,d) container_of((i)->m.d,typeof(*(i)),m)
#define loop(i,h,m,d) for(i=container_of((h)->d,typeof(*i),m);&i->m!=(h);i=advance(i,m,d))
#define loop_safe(i,j,h,m,d) for(i=container_of((h)->d,typeof(*i),m),j=advance(i,m,d);&i->m!=(h);i=j,j=advance(j,m,d))
#define list_for_each_entry(i,h,m) loop(i,h,m,next)
#define list_for_each_entry_reverse(i,h,m) loop(i,h,m,prev)
#define list_for_each_entry_safe(i,j,h,m) loop_safe(i,j,h,m,next)
#define list_for_each_entry_safe_reverse(i,j,h,m) loop_safe(i,j,h,m,prev)
"""
ENV = r"""
struct ttm_resource_manager { u64 usage; };
struct amdgpu_vram_mgr {
    struct ttm_resource_manager manager;
    struct drm_buddy mm;
    int lock;
    LH reservations_pending,reserved_pages;
    u64 vis_usage;
};
struct pci_dev {const char *name; unsigned vendor,device,subsystem_vendor,subsystem_device;};
struct amdgpu_ras {int page_rsv_lock;};
struct amdgpu_device {
    struct {struct amdgpu_vram_mgr vram_mgr;} mman;
    struct {u64 visible_vram_size,real_vram_size; int vram_width,vram_type;} gmc;
    struct amdgpu_ras ras;
    struct pci_dev *pdev;
    int asic_type,vf;
};
static char mi50_quarantine_bdf[16];
#define AMDGPU_GPU_PAGE_SHIFT 12
#define AMDGPU_GPU_PAGE_SIZE 4096
#define PAGE_SIZE 4096
#define AMDGPU_VRAM_TYPE_HBM 6
#define CHIP_VEGA20 20
#define amdgpu_ras_get_context(a) (&(a)->ras)
#define amdgpu_ras_check_critical_address(a,s) false
#define amdgpu_sriov_vf(a) ((a)->vf)
#define pci_name(p) ((p)->name)
#define dev_info(...) ((void)0)
#define amdgpu_vram_mgr_block_start(b) drm_buddy_block_offset(b)
#define amdgpu_vram_mgr_block_size(b) (4096UL << drm_buddy_block_order(b))
#define atomic64_add(x,p) (*(p)+=(x))
#define dev_dbg(...) ((void)0)
#define spin_lock(p) ((void)0)
#define spin_unlock(p) ((void)0)
#define mutex_lock(p) do {assert(!*(p)); *(p)=1;} while(0)
#define mutex_unlock(p) do {assert(*(p)); *(p)=0;} while(0)
"""
TEST = r"""
#define M (1UL<<20)
#define VRAM (16368*M)
#define BASE (15616*M)
static const u64 pfns[]={0x3d1e05,0x3d0a25,0x3d1e45,0x3d1e85};
static void simulate(u64 size,int conflict){
    struct amdgpu_device dev={0};
    dev.gmc.visible_vram_size=256*M;
    struct amdgpu_vram_mgr *mgr=&dev.mman.vram_mgr;
    struct drm_buddy *mm=&mgr->mm;
    INIT_LIST_HEAD(&mgr->reservations_pending);
    INIT_LIST_HEAD(&mgr->reserved_pages);
    assert(!drm_buddy_init(mm,VRAM,4096));
    struct pci_dev pci={"0000:03:00.0",0x1002,0x66a1,0x1002,0x081e};
    dev.pdev=&pci;
    dev.asic_type=CHIP_VEGA20;
    dev.gmc.vram_type=AMDGPU_VRAM_TYPE_HBM;
    dev.gmc.real_vram_size=VRAM;
    dev.gmc.vram_width=4096;
    strcpy(mi50_quarantine_bdf,"");
    assert(!mi50_quarantine_range(&dev) && mm->avail==VRAM);
    strcpy(mi50_quarantine_bdf,"0000:0c:00.0");
    assert(!mi50_quarantine_range(&dev) && mm->avail==VRAM);
    strcpy(mi50_quarantine_bdf,pci.name);
    dev.vf=1;
    assert(!mi50_quarantine_range(&dev) && mm->avail==VRAM);
    dev.vf=0;
    pci.subsystem_device=0;
    assert(!mi50_quarantine_range(&dev) && mm->avail==VRAM);
    pci.subsystem_device=0x081e;
    dev.gmc.real_vram_size-=M;
    assert(mi50_quarantine_range(&dev)==-EINVAL && mm->avail==VRAM);
    dev.gmc.real_vram_size=VRAM;
    LIST_HEAD(held);
    if(conflict) {
        u64 busy=pfns[0]*4096;
        assert(!drm_buddy_alloc_blocks(mm,busy,busy+4096,4096,4096,&held,DRM_BUDDY_RANGE_ALLOCATION));
    }
    int rc=size==64*M?mi50_quarantine_range(&dev):amdgpu_vram_mgr_reserve_range(mgr,BASE,size);
    assert(rc==(conflict?-EBUSY:0));
    if(conflict) {
        assert(amdgpu_vram_mgr_query_page_status(mgr,BASE)==-EBUSY);
        assert(!mgr->manager.usage && mm->avail==VRAM-4096);
        puts("Occupied page control: range pending, candidate returned -EBUSY. Probe would abort.");
        puts("Separately exercise the underlying manager retry after freeing the busy page.");
        drm_buddy_free_list(mm,&held,0);
        mutex_lock(&mgr->lock);
        amdgpu_vram_mgr_do_reserve(&mgr->manager);
        mutex_unlock(&mgr->lock);
    }
    assert(mm->avail==VRAM-size && mgr->manager.usage==size && !mgr->vis_usage);
    assert(list_empty(&mgr->reservations_pending) && list_is_singular(&mgr->reserved_pages));
    for(u64 x=BASE;x<BASE+size;x+=4096)
        assert(!amdgpu_vram_mgr_query_page_status(mgr,x));
    for(int i=0;i<4;i++) {
        assert(!amdgpu_vram_mgr_query_page_status(mgr,pfns[i]*4096));
        assert(!amdgpu_ras_reserve_page(&dev,pfns[i]));
    }
    assert(mm->avail==VRAM-size && mgr->manager.usage==size);
    assert(list_empty(&mgr->reservations_pending) && list_is_singular(&mgr->reserved_pages));
    assert(amdgpu_vram_mgr_query_page_status(mgr,BASE-4096)==-ENOENT);
    assert(amdgpu_vram_mgr_query_page_status(mgr,BASE+size)==-ENOENT);
    for(int direction=0;direction<=1;direction++){
        LIST_HEAD(jobs);
        int flags=direction?DRM_BUDDY_TOPDOWN_ALLOCATION:0;
        int count=0;
        for(;count<(VRAM-size)/(2*M);count++)
            assert(!drm_buddy_alloc_blocks(mm,0,VRAM,2*M,2*M,&jobs,flags));
        assert(mm->avail==0);
        assert(drm_buddy_alloc_blocks(mm,0,VRAM,4096,4096,&jobs,flags)==-ENOSPC);
        bool seen[8184]={0};
        struct drm_buddy_block *b;
        list_for_each_entry(b,&jobs,link) {
            u64 off=drm_buddy_block_offset(b);
            assert(drm_buddy_block_size(mm,b)==2*M && !(off%(2*M)) && off<VRAM);
            assert(!seen[off/(2*M)] && (off+2*M<=BASE || off>=BASE+size));
            seen[off/(2*M)]=true;
        }
        for(int i=0;i<8184;i++) assert(seen[i]==(i*2*M<BASE || i*2*M>=BASE+size));
        printf("%lu MiB %s %s: 4/4 covered, %lu pages excluded, %d unique 2 MiB blocks, zero overlap\n",
               size/M,conflict?"after-free":"early",direction?"top-down":"default",size/4096,count);
        drm_buddy_free_list(mm,&jobs,0);
        assert(mm->avail==VRAM-size);
    }
    struct amdgpu_vram_reservation *r=list_first_entry(&mgr->reserved_pages,struct amdgpu_vram_reservation,blocks);
    drm_buddy_free_list(mm,&r->allocated,0);
    list_del(&r->blocks);free(r);
    assert(mm->avail==VRAM);
    drm_buddy_fini(mm);
}
int main(void){
    simulate(32*M,0);
    simulate(64*M,0);
    simulate(64*M,1);
    puts("Controls passed: off, other BDF, VF, other subsystem, wrong size. No duplicate charges for four PFNs.");
    puts("PASS. CPU allocator metadata only. No GPU work or driver changes.");
}
"""


def main():
    h = read(
        "include/drm/drm_buddy.h",
        "5b6e5e0978482722e89a0bfbe46417a87d3fc1a04f29b0fc1ed1be9c3667b48c",
    )
    b = read(
        "drm_buddy.c",
        "c269b44668d3be7ec7fd69a98de1b2276c8961dcd69dad9292c648ad3a38991a",
    )
    v = read(
        "amd/amdgpu/amdgpu_vram_mgr.c",
        "55a2e5ce7728e4216adb26c8061e0b38cf23e0673f12c56ed1cee7018c1ff252",
    )
    h = (
        "\n".join(line for line in h.splitlines() if not line.startswith("#include"))
        + "\n"
    )
    b = b[
        b.index("static struct kmem_cache") : b.index(
            "EXPORT_SYMBOL(drm_buddy_alloc_blocks);"
        )
    ]
    unit = (
        SHIM
        + h
        + b
        + ENV
        + v[
            v.index("struct amdgpu_vram_reservation {") : v.index(
                "static inline bool amdgpu_is_vram_mgr_blocks_contiguous"
            )
        ]
    )
    for key in (
        "static u64 amdgpu_vram_mgr_vis_size(",
        "static void amdgpu_vram_mgr_do_reserve(",
        "int amdgpu_vram_mgr_reserve_range(",
        "int amdgpu_vram_mgr_query_page_status(",
    ):
        start = v.index(key)
        unit += v[start : v.index("\n}", start) + 2] + "\n"
    ras = read(
        "amd/amdgpu/amdgpu_ras.c",
        "5c9ac39c782deda411cfee4dc9dec9583cdee8449f5073803ddb8727ff87a67d",
    )
    gmc = read(
        "amd/amdgpu/gmc_v9_0.c",
        "7f17a8d45d2bbcfee75f249e8acac88dbf88f884a8232b688c7220c377fb6ce9",
    )
    patch = Path(__file__).resolve().with_name("mi50-experimental-range.patch")
    if (
        hashlib.sha256(patch.read_bytes()).hexdigest()
        != "8206917dd9bd3a39b18e6118383141f04fd2ac19712626dfc5958db6d5dccd3b"
    ):
        raise ValueError("Review changes to patch")
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "gmc.c").write_text(gmc)
        subprocess.run(["patch", "-s", "gmc.c", str(patch)], check=True, cwd=tmp)
        edited = Path(tmp, "gmc.c").read_text()
        for source, key in (
            (ras, "int amdgpu_ras_reserve_page("),
            (edited, "static int mi50_quarantine_range("),
        ):
            start = source.index(key)
            unit += source[start : source.index("\n}", start) + 2] + "\n"
        Path(tmp, "check.c").write_text(unit + TEST)
        subprocess.run(
            [
                "cc",
                "-std=gnu11",
                "-Wall",
                "-Werror",
                "-Wno-unused-variable",
                "-O1",
                "-fsanitize=address,undefined",
                "-fno-sanitize-recover=all",
                "-no-pie",
                "check.c",
                "-o",
                "check",
            ],
            cwd=tmp,
            check=True,
        )
        subprocess.run(["./check"], cwd=tmp, check=True)


if __name__ == "__main__":
    main()
