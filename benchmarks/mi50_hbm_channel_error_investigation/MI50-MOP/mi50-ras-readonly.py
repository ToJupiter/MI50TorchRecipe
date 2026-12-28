#!/usr/bin/env python3
"""Read-only AMDGPU ECC/page telemetry; does not start GPU work.

By default prints one CSV sample. Optional --samples and --interval let you
observe changes over time. Confirm --pci identifies the MI50 after hardware
changes; read-only telemetry cannot prevent ECC events or automatic resets.
"""
import argparse
import csv
import sys
import time
from pathlib import Path


def integer(path):
    return int(path.read_text().strip())


def snapshot(device):
    counts = {}
    for line in (device / 'ras/umc_err_count').read_text().splitlines():
        key, value = line.split(':', 1)
        counts[key.strip()] = int(value.strip())
    lines = (device / 'ras/gpu_vram_bad_pages').read_text().splitlines()
    statuses = [line.rsplit(':', 1)[-1].strip() for line in lines if ':' in line]
    hwmons = list((device / 'hwmon').glob('hwmon*'))
    if len(hwmons) != 1:
        raise RuntimeError(f'Expected one GPU hwmon, found {len(hwmons)}')
    hw = hwmons[0]
    return {
        'time_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'ce': counts.get('ce'), 'ue': counts.get('ue'), 'de': counts.get('de'),
        'reserved_pages': statuses.count('R'), 'pending_pages': statuses.count('P'),
        'failed_pages': statuses.count('F'),
        'gpu_busy_percent': integer(device / 'gpu_busy_percent'),
        'power_w': integer(hw / 'power1_input') / 1_000_000,
        'power_cap_w': integer(hw / 'power1_cap') / 1_000_000,
        'junction_c': integer(hw / 'temp2_input') / 1000,
        'memory_c': integer(hw / 'temp3_input') / 1000,
        'performance_level': (device / 'power_dpm_force_performance_level').read_text().strip(),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--pci', default='0000:03:00.0', help='PCI BDF of MI50; verify after hardware changes')
    p.add_argument('--samples', type=int, default=1)
    p.add_argument('--interval', type=float, default=5)
    args = p.parse_args()
    if args.samples < 1 or args.interval <= 0:
        p.error('samples and interval must be positive')
    device = Path('/sys/bus/pci/devices') / args.pci
    writer = None
    for i in range(args.samples):
        row = snapshot(device)
        if writer is None:
            writer = csv.DictWriter(sys.stdout, fieldnames=list(row))
            writer.writeheader()
        writer.writerow(row)
        sys.stdout.flush()
        if i + 1 < args.samples:
            time.sleep(args.interval)


if __name__ == '__main__':
    main()
