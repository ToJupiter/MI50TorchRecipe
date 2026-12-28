"""Offline check of the ATOM command tables of the known Vega20 legacy image."""
from pathlib import Path
from hashlib import sha256
from struct import unpack_from
import json,sys
from dataclasses import dataclass,field

LEGACY_SHA = '845de2414ef91cffad2a3996beadda5f6d2b33975b2c2eb2c7a38733f94ab10d'
def check(ok,why):
    if not ok:
        raise ValueError(why)
def u(b,i,n=2):
    check(i>=0 and i+n<=len(b),f'Out of image at {i:#x}')
    return int.from_bytes(b[i:i+n],'little')

def index(b,base):
    return [u(b,i) for i in range(base+4,base+u(b,base),2)]

# ATOM opcodes, address kinds and widths from AMDGPU atom.c and atom.h.
groups = {1:'mov',7:'and',13:'or',19:'shli',25:'shri',31:'mul',37:'div',43:'add',49:'sub',
          60:'cmp',74:'test',84:'clear',92:'mask',103:'xor',109:'shl',115:'shr'}
ops={k+i:(name,kind) for k,name in groups.items() for i,kind in enumerate([0,1,2,3,6,7])}
ops.update({123:('mul32',1),124:('mul32',2),125:('div32',1),126:('div32',2)})
simple={55:('port',2),56:('pci',1),57:('sysio',1),58:('regbase',2),80:('delay_ms',1),
        81:('delay_us',1),82:('call',1),90:('nop',0),91:('end',0),98:('post',1),
        99:('beep',0),102:('setdb',1),121:('debug',1)}
jumps=['jmp','je','jb','ja','jbe','jae','jne']
kinds=['reg','ps','ws','fb','rom','imm','pll','mc']
widths=[4,2,2,2,1,1,1,1]
offsets=[0,0,1,2,0,1,2,3]
@dataclass
class Ins:
    pc:int
    op:str=''
    dst:tuple=()
    src:tuple=()
    imm:int|None=None
    cases:dict=field(default_factory=dict)
    succ:list=field(default_factory=list)
    end:int=0
    def __str__(self):
        def fmt(t):
            if not t:return ''
            k,v,o,w=t
            return hex(v) if k=='imm' else f'{k}[{v:#x}].{o}:{w}'
        return ' '.join(e for e in (f'{self.pc:04x}',self.op,fmt(self.dst),fmt(self.src),
                    hex(self.imm) if self.imm!=None else '',str(self.cases) if self.cases else '') if e)
def decode(b,base,pc):
    x=Ins(pc)
    def take(n=1):
        nonlocal pc
        val=u(b,pc,n)
        pc+=n
        return val
    def operand(kind,a):
        w=widths[a]
        val=take(w if kind==5 else 2 if kind in (0,4) else 1)
        return (kinds[kind],val,0 if kind==5 else offsets[a],w)
    op=take()
    if op in simple:
        x.op,n=simple[op]
        if n:x.imm=take(n)
    elif op in ops or op in [59,66]:
        a=take()
        align=(a>>3)&7
        if op in ops:
            x.op,d=ops[op]
            da=0 if align==0 else [1,2,3,0][a>>6] if align<=3 else 4+(a>>6)
            x.dst=operand(d,align if x.op in ('clear','shli','shri') else da)
        else:
            x.op='fbbase' if op==59 else 'switch'
        if x.op=='mask':
            x.imm=take(widths[align])
        if x.op in ('shli','shri'):
            x.src=operand(5,4)
        elif x.op!='clear':
            x.src=operand(a&7,align)
        if x.op=='switch':
            while u(b,pc)!=0x5a5a:
                check(take()==0x63,'Unexpected switch case')
                val=take(widths[align])
                tgt=base+take(2)
                x.cases[val]=tgt
                x.succ.append(tgt)
            take(2)
    elif 67<=op<=73:
        x.op=jumps[op-67]
        x.imm=base+take(2)
        x.succ.append(x.imm)
    elif op==122:
        x.op='data'
        x.imm=take(2)
        pc+=x.imm
    else:
        raise ValueError(f'Unsupported opcode {op:#x} at {x.pc:#x}')
    if x.op not in ('jmp','end'):
        x.succ.append(pc)
    x.end=pc
    return x
def trace(b,base):
    lo,hi=base+6,base+u(b,base)
    todo=[lo]
    ins={}
    occupied=set()
    while todo:
        pc=todo.pop()
        if pc in ins: continue
        check(lo<=pc<hi,f'Bad target {pc:#x}, table {base:#x}')
        x=decode(b,base,pc)
        check(x.end<=hi and occupied.isdisjoint(range(pc,x.end)), f'Crossed instruction at {pc:#x}')
        ins[pc]=x
        occupied.update(range(pc,x.end))
        todo+=x.succ
    return dict(sorted(ins.items()))
def decode_all(b):
    r=u(b,0x48)
    check(b[r+4:r+8]==b'ATOM','Not ATOM')
    c=index(b,u(b,r+30))
    d=index(b,u(b,r+32))
    return c,d,{i:trace(b,p) for i,p in enumerate(c) if p}

