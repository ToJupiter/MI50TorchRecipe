"""Reproduce the Vega20 ATOM test with local matching AMDGPU sources, on CPU.
The program has no GPU access or ROM output. Requires Python 3.10+, GCC and ASan/UBSan.
Pass the cached legacy file and the directory containing amdgpu/ and include/.
"""
from hashlib import sha256
from pathlib import Path
import subprocess, sys, tempfile

PINS = {
'amdgpu/atom.c':'1a462d145308ba6754925f2d208cc3d33dcb427c7f00ecbf760152d26cf8ba84',
'amdgpu/atom.h':'6157ba431d5fd2ce19fa40508becd293665ad4ada529b3f76179d509c2b9e3e6',
'include/atom-bits.h':'d885526a0ebf5f47c4a0daadf3a0c9c6f3281b46d88cc857a98c01e893df6301'}
ROM_SHA='845de2414ef91cffad2a3996beadda5f6d2b33975b2c2eb2c7a38733f94ab10d'
pre = r"""
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <assert.h>
#include <errno.h>
typedef uint32_t u32;
typedef uint64_t u64;
struct mutex {int stub;};
#define mutex_lock(p) ((void)0)
#define mutex_unlock(p) ((void)0)
#define kcalloc(a,b,f) calloc(a,b)
#define kfree(a) free(a)
#define udelay(n) ((void)0)
#define mdelay(n) ((void)0)
#define msleep(n) ((void)0)
#define drm_can_sleep() 1
#define jiffies 1ul
#define time_after(a,b) ((a)>(b))
#define jiffies_to_msecs(n) (n)
#define ATOM_TABLE_NAMES_CNT 0
#define ATOM_IO_NAMES_CNT 0
#define ATOM_OP_NAMES_CNT 0
#define get_unaligned_le32(p) (*(p))
#define cpu_to_le32(x) (x)
#define do_div(a,b) ((a)/=(b))
#define upper_32_bits(a) ((a)>>32)
#define lower_32_bits(a) ((uint32_t)(a))
#define pr_info(...) do { fprintf(stderr,__VA_ARGS__);abort(); } while(0)
#define DRM_ERROR(...) pr_info(__VA_ARGS__)
#define printk(...) pr_info(__VA_ARGS__)
#define N 59904
static uint8_t image[N];
static unsigned steps,flip_byte,flip_mask;
static unsigned char readbytes[N];
static unsigned byte_at(int p) {
    assert(p>=0 && p<N);
    readbytes[p]=1;
    return image[p] ^ (p==flip_byte ? flip_mask:0);
}
static unsigned visited[81];
"""
post = r"""
// No device I/O. Only mock callback arguments are recorded.
static struct trace {
    uint32_t ps[32], ops[8192][2], n, db, steps;
    uint16_t pc[32768];
} actual,expected;
static unsigned indirect, module, trained, alt;
static void write_sim(struct card_info *c,uint32_t reg,uint32_t value) {
    assert(actual.n<8192);
    actual.ops[actual.n][0]=reg;
    actual.ops[actual.n++][1]=value;
    if(reg==0) indirect=value>>2;
    if(reg==1 && indirect==0x15c58) trained=value&255;
}
static uint32_t read_sim(struct card_info *c,uint32_t reg) {
    if(reg==0x50) return module<<16;
    if(reg==0x4d) return 0xfe000000;
    if(reg==0xde3) return 16384;
    if(reg==1) {
        if(indirect==0x16061) return 0x80000000u;
        if(indirect==0x12d91) return 0x800000ffu;
        if(indirect==0x15c58) return (trained<<8)|trained;
        if(indirect==0x15c89) return alt;
    }
    return 0;
}
static uint32_t scratch[16384];
static unsigned char collected[N];
static unsigned checkreads(uint32_t maskbase) {
    for(unsigned k=0;k<4;k++) if(readbytes[maskbase+k])return 1;
    return 0;
}
static void run(unsigned cmd,unsigned param,unsigned param1,unsigned pos,unsigned bit) {
    memset(&actual,0,sizeof(actual));
    memset(readbytes,0,sizeof readbytes);
    memset(scratch,0,sizeof scratch);
    flip_byte=pos; flip_mask=bit;
    steps=indirect=trained=0;
    struct card_info card={.reg_read=read_sim,.reg_write=write_sim};
    struct atom_context ctx={.card=&card,.bios=image,.cmd_table=0x9184,.data_table=0x922a,
        .scratch=scratch,.scratch_size_bytes=sizeof scratch};
    actual.ps[0]=param; actual.ps[1]=param1;
    int r=amdgpu_atom_execute_table(&ctx,cmd,actual.ps,32);
    assert(!r);
    actual.db=ctx.data_block;
    actual.steps=steps;
}
static unsigned baseline,variants,controls,bytehits;
static const unsigned profiles[]={0xd8b4,0xd8d5,0xd906};
static void test(unsigned cmd,unsigned p,unsigned p1) {
    run(cmd,p,p1,N,0);
    expected=actual;
    baseline++;
    for(unsigned j=0;j<N;j++) if(readbytes[j]) collected[j]=1;
    for(int m=0;m<3;m++) {
        unsigned address=profiles[m]+4;
        bytehits+=checkreads(address);
        assert(!readbytes[profiles[m]+24] && !readbytes[profiles[m]+25]);
        // Separately model a changed channel count returned to this interpreter.
        run(cmd,p,p1,profiles[m]+24,32u^31u);
        assert(!memcmp(&actual,&expected,sizeof(actual)));
        for(unsigned k=0;k<32;k++) {
            run(cmd,p,p1,address+k/8,1u<<(k%8));
            for(int n=0;n<3;n++) bytehits+=checkreads(profiles[n]+4);
            assert(!memcmp(&actual,&expected,sizeof(actual)));
            variants++;
        }
    }
    if(cmd==14) {
        assert(expected.ps[0]==16384 && expected.db==profiles[module]);
        run(cmd,p,p1,profiles[module],1);
        assert(actual.ps[0]==16385);
        controls++;
    }
    if(cmd==63 && module==1 && p==(0x03000000|100000) && alt==0) {
        assert(expected.db==0xdb6e + 0x58);
        assert(collected[0xdb72]);
        run(cmd,p,p1,0xdb72,1);
        assert(expected.n==actual.n && memcmp(expected.ops,actual.ops,sizeof(actual.ops)));
        controls++;
    }
}
int main(void) {
    // Inputs in 10 kHz units are synthetic. No GPU or firmware runs here.
    assert(fread(image,1,N,stdin)==N);
    const unsigned freqs[]={16700,30000,35000,50000,80000,100000,110000,120000,140000};
    for(module=0;module<3;module++) {
        test(14,0,0); test(62,0,0);
        test(64,1,0); test(64,2,0);
        test(0,30000,100000);
        for(alt=0;alt<2;alt++) {
            for(unsigned i=0;i<sizeof(freqs)/sizeof(freqs[0]);i++) {
                unsigned f=freqs[i];
                test(63,0x03000000|f,0);
                test(11,f,0);
            }
        }
        alt=0;
    }
    assert(!bytehits && controls==4 && baseline==123 && variants==11808);
    printf("baseline_cases=%u one_bit_variants=%u variant_differences=0 mask_reads=%u positive_controls=%u\n",baseline,variants,bytehits,controls);
    printf("single_profile_count_31_cases=%u count_differences=0\n",baseline*3);
    printf("visited_commands=");
    for(int i=0;i<81;i++) if(visited[i]) printf(" %d",i);
    printf("\nVRAM_Info byte reads including interpreter fetch widths, inclusive ranges\n");
    for(int k=0xd89c;k<0xe4aa;k++) if(collected[k]) {
        printf("0x%x-",k);
        while(k+1<0xe4aa && collected[k+1]) k++;
        printf("0x%x\n",k);
    }
}
"""
def read_exact(path, expected):
    if not path.is_file(): raise ValueError("Expected a regular file")
    data=path.read_bytes()
    if sha256(data).hexdigest()!=expected: raise ValueError("Unexpected file digest for "+path.name)
    return data

