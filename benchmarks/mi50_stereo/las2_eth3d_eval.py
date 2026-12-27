#!/usr/bin/env python3
"""Evaluate pretrained LAS2-S on ETH3D training scenes, per-image EPE and Bad-1."""
import argparse, json, os, statistics, sys
from pathlib import Path
os.environ.pop('HSA_OVERRIDE_GFX_VERSION',None); os.environ.pop('HIP_TRACE_API',None)
os.environ.setdefault('HSA_ENABLE_SDMA','0'); os.environ.setdefault('HSA_ENABLE_INTERRUPT','0')
os.environ.setdefault('ROCBLAS_TENSILE_LIBPATH','/opt/rocm/lib/rocblas/library')
import numpy as np
from PIL import Image
import torch
import torch.nn.functional as F


def read_pfm(path):
    with open(path,'rb') as f:
        kind=f.readline().decode().strip(); assert kind=='Pf',kind
        width,height=map(int,f.readline().split()); scale=float(f.readline())
        data=np.fromfile(f,('<' if scale<0 else '>')+'f4')
    return np.flipud(data.reshape(height,width)).copy()


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--repo',required=True); p.add_argument('--checkpoint',required=True)
    p.add_argument('--data',required=True); p.add_argument('--output',default='eth3d_results.json')
    p.add_argument('--amp',action='store_true'); p.add_argument('--max-disp',type=int,default=192)
    args=p.parse_args(); sys.path.insert(0,args.repo)
    from core.models import build_model, load_model_weights
    matches=[i for i in range(torch.cuda.device_count()) if getattr(torch.cuda.get_device_properties(i),'gcnArchName','').startswith('gfx906')]
    if not matches: raise RuntimeError('No accessible gfx906 GPU')
    dev=torch.device('cuda',matches[0]); torch.cuda.set_device(dev)
    model=build_model('las2',fnet_pretrained=False,model_size='s',max_disp=args.max_disp)
    load_model_weights(model,torch.load(args.checkpoint,map_location='cpu',weights_only=True),strict=True)
    model=model.to(dev).eval()
    scenes=sorted(p.parent for p in Path(args.data).glob('*/disp0GT.pfm'))
    if not scenes: raise ValueError('no ETH3D scene folders found')
    report={'dataset':'ETH3D two-view training split','model':'pretrained LAS2-S','precision':'mixed FP16 autocast' if args.amp else 'FP32',
            'max_disparity':args.max_disp,'aggregation':'unweighted mean of per-scene metrics',
            'validity':'mask0nocc == 255 and finite ground truth','scenes':[]}
    for scene in scenes:
        def load_image(name):
            a=np.array(Image.open(scene/name).convert('RGB')).copy()
            return torch.from_numpy(a).permute(2,0,1).unsqueeze(0).float().to(dev)
        l,r=load_image('im0.png'),load_image('im1.png'); h,w=l.shape[-2:]
        ph=(-h)%32; pw=(-w)%32; pad=[pw//2,pw-pw//2,ph//2,ph-ph//2]
        l=F.pad(l,pad,mode='replicate'); r=F.pad(r,pad,mode='replicate')
        with torch.inference_mode(), torch.amp.autocast('cuda',enabled=args.amp,dtype=torch.float16):
            pred=model(l,r,max_disp=args.max_disp,test_mode=True).float()
        pred=pred[0,0,pad[2]:pad[2]+h,pad[0]:pad[0]+w].cpu().numpy()
        gt=read_pfm(scene/'disp0GT.pfm'); mask=np.array(Image.open(scene/'mask0nocc.png'))==255
        valid=mask & np.isfinite(gt); assert valid.any() and np.isfinite(pred).all()
        error=np.abs(pred[valid]-gt[valid]); result={'scene':scene.name,'height':h,'width':w,'valid_pixels':int(valid.sum()),
              'epe_px':float(error.mean()),'bad1_percent':float((error>1).mean()*100)}
        report['scenes'].append(result); print(json.dumps(result),flush=True)
        Path(args.output).write_text(json.dumps(report,indent=2)+'\n')
    report['summary']={'scene_count':len(scenes),'mean_scene_epe_px':statistics.mean(x['epe_px'] for x in report['scenes']),
                       'mean_scene_bad1_percent':statistics.mean(x['bad1_percent'] for x in report['scenes'])}
    Path(args.output).write_text(json.dumps(report,indent=2)+'\n'); print('SUMMARY',json.dumps(report['summary']),flush=True)
if __name__=='__main__':main()