def inspect(b,amd):
    check(sha256(b).hexdigest()==LEGACY_SHA and len(b)==59904 and sum(b)%256==0,
          "Requires this board's saved 59,904-byte ATOM image")
    c,d,t=decode_all(b)
    v,m=d[28],d[24]
    check(b[v+2:v+4]==bytes([2,3]) and b[m+2:m+4]==bytes([3,3]),"Unexpected revisions")
    profile=v+24
    profiles=[]
    for mod in range(b[v+20]):
        profiles.append(dict(index=mod,base=hex(profile),mask_at=hex(profile+4),
                             mask=hex(u(b,profile+4,4)),count=b[profile+24],
                             width=1<<b[profile+25],MiB=u(b,profile,4)))
        profile+=u(b,profile+20)
    check(profile==v+u(b,v+4),'Inconsistent module sizes')
    start,length=u(b,m+8,4),u(b,m+12,4)
    psp=u(b,u(b,0x48)+36,4)
    check(b[psp:psp+4]==b'$PSP','Expected PSP directory')
    entries=[unpack_from('<IIQ',b,psp+16+i*16) for i in range(u(b,psp+8,4))]
    matching=[e for e in entries if e[2]==start and e[1]>=length]
    check(len(matching)==1,'Unexpected UMC directory match')
    import re
    files=['amdgpu/umc_v6_1.c','amdgpu/df_v3_6.c','include/asic_reg/df/df_3_6_sh_mask.h']
    sources=[(amd/f).read_text() for f in files]
    umc,df,fields=sources
    tbl=umc.split('umc_v6_1_channel_idx_tbl[',1)[1].split('= {',1)[1].split('};',1)[0]
    order=list(map(int,re.findall(r'\d+',tbl)))
    check(sorted(order)==list(range(32)) and order[5]==20,'Unexpected channel permutation')
    raw=df.split('df_v3_6_channel_number[] = {',1)[1].split('};',1)[0]
    counts=list(map(int,re.findall(r'\d+',raw)))
    def fieldval(suffix):
        return int(re.search(r'^#define\s+DF_CS_UMC_AON0_DramBaseAddress0__IntLvNumChan'+suffix+
                             r'\s+(0x[0-9A-Fa-f]+)',fields,re.M)[1],16)
    maximum=fieldval('_MASK')>>fieldval('__SHIFT')
    check(maximum==15 and len(counts)==15 and 'fb_channel_number = 0;' in df,
          'Unexpected DF fallback')
    results=[counts[k] if k<len(counts) else counts[0] for k in range(maximum+1)]
    check(31 not in results,'Review new driver')
    refs=lambda num:[dict(cmd=i,instruction=hex(x.pc)) for i,q in t.items()
                     for x in q.values() if x.op=='setdb' and x.imm==num]
    edges={i:sorted(set(x.imm for x in q.values() if x.op=='call')) for i,q in t.items()}
    selected=[0,11,14,18,62,63,64]
    example=256
    old=example*32
    compact=example*31
    return dict(scope="Static ATOM control flow, driver data and counterfactual arithmetic only. No firmware is run.",
        legacy=dict(sha256=LEGACY_SHA,bytes=len(b),end_exclusive=hex(len(b)),vram_info=hex(v),
                    umc_info=hex(m),profiles=profiles,clock_patch=hex(v+u(b,v+6)),
                    dram_data_remap_offset=u(b,v+12)),
        absent_ucode=dict(start=hex(start),length=length,end_exclusive=hex(start+length),
                          bytes_in_legacy=max(0,min(length,len(b)-start)),PSP_directory=hex(psp),
                          PSP_directory_entries=len(entries),entries_outside_legacy=sum(offset>=len(b) for _,_,offset in entries),
                          corresponding_type=hex(matching[0][0]),entry_bytes=matching[0][1]),
        atom=dict(command_slots=len(c),populated=len(t),reachable_instructions=sum(map(len,t.values())),
                  explicit_VRAM_Info=refs(28),explicit_UMC_Info=refs(24),
                  selected_tables={i:dict(start=hex(c[i]),calls=edges[i],rom_operand_instructions=[
                      str(x) for x in t[i].values() if x.src[:1]==('rom',)]) for i in selected}),
        driver=dict(source_sha256={f:sha256(s.encode()).hexdigest() for f,s in zip(files,sources)},
                    channels_by_umc=[order[k:k+4] for k in range(0,32,4)],
                    logical_20=dict(UMC=1,instance=1,array_index=order.index(20),ras_bit=20,VBIOS_bit=None),
                    DF_code_to_driver_return=results,DF_out_of_range_fallback_codes=[15],
                    DF_zero_return="No channel count decoded",supported_31_in_decoder=False),
        illustrative_arithmetic=dict(assumption="Same equal 256-byte striping as RAS. The alternative dense 31-way example is illustrative, not a hardware observation.",
            MiB_still_targeting_missing_channel_in_15_5_GiB=15872//32,
            channel0_local_offset=hex(example),existing_address=hex(old),existing_page=old//4096,
            hypothetical_dense_address=hex(compact),hypothetical_dense_page=compact//4096))
if __name__=='__main__':
    if len(sys.argv)!=3:sys.exit('Usage: python3 mi50-atom-inspect.py LEGACY_FILE AMD_SOURCE_ROOT')
    path=Path(sys.argv[1])
    check(path.is_file(),'Expected a saved regular file')
    print(json.dumps(inspect(path.read_bytes(),Path(sys.argv[2])),indent=2))
