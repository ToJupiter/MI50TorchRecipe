#!/usr/bin/env python3
"""Run the official LAS2-S model on its demo stereo pair; timings exclude I/O."""
import argparse, hashlib, json, os, statistics, sys, time
from pathlib import Path
os.environ.pop('HSA_OVERRIDE_GFX_VERSION', None)
os.environ.pop('HIP_TRACE_API', None)
os.environ.setdefault('HSA_ENABLE_SDMA','0')
os.environ.setdefault('HSA_ENABLE_INTERRUPT','0')
os.environ.setdefault('ROCBLAS_TENSILE_LIBPATH','/opt/rocm/lib/rocblas/library')
import numpy as np
import torch
from PIL import Image


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--repo', required=True)
    p.add_argument('--checkpoint', required=True)
    p.add_argument('--image', required=True)
    p.add_argument('--output', default='las2_results.json')
    p.add_argument('--disparity', default='las2_disparity.npy')
    p.add_argument('--height', type=int, default=384)
    p.add_argument('--width', type=int, default=768)
    p.add_argument('--max-disp', type=int, default=192)
    p.add_argument('--warmup', type=int, default=3)
    p.add_argument('--iterations', type=int, default=10)
    args=p.parse_args()
    if args.height%32 or args.width%32 or args.iterations < 1: p.error('height and width must be multiples of 32; iterations must be positive')
    sys.path.insert(0,args.repo)
    from core.models import build_model, load_model_weights
    matches=[i for i in range(torch.cuda.device_count()) if getattr(torch.cuda.get_device_properties(i),'gcnArchName','').startswith('gfx906')]
    if not matches: raise RuntimeError('No accessible gfx906 ROCm GPU')
    dev=torch.device('cuda',matches[0]); torch.cuda.set_device(dev)
    model=build_model('las2',fnet_pretrained=False,model_size='s',max_disp=args.max_disp)
    load_model_weights(model,torch.load(args.checkpoint,map_location='cpu',weights_only=True),strict=True)
    model=model.to(dev).eval()
    im=Image.open(args.image).convert('RGB'); w,h=im.size
    if w%2: raise ValueError('stereo pair must have even width')
    left=im.crop((0,0,w//2,h)).resize((args.width,args.height),Image.Resampling.BILINEAR)
    right=im.crop((w//2,0,w,h)).resize((args.width,args.height),Image.Resampling.BILINEAR)
    def tensor(im): return torch.from_numpy(np.array(im).copy()).permute(2,0,1).unsqueeze(0).float().to(dev)
    l,r=tensor(left),tensor(right)
    report={'model':'LAS2-S pretrained','torch':torch.__version__,'hip':torch.version.hip,
            'device':torch.cuda.get_device_name(dev),'arch':torch.cuda.get_device_properties(dev).gcnArchName,
            'parameters':sum(p.numel() for p in model.parameters()),
            'checkpoint_sha256':hashlib.sha256(Path(args.checkpoint).read_bytes()).hexdigest(),
            'source_stereo_pair_size': [h,w], 'input_size_per_view':[args.height,args.width],
            'max_disp_px_at_input_resolution':args.max_disp,'batch_size':1,
            'scope':'GPU model forward only; no image decode, resize, transfers, visualization, or file I/O',
            'results':{}}
    def save(): Path(args.output).write_text(json.dumps(report,indent=2)+'\n')
    outputs={}
    for amp in (False,True):
        name='amp_fp16' if amp else 'fp32'
        print('RUN',name,flush=True)
        torch.cuda.reset_peak_memory_stats(dev)
        def forward():
            with torch.inference_mode(), torch.amp.autocast('cuda',enabled=amp,dtype=torch.float16):
                return model(l,r,max_disp=args.max_disp,test_mode=True)
        for _ in range(args.warmup): out=forward()
        torch.cuda.synchronize(dev)
        times=[]
        for _ in range(args.iterations):
            t=time.perf_counter(); out=forward(); torch.cuda.synchronize(dev); times.append((time.perf_counter()-t)*1000)
        out=out.float().cpu(); assert torch.isfinite(out).all().item(), 'non-finite output'
        outputs[name]=out
        median=statistics.median(times)
        report['results'][name]={'median_ms':median,'mean_ms':statistics.mean(times),'min_ms':min(times),
            'p90_ms':sorted(times)[min(len(times)-1,int(0.9*len(times)))], 'fps_from_median':1000/median,
            'warmup':args.warmup,'iterations':args.iterations,'output_shape':list(out.shape),
            'disparity_min':out.min().item(),'disparity_max':out.max().item(),'disparity_mean':out.mean().item(),
            'peak_allocated_bytes_process':torch.cuda.max_memory_allocated(dev)}
        print('PASS',name,json.dumps(report['results'][name]),flush=True); save()
    delta=(outputs['fp32']-outputs['amp_fp16']).abs()
    report['amp_vs_fp32']={'mean_abs_difference_px':delta.mean().item(),'p99_abs_difference_px':torch.quantile(delta.flatten(),0.99).item(),'max_abs_difference_px':delta.max().item()}
    np.save(args.disparity,outputs['amp_fp16'].numpy().squeeze()); save()
    print('PASS amp_vs_fp32',json.dumps(report['amp_vs_fp32']),flush=True)
if __name__=='__main__': main()
