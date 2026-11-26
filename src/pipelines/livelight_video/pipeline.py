"""Stage-3 video relighting, isolated in the official relight environment."""
import json
import os
import shutil
import signal
import tempfile
import time
from pathlib import Path
from PIL import Image
from src.pipelines.base import GenerationCancelled, GenerationResult
from src.pipelines.livelight.pipeline import LiveLightPipeline, light_parameters


class LiveLightVideoPipeline(LiveLightPipeline):
    pipeline_name = 'livelight_video'
    display_name = 'LiveLight 视频'
    description = '光源引导的视频重打光，支持上传视频和摄像头录制，使用Stage-3时序权重。'
    supported_tasks = ('LightGuidedVideoRelighting',)
    max_reference_images = 0
    reference_limit_note = '1段视频，最长30秒；光源位置、颜色和亮度控制'
    supports_cpu_offload = False
    method = 'livelight_video'
    bridge_script = Path(__file__).with_name('worker.py')
    required_files = (*LiveLightPipeline.required_files, 'video_config', 'temporal_checkpoint')

    @classmethod
    def inspect_config(cls, config):
        status = super().inspect_config(config)
        for program in ('ffmpeg', 'ffprobe'):
            if not shutil.which(program): status['issues'].append(f'缺少 {program}')
        status['available'] = not status['issues']
        return status

    def _receive(self, expected, *, timeout, control=None, progress_callback=None):
        # Drain complete lines already read into our buffer before waiting on the pipe.
        # Video progress and the final result may arrive in the same OS read.
        buffer = getattr(self, '_video_buffer', b'')
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if control is not None:
                if control.paused:
                    self._process.send_signal(signal.SIGSTOP)
                    started = time.monotonic()
                    try: control.checkpoint()
                    except GenerationCancelled:
                        self._process.send_signal(signal.SIGCONT); self.close(); raise
                    deadline += time.monotonic() - started
                    self._process.send_signal(signal.SIGCONT)
                if control.cancelled:
                    self.close(); raise GenerationCancelled('generation cancelled')
            if b'\n' not in buffer:
                if not self._selector.select(timeout=.2):
                    if self._process.poll() is not None: raise RuntimeError('LiveLight视频进程已退出')
                    continue
                chunk = os.read(self._process.stdout.fileno(), 65536)
                if not chunk: raise RuntimeError('LiveLight视频进程已关闭输出')
                buffer += chunk
                continue
            line, buffer = buffer.split(b'\n', 1)
            if not line.startswith(b'WORKBENCH_JSON '): continue
            message = json.loads(line[len(b'WORKBENCH_JSON '):])
            if message.get('type') == 'error': raise RuntimeError(message.get('error', '视频生成失败'))
            if message.get('type') == 'progress' and progress_callback:
                progress_callback(message['step'], message['total'])
            if message.get('type') == expected:
                self._video_buffer = buffer
                return message
        self.close()
        raise TimeoutError('LiveLight 视频处理超时')

    def __call__(self, request, *, progress_callback=None, control=None):
        if request.task_type not in self.supported_tasks or len(request.input_videos) != 1 or request.input_images:
            raise ValueError('LiveLight视频任务需要一个输入视频')
        if not (64 <= request.width <= 640 and 64 <= request.height <= 640) or request.width % 64 or request.height % 64:
            raise ValueError('视频宽高需为64的倍数，最大640')
        fps = request.extra.get('video', {}).get('fps', 8)
        if fps not in (4, 8, 12) or isinstance(fps, bool) or request.num_inference_steps != 4:
            raise ValueError('视频使用4步推理，帧率支持4/8/12 FPS')
        if control: control.checkpoint()
        light = light_parameters(self.config, request.extra)
        with tempfile.TemporaryDirectory(prefix='workbench-livelight-video-') as temporary:
            self._send({'type':'generate','request':{
                'input_video':str(request.input_videos[0]),'output':str(Path(temporary)/'generated.mp4'),
                'width':request.width,'height':request.height,'fps':fps,
                'seed':request.seed if request.seed is not None else 42,'light':light}})
            result = self._receive('result', timeout=float(self.config.get('generation_timeout',3600)),
                control=control, progress_callback=progress_callback)
            with Image.open(result['poster']) as opened: poster=opened.convert('RGB').copy()
            return GenerationResult(images=[poster], videos=[Path(result['output']).read_bytes()], metadata=result['metadata'])
