#!/usr/bin/env python3
"""CPU-only replay for AMD DKMS 6.14.14-2226257. No DRM, sysfs or hardware access.

Builds extracted vendor functions with simulated storage, allocation, device
callbacks and locking. Requires the matching unmodified sources, cc and patch.
Run as a normal user with the patch, mi50-page-audit.py and mi50-eeprom.txt
in the same directory. The supplied v1 text is reconstructed into 116 bytes,
then decoded by the vendor C function before exercising the two driver paths.
"""
from pathlib import Path
import hashlib
import os
import runpy
import subprocess
import sys
import tempfile

SOURCE = Path('/usr/src/amdgpu-6.14.14-2226257.24.04/amd/amdgpu')
PATCH = Path(__file__).with_name('mi50-vega20-ras-restore.patch')
DIGESTS = {
    'amdgpu_ras.c': '5c9ac39c782deda411cfee4dc9dec9583cdee8449f5073803ddb8727ff87a67d',
    'amdgpu_gmc.c': 'd1f9f8686a4e0802c45a30c971c14e667fb4364339eead17886ede94c28c3462',
    'amdgpu_umc.c': 'c02bc1d00ed97cfe59d41e3d095adcfaea6ae546432c53ea61b7059af2a8191d',
    'amdgpu_ras_eeprom.c': '96543667ee2185f1f790cfc6882e1975837e1465f7401702dba0caae317480ab',
}
PATCHED_RAS = '5954119557c2e47dc756d4e63abedee649962ab2bef1f58ae4dcfc7e36664a36'

