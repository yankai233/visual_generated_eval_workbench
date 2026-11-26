"""Validate and normalize short browser/uploaded clips to playable MP4."""
from __future__ import annotations
import json
import math
import shutil
import subprocess
import uuid
from pathlib import Path
from fastapi import APIRouter, File, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool
from src.utils.paths import OUTPUT_ROOT, UPLOAD_ROOT

MAX_VIDEO_BYTES = 200 * 1024 * 1024
MAX_VIDEO_SECONDS = 30


def probe_video(path: Path) -> dict:
    try:
        result = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0',
            '-show_entries', 'stream=width,height,duration:format=duration', '-of', 'json', str(path)],
            capture_output=True, text=True, timeout=30, check=True)
        data = json.loads(result.stdout)
        stream = data['streams'][0]
        duration = float(stream.get('duration') or data.get('format', {}).get('duration') or 0)
        return {'width': int(stream['width']), 'height': int(stream['height']), 'duration': duration}
    except (OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError) as exc:
        raise ValueError('无法读取视频，请使用有效的 MP4、WebM 或 MOV 文件') from exc


def normalize_video(source: Path, destination: Path) -> dict:
    info = probe_video(source)
    if not (0 < info['width'] <= 4096 and 0 < info['height'] <= 4096):
        raise ValueError('视频宽高不能超过 4096')
    if info['duration'] > MAX_VIDEO_SECONDS + .1 or not math.isfinite(info['duration']):
        raise ValueError('视频最长 30 秒，请先裁剪后上传')
    # MediaRecorder WebM may omit duration; bounded decoding verifies its real duration.
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(source), '-t', '31',
        '-map', '0:v:0', '-map', '0:a?', '-vf', 'scale=trunc(iw/2)*2:trunc(ih/2)*2',
        '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '18', '-pix_fmt', 'yuv420p',
        '-c:a', 'aac', '-movflags', '+faststart', str(destination)],
        check=True, capture_output=True, timeout=120)
    info = probe_video(destination)
    if not 0 < info['duration'] <= MAX_VIDEO_SECONDS + .1:
        raise ValueError('视频需要包含有效画面，且时长不超过 30 秒')
    poster = destination.with_name('poster.jpg')
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(destination),
        '-frames:v', '1', str(poster)], check=True, capture_output=True, timeout=30)
    return info


def video_upload_router() -> APIRouter:
    router = APIRouter()
    @router.post('/api/video-uploads')
    async def upload(file: UploadFile = File(...)) -> dict:
        name = Path(file.filename or 'clip.webm').name
        suffix = Path(name).suffix.lower()
        if suffix not in {'.mp4', '.webm', '.mov', '.mkv'}:
            await file.close()
            raise HTTPException(400, '支持 MP4、WebM、MOV、MKV 视频')
        folder = UPLOAD_ROOT / uuid.uuid4().hex
        folder.mkdir(parents=True)
        source, destination = folder / ('source' + suffix), folder / 'input.mp4'
        try:
            size = 0
            with source.open('wb') as handle:
                while chunk := await file.read(1024 * 1024):
                    size += len(chunk)
                    if size > MAX_VIDEO_BYTES:
                        raise HTTPException(413, '视频不能超过 200MB')
                    handle.write(chunk)
            info = await run_in_threadpool(normalize_video, source, destination)
            source.unlink()
            relative = destination.relative_to(OUTPUT_ROOT).as_posix()
            return {**info, 'path': relative, 'url': '/files/output/' + relative,
                'poster_url': '/files/output/' + destination.with_name('poster.jpg').relative_to(OUTPUT_ROOT).as_posix(), 'name': name}
        except HTTPException:
            shutil.rmtree(folder, ignore_errors=True); raise
        except (ValueError, subprocess.SubprocessError, OSError) as exc:
            shutil.rmtree(folder, ignore_errors=True)
            raise HTTPException(400, str(exc) if isinstance(exc, ValueError) else '视频解码失败，请换一个文件') from exc
        finally:
            await file.close()
    return router
