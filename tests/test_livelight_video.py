import json
import queue
import subprocess
import sys
import threading
from pathlib import Path

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import ValidationError
from src.data.schemas import SampleModel
from src.data.sample_identity import input_identity, prepare_sample
from src.pipelines.base import GenerationRequest, GenerationResult
from src.pipelines.livelight_video.pipeline import LiveLightVideoPipeline
from src.web import video_uploads


@pytest.fixture
def clip(tmp_path):
    path=tmp_path/'clip.webm'
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=256x128:rate=8','-t','1','-c:v','libvpx-vp9','-y',str(path)],check=True)
    return path


def sample(path):
    return SampleModel(id='video',task_type='LightGuidedVideoRelighting',input_videos=[str(path)],width=256,height=128,num_inference_steps=4,extra={'video':{'fps':8}})


def test_video_contract_archive_and_identity(clip,tmp_path):
    src=sample(clip)
    for change in [{'input_videos':[]},{'input_images':['a.png']},{'width':1024},{'height':130},{'num_inference_steps':28},{'extra':{'video':{'fps':0}}}]:
        with pytest.raises(ValidationError):SampleModel(**{**src.model_dump(),**change})
    with pytest.raises(ValidationError):SampleModel(id='image',input_videos=[str(clip)])
    archived=prepare_sample(src,'users',tmp_path/'gen')
    assert Path(archived.input_videos[0]).read_bytes()==clip.read_bytes()
    assert input_identity(src.model_dump())['fingerprint']==archived.comparison['input_fingerprint']
    changed=tmp_path/'changed.webm';changed.write_bytes(clip.read_bytes()+b'changed')
    assert input_identity({**src.model_dump(),'input_videos':[str(changed)]})['fingerprint']!=archived.comparison['input_fingerprint']
    clip.unlink();assert Path(archived.input_videos[0]).exists()


def test_upload_normalizes_video_and_rejects_invalid_files(clip,tmp_path,monkeypatch):
    root=tmp_path/'output';monkeypatch.setattr(video_uploads,'OUTPUT_ROOT',root);monkeypatch.setattr(video_uploads,'UPLOAD_ROOT',root/'.uploads')
    app=FastAPI();app.include_router(video_uploads.video_upload_router())
    with TestClient(app) as client:
        r=client.post('/api/video-uploads',files={'file':('camera.webm',clip.read_bytes(),'video/webm')});assert r.status_code==200,r.text
        data=r.json();assert data['width']==256 and data['height']==128 and .9<data['duration']<1.2
        assert (root/data['path']).suffix=='.mp4' and (root/data['path']).exists()
        assert (root/data['path']).with_name('poster.jpg').exists()
        assert client.post('/api/video-uploads',files={'file':('bad.webm',b'no video','video/webm')}).status_code==400
        assert client.post('/api/video-uploads',files={'file':('bad.exe',b'no','video/webm')}).status_code==400
        monkeypatch.setattr(video_uploads,'MAX_VIDEO_BYTES',10)
        assert client.post('/api/video-uploads',files={'file':('large.webm',clip.read_bytes(),'video/webm')}).status_code==413
        assert len(list((root/'.uploads').iterdir()))==1


def test_video_worker_persists_media_and_comparison(clip,tmp_path,monkeypatch):
    from src.runtime import gpu_worker
    from src.data.result_catalog import ResultCatalog
    class Fake:
        @classmethod
        def from_pretrained(cls,config,device):return cls()
        def __call__(self,request,**kwargs):
            assert request.input_videos
            return GenerationResult(images=[Image.new('RGB',(256,128),'red')],videos=[b'mp4-output'],metadata={'temporal_module_used':True})
    monkeypatch.setattr(gpu_worker,'get_pipeline',lambda name:Fake)
    root=tmp_path/'output/gen';prepared=prepare_sample(sample(clip),'users',root)
    out=root/'livelight_video/users/run';messages=queue.Queue()
    gpu_worker.run_gpu_worker('test','cpu',[{'unit_id':'video','pipeline':'livelight_video','config_name':'default','config':{},'sample':prepared.model_dump(),'output_dir':str(out),'benchmark':'users'}],threading.Lock(),threading.Event(),threading.Event(),messages)
    payload=json.loads((out/'result.json').read_text());assert payload['videos']==[str(out/'generated.mp4')]
    assert (out/'generated.mp4').read_bytes()==b'mp4-output'
    records=ResultCatalog(root,tmp_path/'bench').records()
    assert len(records)==1 and records[0]['video_urls'] and records[0]['reference_video_urls']
    assert records[0]['comparison_source']=='task:livelight-video'


def test_video_bridge_drains_buffered_progress_and_result(tmp_path,monkeypatch):
    script=tmp_path/'fake.py'
    script.write_text('''import json,sys
from pathlib import Path
from PIL import Image
for line in sys.stdin:
 m=json.loads(line)
 if m['type']=='initialize':out=[{'type':'ready','ok':True}]
 else:
  q=m['request'];Path(q['output']).write_bytes(b'mp4');poster=Path(q['output']).with_suffix('.png');Image.new('RGB',(64,64),'white').save(poster)
  out=[{'type':'progress','step':i,'total':4} for i in range(4)]+[{'type':'result','output':q['output'],'poster':str(poster),'metadata':{'light':q['light'],'temporal_module_used':True}}]
 sys.stdout.write(''.join('WORKBENCH_JSON '+json.dumps(v)+'\\n' for v in out));sys.stdout.flush()
''')
    monkeypatch.setattr(LiveLightVideoPipeline,'bridge_script',script)
    config={'external_python':sys.executable,'research_path':str(tmp_path),'checkpoint_dir':str(tmp_path),'ppd_root':str(tmp_path),'startup_timeout':10}
    for key in LiveLightVideoPipeline.required_files:
        path=tmp_path/key;path.touch();config[key]=str(path)
    for name in ['reference_unet-110000.pth','denoising_unet-110000.pth','light_guider-110000.pth']:(tmp_path/name).touch()
    pipe=LiveLightVideoPipeline.from_pretrained(config,'cuda:0');progress=[]
    try:
        r=pipe(GenerationRequest(id='x',task_type='LightGuidedVideoRelighting',prompt='',input_videos=[tmp_path/'source.mp4'],width=64,height=64,num_inference_steps=4),progress_callback=lambda s,t:progress.append((s,t)))
        assert r.videos==[b'mp4'] and len(progress)==4
    finally:pipe.close()