def checked(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise SystemExit('Unrecognized input: ' + path.name)
    return data.decode()

def body(src, signature):
    start = src.index('\n' + signature) + 1
    return src[start:src.index('\n}', start)+2] + '\n'

SHIM = r"""
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
typedef uint32_t u32;
typedef uint64_t __le64;
#define le64_to_cpu(x) (x)
#define AMDGPU_GPU_PAGE_SHIFT 12
#define UMC_NPS_SHIFT 40
#define UMC_NPS_MASK 0xffULL
#define RAS_TABLE_VER_V1 0x10000
#define RAS_TABLE_VER_V3 0x30000
#define IP_VERSION(x,y,z) (((x)<<16) | ((y)<<8) | (z))
#define IP_VERSION_MAJ(v) ((v)>>16)
#define amdgpu_ip_version(a,b,c) ((a)->ip)
#define amdgpu_sriov_vf(a) false
#define amdgpu_gmc_get_vf_memory_partition(a) (abort(), 0)
#define amdgpu_ras_get_context(a) ((a)->psp.ras_context.ras)
#define kcalloc(n,s,g) calloc(n,s)
#define kmalloc(n,g) malloc(n)
#define kfree free
#define ALIGN(x,a) (((x)+(a)-1)&~((a)-1))
#define dev_warn(a,...) ((void)0)
#define dev_err(a,...) ((void)0)
#define amdgpu_bad_page_threshold (-1)
#define amdgpu_ras_is_rma(a) false
#define amdgpu_ras_eeprom_init(c) 0
#define amdgpu_dpm_send_hbm_bad_pages_num(a,n) ((void)0)
#define amdgpu_dpm_send_hbm_bad_channel_flag(a,n) ((void)0)
#define amdgpu_ras_eeprom_reset_table(c) (abort(),1)
#define amdgpu_ras_save_bad_pages(a,n) (abort(),1)
#define amdgpu_umc_pa2mca(...) (abort(),1)
#define amdgpu_ras_mca2pa(...) (abort(),1)
#define amdgpu_ras_mca2pa_by_idx(...) (abort(),1)
enum amdgpu_memory_partition { UNKNOWN_MEMORY_PARTITION_MODE=0, AMDGPU_NPS1_PARTITION_MODE=1 };
struct eeprom_table_record {
    union { uint64_t address; uint64_t offset; };
    uint64_t retired_page, ts;
    int err_type;
    unsigned char bank, mem_channel, mcumc_id;
};
struct ras_err_handler_data { int count, space_left; struct eeprom_table_record *bps; };
struct amdgpu_ras_eeprom_control {
    struct {unsigned version;} tbl_hdr;
    unsigned ras_num_recs, ras_num_pa_recs, ras_num_mca_recs, ras_num_bad_pages;
    bool is_eeprom_valid;
};
struct amdgpu_ras {
    int recovery_lock;
    bool update_channel_flag;
    struct amdgpu_ras_eeprom_control eeprom_control;
    struct ras_err_handler_data *eh_data;
};
struct ras_err_data { struct eeprom_table_record *err_addr; int err_addr_cnt, err_addr_len; };
struct ta_ras_query_address_output { struct { uint64_t pa; } pa; };
struct amdgpu_device;
struct umc_ops {
    int (*convert_ras_err_addr)(struct amdgpu_device *,struct ras_err_data *,void *,
                                struct ta_ras_query_address_output *,bool);
    void (*get_retire_flip_bits)(struct amdgpu_device *);
};
struct gmc_ops {enum amdgpu_memory_partition (*query_mem_partition_mode)(struct amdgpu_device *);};
struct nbio_ops {enum amdgpu_memory_partition (*get_memory_partition_mode)(struct amdgpu_device *, u32 *);};
struct amdgpu_device {
    unsigned ip;
    struct { struct {struct amdgpu_ras *ras;} ras_context; } psp;
    struct { struct umc_ops *ras; unsigned retire_unit; } umc;
    struct { struct gmc_ops *gmc_funcs; } gmc;
    struct { struct nbio_ops *funcs; } nbio;
};
static void mutex_lock(int *p) {assert(!*p); *p=1;}
static void mutex_unlock(int *p) {assert(*p); *p=0;}
static struct eeprom_table_record records[8];
static uint64_t reserved[8];
static unsigned calls;
static int amdgpu_ras_reserve_page(struct amdgpu_device *a, uint64_t pfn) {
    assert(amdgpu_ras_get_context(a)->recovery_lock && calls < 8);
    reserved[calls++]=pfn;
    return 0;
}
static int amdgpu_ras_eeprom_read(struct amdgpu_ras_eeprom_control *c,
                                  struct eeprom_table_record *out, unsigned n) {
    assert(n == c->ras_num_recs && n <= 8);
    memcpy(out,records,n*sizeof(*out));
    return 0;
}
static int amdgpu_ras_eeprom_check(struct amdgpu_ras_eeprom_control *c) {
    assert(c->ras_num_pa_recs==c->ras_num_recs);
    c->ras_num_bad_pages=c->ras_num_pa_recs;
    return 0;
}
"""

TEST = r"""
static void replay(const char *name, unsigned n, bool live, bool tag, bool duplicate) {
    const uint64_t pfns[]={0x3d1e05,0x3d0a25,0x3d1e45,0x3d1e85};
    const uint64_t addresses[]={0x1e8f0200,0x1e851240,0x1e8f2200,0x1e8f4200};
    const uint64_t times[]={0x6b308967,0x6b308982,0x6b30ba2d,0x6b30df80};
    struct ras_err_handler_data data={0};
    struct amdgpu_ras con={.eh_data=&data};
    struct umc_ops ops={0};
    struct gmc_ops gmc={.query_mem_partition_mode=amdgpu_gmc_query_memory_partition};
    struct nbio_ops nbio={0};
    struct amdgpu_device a={.ip=IP_VERSION(6,1,1),.psp.ras_context.ras=&con,
        .umc={.ras=&ops,.retire_unit=1},.gmc.gmc_funcs=&gmc,.nbio.funcs=&nbio};
    struct amdgpu_ras_eeprom_control *c=&con.eeprom_control;
    c->tbl_hdr.version=RAS_TABLE_VER_V1;
    c->ras_num_recs=live ? 0 : n;
    c->is_eeprom_valid=true;
    calls=0;
    memset(reserved,0,sizeof(reserved));
    for (unsigned i=0; i<n; i++) {
        unsigned row=duplicate && i==n-1 ? 0 : i;
        __decode_table_record_from_buf(c,&records[i],table+20+row*24);
        assert(records[i].retired_page==pfns[row] && records[i].address==addresses[row]);
        assert(records[i].ts==times[row] && records[i].err_type==2 && records[i].bank==0);
        assert(records[i].mem_channel==20 && records[i].mcumc_id==1);
        if (tag) records[i].retired_page |= 1ULL << 40;
    }
    assert(amdgpu_gmc_query_memory_partition(&a)==UNKNOWN_MEMORY_PARTITION_MODE);
    int ret=live ? amdgpu_ras_add_bad_pages(&a,records,n,false)
                 : amdgpu_ras_init_badpage_info(&a);
    printf("%-9s %-17s rc=%d table_valid=%d restored=%d reserve_calls=%u",
            PATCHED?"candidate":"stock",name,ret,c->is_eeprom_valid,data.count,calls);
    for (unsigned i=0; i<calls; i++) printf(" 0x%08lx",(unsigned long)reserved[i]);
    puts("");
    unsigned expected=(!n || (!live && !PATCHED)) ? 0 : n-duplicate;
    assert(!ret && !con.recovery_lock && calls==expected && data.count==(int)expected);
    assert(c->is_eeprom_valid==(live || !n || PATCHED));
    for (unsigned i=0; i<expected; i++) {
        assert(reserved[i]==pfns[i] && data.bps[i].retired_page==pfns[i]);
        assert(data.bps[i].address==addresses[i] && data.bps[i].mem_channel==20);
        assert(data.bps[i].mcumc_id==1 && data.bps[i].ts==times[i]);
    }
    if (!live && n && PATCHED) assert(c->ras_num_bad_pages==n);
    free(data.bps);
}
int main(void) {
    assert(sizeof(table)==116);
    unsigned sum=0;
    for (unsigned i=0; i<sizeof(table);i++) sum+=table[i];
    assert((sum & 255)==0 && table[16]==0x9c);
    replay("live_add",4,true,false,false);
    replay("empty_boot",0,false,false,false);
    replay("four_page_boot",4,false,false,false);
    if (PATCHED) {
        replay("one_page_boot",1,false,false,false);
        replay("tagged_boot",4,false,true,false);
        replay("duplicate_boot",4,false,false,true);
    }
    return 0;
}
"""

def run():
    if os.geteuid() == 0:
        raise SystemExit('Use an unprivileged shell.')
    if sys.byteorder!='little':
        raise SystemExit('The replay shim requires a little-endian host.')
    audit=runpy.run_path(str(PATCH.with_name('mi50-page-audit.py')))
    detail,pages,raw=audit['decode_table'](PATCH.with_name('mi50-eeprom.txt').read_text())
    if pages!=audit['BASE'] or detail['channel_counts']!={20:4} or len(raw)!=116:
        raise SystemExit('Expected the four original MI50 records.')
    print('Input: 4 supplied UE records, UMC 1, channel 20, 116 bytes, checksum 0x9c verified.',flush=True)
    ras,gmc,umc,eeprom = [checked(SOURCE/name,digest) for name,digest in DIGESTS.items()]
    with tempfile.TemporaryDirectory() as folder:
        tmp=Path(folder)
        original=tmp/'source.c'
        original.write_text(ras)
        subprocess.run(['patch','--silent','--batch','--fuzz=0',original],
                       input=PATCH.read_bytes(),check=True,cwd=tmp)
        modified=checked(original,PATCHED_RAS)
        for patched,src in enumerate([ras,modified]):
            unit=SHIM
            unit+='static unsigned char table[]={' + ','.join(map(str,raw)) + '};\n'
            unit+=body(eeprom,'static void\n__decode_table_record_from_buf(')
            for func in ['amdgpu_gmc_get_memory_partition','amdgpu_gmc_query_memory_partition']:
                unit+=body(gmc,'enum amdgpu_memory_partition\n'+func+'(')
            unit+=body(umc,'int amdgpu_umc_pages_in_a_row(')
            start=src.index('\nstatic bool amdgpu_ras_check_bad_page_unlock(',src.index('static int amdgpu_ras_load_bad_pages('))
            unit+=body(src[start:],'static bool amdgpu_ras_check_bad_page_unlock(')
            for func in ['static int amdgpu_ras_realloc_eh_data_space',
                         'static int __amdgpu_ras_restore_bad_pages',
                         'static int __amdgpu_ras_convert_rec_array_from_rom',
                         'static int __amdgpu_ras_convert_rec_from_rom',
                         'int amdgpu_ras_add_bad_pages',
                         'static int amdgpu_ras_load_bad_pages',
                         'int amdgpu_ras_init_badpage_info']:
                unit+=body(src,func+'(')
            (tmp/'replay.c').write_text(unit+TEST)
            subprocess.run(['cc','-std=gnu11','-O1','-Wall','-Werror',
                            '-fsanitize=address,undefined','-fno-sanitize-recover=all',
                            '-fno-omit-frame-pointer','-no-pie',f'-DPATCHED={patched}',
                            'replay.c','-o','replay'],cwd=tmp,check=True)
            subprocess.run([tmp/'replay'],cwd=tmp,check=True)
    print('PASS. Simulated reservation requests only. No GPU or EEPROM access.')

if __name__=='__main__':
    run()
