#!/usr/bin/env python3
"""Reproducible ROCm GPU health, compute and synthetic stereo workload checks."""
import argparse, json, os, platform, statistics, sys, time, traceback
from pathlib import Path

# Configure before importing torch/HIP. Keep any user-provided safe HSA values.
os.environ.pop('HSA_OVERRIDE_GFX_VERSION', None)
os.environ.pop('HIP_TRACE_API', None)
os.environ.setdefault('HSA_ENABLE_SDMA', '0')
os.environ.setdefault('HSA_ENABLE_INTERRUPT', '0')
os.environ.setdefault('ROCBLAS_TENSILE_LIBPATH', '/opt/rocm/lib/rocblas/library')
import torch
import torch.nn as nn
import torch.nn.functional as F


def timed(fn, device, warmup, iters):
    for _ in range(warmup): fn()
    torch.cuda.synchronize(device)
    samples = []
    for _ in range(iters):
        start = time.perf_counter()
        fn()
        torch.cuda.synchronize(device)
        samples.append((time.perf_counter() - start) * 1000)
    ordered = sorted(samples)
    return {'median_ms': statistics.median(samples), 'mean_ms': statistics.mean(samples),
            'min_ms': min(samples), 'p90_ms': ordered[min(len(ordered)-1, int(0.9*len(ordered)))],
            'iterations': iters, 'warmup': warmup}


def sad(left, right, max_disp):
    # Lower cost wins. For a left pixel x, its right match is at x-d.
    costs = []
    for d in range(max_disp):
        shifted = F.pad(right[..., :right.shape[-1]-d], (d, 0)) if d else right
        cost = F.avg_pool2d((left-shifted).abs(), 5, stride=1, padding=2)
        costs.append(cost)
    return torch.cat(costs, dim=1).argmin(dim=1)


