#!/usr/bin/env python3
"""Read-only page audit for this MI50. No GPU jobs or device writes.

Without arguments, compare current reserved pages to the four-page baseline.
--table FILE (or --table - for stdin) decodes the v1 AMDGPU debugfs text.
--offline skips live sysfs and checks a supplied table against the baseline.
Do not run this script under sudo. Only reading the kernel table needs root.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import struct
import sys

BASE = {0x3D1E05, 0x3D0A25, 0x3D1E45, 0x3D1E85}
DEVICE = Path('/sys/bus/pci/devices/0000:03:00.0')
PP_HASH = '3d341947c3b5613e296d768ad35b654a46b485f77576099c5a1c7d9920d9ffe6'
# UMC 6.1.1 channel indices by controller and channel instance.
CHANNELS = ((2,18,11,27),(4,20,13,29),(1,17,8,24),(7,23,14,30),
            (10,26,3,19),(12,28,5,21),(9,25,0,16),(15,31,6,22))

def require(ok, message):
    if not ok:
        raise ValueError(message)

def fmt(values):
    return [f'0x{x:08x}' for x in sorted(values)]

def live():
    def read(rel):
        return (DEVICE / rel).read_text().strip()
    require([read(x) for x in ('vendor','device','subsystem_device','vbios_version')]
            == ['0x1002','0x66a1','0x081e','113-D1640600-104'],
            'Unexpected GPU identity or VBIOS. Confirm the card and BDF before comparison.')
    cap, = (DEVICE/'hwmon').glob('hwmon*/power1_cap')
    p = {}
    for line in read('ras/gpu_vram_bad_pages').splitlines():
        m = re.fullmatch(r'(0x[\da-fA-F]+)\s*:\s*(0x[\da-fA-F]+)\s*:\s*([RFP])',line)
        require(m and int(m[2],16)==4096,'Unrecognized RAS page format or page size.')
        page = int(m[1],16)
        require(page not in p,'Repeated sysfs PFN.')
        p[page]=m[3]
    info = dict(driver_source_id=Path('/sys/module/amdgpu/srcversion').read_text().strip(),
                power_cap_w=int(cap.read_text())/1e6,
                dpm=read('power_dpm_force_performance_level'),
                powerplay_match=hashlib.sha256((DEVICE/'pp_table').read_bytes()).hexdigest()==PP_HASH,
                pages={f'0x{k:08x}':v for k,v in p.items()},
                missing_baseline_pages=fmt(BASE-set(p)),additional_pages=fmt(set(p)-BASE),
                unreserved_pages=fmt(k for k,v in p.items() if v!='R'))
    return info, set(p)

def decode_table(text):
    lines = [line.split() for line in text.splitlines() if line.strip()]
    require(len(lines)>=3 and lines[0][:2]==['Signature','Version'] and
            lines[2][-3:]==['MemChl','MCUMCID','RetiredPage'],'Expected ras_eeprom_table text.')
    sig,ver,first,size,check = (int(x,16) for x in lines[1])
    require(sig==0x414d4452 and ver==0x10000 and first==20,
            'Expected a normal, unwrapped Vega20 v1 table.')
    require(20+24*(len(lines)-3)==size and size<=262144,'Unexpected or truncated table size.')
    data=bytearray(struct.pack('<5I',sig,ver,first,size,check))
    result=[]
    for i,fields in enumerate(lines[3:]):
        idx,offs,typ,bank,ts,addr,ch,mc,pfn = fields
        require(int(idx)==i and int(offs,16)==20+i*24,'Nonsequential record or offset.')
        require(typ=='ue','Unexpected error type for this investigation.')
        bank,ts,addr,ch,mc,raw = (int(x,16) for x in [bank,ts,addr,ch,mc,pfn])
        data+=struct.pack('<BBQ',2,bank,ts)+addr.to_bytes(6,'little')
        data+=bytes([ch,mc])+raw.to_bytes(6,'little')
        page=raw & ((1<<40)-1)
        # Undo the record packing, then repeat the driver's channel interleave.
        pa=((addr & ~255)<<5) | (ch<<8) | (addr & 255)
        require(0<=mc<8 and ch in CHANNELS[mc],f'UMC/channel mismatch in row {i}.')
        require(pa>>12==page,f'Translated address differs from the retired PFN in row {i}.')
        result.append(dict(utc=datetime.fromtimestamp(ts,timezone.utc).isoformat(),
                           umc=mc,channel=ch,channel_instance=CHANNELS[mc].index(ch),
                           channel_address=hex(addr),nps_tag=raw>>40,
                           translated_address=hex(pa),offset_in_page=hex(pa & 4095),
                           page=f'0x{page:08x}'))
    require(sum(data)%256==0,'Checksum of reconstructed table did not match.')
    pages = {int(x['page'],16) for x in result}
    require(len(result)==len(pages),'Duplicate PFNs require manual accounting review.')
    return dict(rows=result,channel_counts=dict(Counter(r['channel'] for r in result)),
                checksum=hex(check),reconstructed_checksum_ok=True),pages,bytes(data)

def parse_table(text):
    detail,pages,_=decode_table(text)
    return detail,pages

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--table',help='File containing debugfs text or - for stdin')
    ap.add_argument('--offline',action='store_true')
    args=ap.parse_args()
    if args.offline and not args.table:
        ap.error('--offline requires --table')
    report={'meaning':'A match confirms page bookkeeping only. This does not certify memory health.'}
    good=True
    expected=BASE
    if not args.offline:
        info,expected=live()
        report['live']=info
        good=(expected==BASE and not info['unreserved_pages'] and info['power_cap_w']==190
              and info['dpm']=='auto' and info['powerplay_match'])
    if args.table:
        text=sys.stdin.read() if args.table=='-' else Path(args.table).read_text()
        detail,pages=parse_table(text)
        detail['missing_from_table']=fmt(expected-pages)
        detail['extra_in_table']=fmt(pages-expected)
        report['eeprom']=detail
        good=good and pages==expected and all(x['nps_tag']==0 for x in detail['rows'])
    report['checks_match']=good
    print(json.dumps(report,indent=2))
    return 0 if good else 1

if __name__=='__main__':
    try:
        sys.exit(main())
    except (OSError,ValueError,OverflowError,struct.error) as exc:
        sys.exit('Cannot verify: '+str(exc))