def run(rom,src):
    image=read_exact(rom,ROM_SHA)
    code,header,bits=[read_exact(src/p,digest).decode() for p,digest in PINS.items()]
    header=header[:header.index('#include "atom-types.h"')].replace('#include <linux/types.h>','')+'\n#endif\n'
    core=code[code.index('#define ATOM_COND_ABOVE'):code.index('static int atom_iio_len')]
    bits=bits.replace('return ((unsigned char *)bios)[ptr];','return byte_at(ptr);')
    core=core.replace('op = CU8(ptr++);','''if (++steps>=32768) { fprintf(stderr,"loop cmd %d at %x\\n", index,ptr); abort(); }
        assert(ptr>=base+6 && ptr<base+len && index>=0 && index<81);
        visited[index]=1; actual.pc[steps]=ptr; op = CU8(ptr++);''')
    decl,body=post.split('static unsigned indirect,',1)
    harness=pre+header+bits+decl+core+'static unsigned indirect,'+body
    with tempfile.TemporaryDirectory() as folder:
        executable=Path(folder)/'replay'
        subprocess.run(['gcc','-O1','-g','-fno-omit-frame-pointer','-no-pie','-fsanitize=address,undefined','-fno-sanitize-recover=all','-x','c','-','-o',str(executable)],input=harness.encode(),check=True,timeout=30)
        subprocess.run([str(executable)],input=image,check=True,timeout=30)
if __name__=='__main__':
    if len(sys.argv)!=3: sys.exit('Usage: python3 mi50-atom-replay.py LEGACY_FILE AMD_SOURCE_ROOT')
    run(Path(sys.argv[1]),Path(sys.argv[2]))
