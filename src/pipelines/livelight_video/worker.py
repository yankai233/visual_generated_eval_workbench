"""Process entry point: PPD depth per frame + LiveLight Stage-3 temporal rollout."""
import contextlib
import hashlib
import json
import math
import os
import subprocess
import sys
import time
import traceback
from pathlib import Path

PROTOCOL = sys.stdout

def emit(message):
    PROTOCOL.write('WORKBENCH_JSON ' + json.dumps(message) + '\n'); PROTOCOL.flush()

def command(args):
    subprocess.run(args, check=True, stdout=subprocess.DEVNULL, stderr=sys.stderr, timeout=180)

class Worker:
    def __init__(self, config, device):
        self.config, self.device, self.runner, self.runner_size = config, device, None, None
        for key in ('HF_HUB_OFFLINE','TRANSFORMERS_OFFLINE','HF_HUB_DISABLE_TELEMETRY'): os.environ[key]='1'
        sys.path.insert(0, config['research_path']); sys.path.insert(0, config['ppd_root'])
        import torch
        from ppd.models.ppd import PixelPerfectDepth
        torch.set_num_threads(int(config.get('cpu_threads',4)))
        self.depth = PixelPerfectDepth(semantics_model='DA2',semantics_pth=config['depth_encoder'],sampling_steps=4)
        state=torch.load(config['ppd_checkpoint'],map_location='cpu',weights_only=True)
        report=self.depth.load_state_dict(state,strict=False); del state
        if report.unexpected_keys or any(not k.startswith('sem_encoder.') for k in report.missing_keys):
            raise RuntimeError(f'PPD checkpoint mismatch: {report}')
        self.depth.eval().requires_grad_(False).to('cpu')
        self.cache=Path(config['depth_cache']);self.cache.mkdir(parents=True,exist_ok=True)
        self.depth_identity={k:{'path':config[k],'size':Path(config[k]).stat().st_size,'mtime_ns':Path(config[k]).stat().st_mtime_ns} for k in ['ppd_checkpoint','depth_encoder']}

    def move_runner(self, device):
        if self.runner:
            for name in ('vae','image_encoder','reference_unet','denoising_unet','light_guider'):
                getattr(self.runner,name).to(device)

    def generate(self, request):
        import numpy as np
        import torch
        import torch.nn.functional as F
        from PIL import Image
        from omegaconf import OmegaConf
        from src.livelight_wrapper_perframe_ref import RelightPerFrameRefLive
        started=time.monotonic()
        output=Path(request['output']);folder=output.parent;frames_dir=folder/'input_frames';frames_dir.mkdir()
        fps=request['fps'];width,height=request['width'],request['height']
        command(['ffmpeg','-nostdin','-v','error','-y','-i',request['input_video'],'-t','30.1','-vf',f'fps={fps},scale={width}:{height}',str(frames_dir/'%06d.png')])
        paths=sorted(frames_dir.glob('*.png'))
        if not paths or len(paths)>math.ceil(30.1*fps):raise ValueError('视频帧数无效')
        frames=[Image.open(path).convert('RGB') for path in paths]
        total=len(frames)+math.ceil(len(frames)/4)+4;done=0
        emit({'type':'progress','step':0,'total':total})
        self.move_runner('cpu');torch.cuda.empty_cache()
        depths=[];cache_hits=0
        self.depth.to(self.device)
        try:
            for frame in frames:
                key=hashlib.sha256(frame.tobytes()+json.dumps({'size':frame.size,'models':self.depth_identity,'seed':666,'version':1},sort_keys=True).encode()).hexdigest()
                path=self.cache/f'{key}.npy'
                if path.exists(): depth=np.load(path);cache_hits+=1
                else:
                    with torch.inference_mode(),torch.random.fork_rng(devices=[torch.device(self.device)]):
                        torch.manual_seed(666)
                        depth,_=self.depth.infer_image(np.asarray(frame)[:,:,::-1].copy())
                        depth=F.interpolate(depth.float(),size=(height,width),mode='bilinear',align_corners=False)[0,0].cpu().numpy()
                    if not np.isfinite(depth).all():raise RuntimeError('深度预测产生无效值')
                    temp=path.with_suffix(f'.{os.getpid()}.tmp')
                    with temp.open('wb') as f:np.save(f,depth.astype(np.float32))
                    temp.replace(path)
                depths.append(depth);done+=1;emit({'type':'progress','step':done,'total':total})
        finally:
            self.depth.to('cpu');torch.cuda.empty_cache()
        depth_seconds=time.monotonic()-started
        load_started=time.monotonic()
        if self.runner_size!=(width,height):
            self.runner=None;torch.cuda.empty_cache()
            cfg=OmegaConf.load(self.config['video_config']);cfg.width=width;cfg.height=height;cfg.seed=request['seed']
            cfg.temporal_module_path=self.config['temporal_checkpoint']
            cfg.reference_unet_weight_path=str(Path(self.config['checkpoint_dir'])/'reference_unet-110000.pth')
            cfg.denoising_unet_path=str(Path(self.config['checkpoint_dir'])/'denoising_unet-110000.pth')
            cfg.light_guider_path=str(Path(self.config['checkpoint_dir'])/'light_guider-110000.pth')
            self.runner=RelightPerFrameRefLive(cfg,device=self.device);self.runner_size=(width,height)
        else:self.move_runner(self.device)
        model_seconds=time.monotonic()-load_started
        self.runner.reset();self.runner.generator.manual_seed(request['seed'])
        light=request['light'];params={f'light_{key}':light[key] for key in ['u','v','z_rel','intensity']}
        params.update(zip(['light_r','light_g','light_b'],light['color']))
        original=self.runner._render_current_chunk
        def chunk(*args,**kwargs):
            nonlocal done
            result=original(*args,**kwargs);done+=1
            emit({'type':'progress','step':min(done,total-1),'total':total});return result
        self.runner._render_current_chunk=chunk
        try:
            predictions,reports=self.runner.render_sequence(frames,depth_maps=depths,overrides=params,frame_tags=[p.name for p in paths],decode_batch_size=1)
        finally:
            self.runner._render_current_chunk=original;self.runner.reset()
        if len(predictions)!=len(frames):raise RuntimeError('输出帧数与输入不一致')
        generated=folder/'output_frames';generated.mkdir()
        for i,frame in enumerate(predictions):frame.save(generated/f'{i:06d}.png')
        # Keep original audio when present; model output timing follows the sampled frame rate.
        command(['ffmpeg','-nostdin','-v','error','-y','-framerate',str(fps),'-i',str(generated/'%06d.png'),'-i',request['input_video'],
            '-map','0:v:0','-map','1:a?','-c:v','libx264','-preset','fast','-crf','18','-pix_fmt','yuv420p','-c:a','aac','-shortest','-movflags','+faststart',str(output)])
        poster=folder/'poster.png';predictions[0].save(poster)
        emit({'type':'progress','step':total,'total':total})
        return {'type':'result','output':str(output),'poster':str(poster),'metadata':{
            'task':'video_relighting','temporal_module_used':True,'temporal_checkpoint':self.config['temporal_checkpoint'],
            'checkpoint_load_report':self.runner.checkpoint_load_report,'frame_count':len(frames),'fps':fps,
            'width':width,'height':height,'light':light,'seed':request['seed'],'timesteps':[999,666,333,0],
            'stage3_history_length':self.runner.stage3_history_length,'depth_cache_hits':cache_hits,
            'depth_seconds':depth_seconds,'stage3_model_load_seconds':model_seconds,'total_video_seconds':time.monotonic()-started,
            'progress_units':'depth frames, temporal chunks, encoding','frame_reports':reports}}


def main():
    worker=None
    for line in sys.stdin:
        try:
            message=json.loads(line)
            with contextlib.redirect_stdout(sys.stderr):
                if message['type']=='initialize':worker=Worker(message['config'],message['device']);result={'type':'ready','ok':True}
                elif message['type']=='generate' and worker:result=worker.generate(message['request'])
                else:raise ValueError('Unknown video request')
            emit(result)
        except Exception as exc:
            traceback.print_exc(file=sys.stderr);emit({'type':'error','error':f'{type(exc).__name__}: {exc}'})
if __name__=='__main__':main()