class TinyStereo(nn.Module):
    """Random-weight CNN for execution/timing only; it is not a trained stereo model."""
    def __init__(self):
        super().__init__()
        self.net = nn.Sequential(nn.Conv2d(6,32,3,stride=2,padding=1), nn.ReLU(),
                                 nn.Conv2d(32,64,3,stride=2,padding=1), nn.ReLU(),
                                 nn.Conv2d(64,64,3,padding=1), nn.ReLU(),
                                 nn.Conv2d(64,32,3,padding=1), nn.ReLU(),
                                 nn.Conv2d(32,1,3,padding=1))
    def forward(self, x): return self.net(x)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--output', default='mi50_results.json')
    p.add_argument('--device', type=int, default=None)
    p.add_argument('--tests', default='', help='comma-separated test names; default runs all')
    p.add_argument('--iterations', type=int, default=15)
    p.add_argument('--warmup', type=int, default=5)
    p.add_argument('--matmul-size', type=int, default=4096)
    args = p.parse_args()
    if args.iterations < 1 or args.warmup < 0 or args.matmul_size < 1: p.error('invalid benchmark counts or size')
    report = {'environment': {'python': sys.version, 'torch': torch.__version__, 'hip': torch.version.hip,
              'kernel': platform.release(), 'hsa_sdma': os.environ['HSA_ENABLE_SDMA'],
              'hsa_interrupt': os.environ['HSA_ENABLE_INTERRUPT'],
              'rocblas_tensile_libpath': os.environ['ROCBLAS_TENSILE_LIBPATH']}, 'tests': {}}
    def save(): Path(args.output).write_text(json.dumps(report, indent=2)+'\n')
    if not torch.cuda.is_available():
        report['error'] = 'No ROCm GPU accessible via torch.cuda'; save(); raise SystemExit(report['error'])
    devices = [torch.cuda.get_device_properties(i) for i in range(torch.cuda.device_count())]
    report['devices'] = [{'index': i, 'name': d.name, 'arch': getattr(d,'gcnArchName','unknown'),
                          'memory_bytes': d.total_memory, 'compute_units': d.multi_processor_count}
                         for i,d in enumerate(devices)]
    matches = [i for i,d in enumerate(devices) if getattr(d,'gcnArchName','').startswith('gfx906')]
    if args.device is None and not matches:
        report['error']='No gfx906 GPU found; select explicitly with --device'; save(); raise SystemExit(report['error'])
    index = args.device if args.device is not None else matches[0]
    device = torch.device('cuda', index)
    torch.cuda.set_device(device)
    report['selected_device'] = index
    torch.manual_seed(17)
    selected = set(filter(None, args.tests.split(',')))
    def run(name, fn):
        if selected and name not in selected: return
        print('RUN',name,flush=True)
        try:
            torch.cuda.synchronize(device)
            result = fn()
            torch.cuda.synchronize(device)
            report['tests'][name] = {'status':'pass', **result}
            print('PASS',name,json.dumps(result),flush=True)
        except Exception as exc:
            report['tests'][name] = {'status':'fail','error':str(exc),'traceback':traceback.format_exc()}
            print('FAIL',name,repr(exc),flush=True)
        save()
    def correctness():
        a = torch.randn(128,128,device=device,dtype=torch.float16)
        b = torch.randn(128,128,device=device,dtype=torch.float16)
        actual = (a @ b).float().cpu()
        ref = a.float().cpu() @ b.float().cpu()
        err = (actual-ref).abs()
        assert torch.allclose(actual,ref,atol=0.03,rtol=0.01), f'matmul max error {err.max()}'
        return {'shape':[128,128], 'max_abs_error':err.max().item(), 'mean_abs_error':err.mean().item()}
    run('fp16_matmul_correctness',correctness)
    def matmul(dtype):
        n=args.matmul_size
        a=torch.randn(n,n,device=device,dtype=dtype); b=torch.randn_like(a); out=torch.empty_like(a)
        with torch.inference_mode(): t=timed(lambda: torch.mm(a,b,out=out),device,args.warmup,args.iterations)
        assert torch.isfinite(out[0,:32]).all().item()
        return {'shape':[n,n,n],'dtype':str(dtype),'flops_per_call':2*n**3,
                'tflops_median':(2*n**3)/(t['median_ms']*1e9),**t}
    run('fp16_matmul',lambda: matmul(torch.float16))
    run('fp32_matmul',lambda: matmul(torch.float32))
    def copy():
        src=torch.randn(64*1024*1024,device=device,dtype=torch.float32); dst=torch.empty_like(src)
        t=timed(lambda: dst.copy_(src),device,args.warmup,args.iterations)
        assert torch.equal(src[:100],dst[:100])
        return {'buffer_bytes':src.numel()*src.element_size(),'gb_per_s_read_plus_write':2*src.numel()*src.element_size()/(t['median_ms']*1e6),**t}
    run('gpu_memory_copy',copy)
    def conv3d():
        x=torch.randn(1,8,24,96,160,device=device,dtype=torch.float16)
        m=nn.Conv3d(8,16,3,padding=1).to(device=device,dtype=torch.float16).eval()
        with torch.inference_mode():
            y=m(x); assert torch.isfinite(y).all().item()
            t=timed(lambda:m(x),device,args.warmup,args.iterations)
        flops=2*1*16*24*96*160*8*27
        return {'input_shape':list(x.shape),'output_shape':list(y.shape),'dtype':'float16',
                'conv_flops_excluding_bias':flops,'effective_tflops':flops/(t['median_ms']*1e9),**t}
    run('cost_volume_conv3d_fp16',conv3d)
    def stereo():
        h,w,disp,max_disp=256,512,7,16
        left=torch.rand(1,1,h,w,device=device)
        right=torch.zeros_like(left); right[...,:-disp]=left[...,disp:]
        with torch.inference_mode():
            pred=sad(left,right,max_disp)
            valid=pred[...,4:-4,max_disp+4:-4]
            epe=(valid.float()-disp).abs().mean().item()
            assert epe < 0.05, f'synthetic known-shift EPE {epe}'
            t=timed(lambda:sad(left,right,max_disp),device,args.warmup,args.iterations)
        return {'image_shape':[h,w], 'known_disparity_px':disp,'candidates':max_disp,'valid_epe_px':epe,
                'fps':1000/t['median_ms'],**t}
    run('synthetic_sad_stereo',stereo)
    def cnn(dtype):
        model=TinyStereo().to(device=device,dtype=dtype).eval()
        x=torch.randn(1,6,384,768,device=device,dtype=dtype)
        torch.cuda.reset_peak_memory_stats(device)
        with torch.inference_mode():
            y=model(x); assert y.shape==(1,1,96,192) and torch.isfinite(y).all().item()
            t=timed(lambda:model(x),device,args.warmup,args.iterations)
        return {'input_shape':list(x.shape),'output_shape':list(y.shape),'dtype':str(dtype),
                'parameters':sum(p.numel() for p in model.parameters()),
                'peak_allocated_bytes_process':torch.cuda.max_memory_allocated(device),
                'fps':1000/t['median_ms'],**t}
    run('tiny_untrained_stereo_cnn_fp16',lambda:cnn(torch.float16))
    run('tiny_untrained_stereo_cnn_fp32',lambda:cnn(torch.float32))
    def train():
        model=TinyStereo().to(device).train(); optim=torch.optim.Adam(model.parameters(),lr=1e-3)
        x=torch.randn(1,6,128,256,device=device); target=torch.randn(1,1,32,64,device=device)
        old=model.net[0].weight.detach().clone()
        def step():
            optim.zero_grad(set_to_none=True); loss=F.mse_loss(model(x),target); loss.backward(); optim.step(); return loss
        loss=step(); assert torch.isfinite(loss).item()
        delta=(model.net[0].weight.detach()-old).abs().max().item(); assert delta>0
        t=timed(step,device,args.warmup,args.iterations)
        return {'dtype':'float32','input_shape':list(x.shape),'loss':loss.item(),'max_parameter_change':delta,**t}
    run('cnn_training_step_fp32',train)
    print('RESULTS',args.output,flush=True)
    return 1 if any(v['status']!='pass' for v in report['tests'].values()) else 0

if __name__ == '__main__': sys.exit(main())
