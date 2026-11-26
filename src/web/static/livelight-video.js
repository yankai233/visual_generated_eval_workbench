export function mountLiveLightVideo(root, { initial, changed, loaded }) {
  const section = document.createElement('section');
  section.id = 'liveLightVideoInput'; section.className = 'livelight-video-input'; section.hidden = true;
  section.innerHTML = `<div class="video-input-actions"><button type="button" id="uploadLightVideo" class="secondary-button">上传视频（≤30秒）</button><button type="button" id="openLightCamera" class="secondary-button">打开摄像头</button><button type="button" id="recordLightVideo" class="secondary-button" hidden>开始录制</button><button type="button" id="clearLightVideo" class="text-button" hidden>移除</button><input id="lightVideoFile" type="file" accept="video/mp4,video/webm,video/quicktime,video/x-matroska" hidden /></div>
    <video id="lightVideoPreview" controls playsinline preload="metadata" hidden></video>
    <div class="video-input-meta"><output id="lightVideoStatus"></output><label>输出帧率 <select id="lightVideoFps"><option value="4">4 FPS</option><option value="8" selected>8 FPS</option><option value="12">12 FPS</option></select></label></div><p id="lightVideoError" class="inline-error" role="alert"></p>`;
  root.querySelector('#imageUploadField').before(section);
  const $ = selector => section.querySelector(selector), preview = $('#lightVideoPreview');
  let info = initial?.uploaded || null, stream = null, recorder = null;
  let disabled = false, disposed = false, uploading = false, opening = false, finalizing = false, visible = false;
  let epoch = 0, timer = null, recordedSeconds = 0;
  $('#lightVideoFps').value = String(initial?.fps || 8);
  const recording = () => recorder?.state === 'recording';
  function paint() {
    $('#uploadLightVideo').disabled = disabled || uploading || opening || Boolean(stream);
    $('#openLightCamera').disabled = disabled || uploading;
    $('#openLightCamera').textContent = opening ? '取消打开' : stream ? '关闭摄像头' : '打开摄像头';
    $('#recordLightVideo').hidden = !stream;
    $('#recordLightVideo').disabled = disabled || uploading || finalizing;
    $('#recordLightVideo').textContent = recording() ? `停止录制（${recordedSeconds}s）` : '开始录制';
    $('#clearLightVideo').hidden = !info || Boolean(stream) || opening;
    $('#clearLightVideo').disabled = disabled || uploading;
    $('#lightVideoFps').disabled = disabled || uploading || recording();
    preview.hidden = !info && !stream;
    $('#lightVideoStatus').textContent = uploading ? '正在处理视频…' : opening ? '等待摄像头授权…' : recording() ? `录制中 ${recordedSeconds} / 30 秒` : stream ? '摄像头已打开' : info ? `${info.name}  ${info.duration.toFixed(1)}s  ${info.width}×${info.height}` : '尚未添加视频';
  }
  function showClip() {
    preview.pause(); preview.srcObject = null; preview.muted = false; preview.controls = true;
    if (info) { preview.src = info.url; preview.poster = info.poster_url; }
    else { preview.removeAttribute('src'); preview.removeAttribute('poster'); preview.load(); }
  }
  function closeCamera() {
    epoch++; opening = false; finalizing = false; clearInterval(timer); timer = null;
    if (recorder) { recorder.onstop = null; if (recorder.state !== 'inactive') recorder.stop(); recorder = null; }
    stream?.getTracks().forEach(track => track.stop()); stream = null;
    showClip(); paint();
  }
  async function upload(file) {
    if (!file || disposed || disabled) return;
    if (file.size > 200 * 1024 * 1024) { $('#lightVideoError').textContent = '视频不能超过200MB'; return; }
    closeCamera(); const token = epoch; uploading = true; info = null; showClip();
    $('#lightVideoError').textContent = ''; paint(); changed();
    try {
      const body = new FormData(); body.append('file', file);
      const response = await fetch('/api/video-uploads', { method:'POST', body });
      const result = await response.json();
      if (!response.ok) throw new Error(result.detail || '视频上传失败');
      if (disposed || token !== epoch) return;
      info = result; showClip(); loaded();
    } catch (error) { if (!disposed && token === epoch) $('#lightVideoError').textContent = error.message; }
    finally { if (!disposed && token === epoch) { uploading = false; paint(); changed(); } }
  }
  $('#uploadLightVideo').onclick = () => $('#lightVideoFile').click();
  $('#lightVideoFile').onchange = event => { const file = event.target.files[0]; event.target.value = ''; upload(file); };
  $('#clearLightVideo').onclick = () => { info = null; showClip(); paint(); changed(); };
  $('#lightVideoFps').onchange = changed;
  $('#openLightCamera').onclick = async () => {
    if (opening || stream) { closeCamera(); changed(); return; }
    $('#lightVideoError').textContent = '';
    if (!navigator.mediaDevices?.getUserMedia || !window.isSecureContext) {
      $('#lightVideoError').textContent = '摄像头需要 HTTPS 或 localhost 访问；也可上传视频'; return;
    }
    const token = ++epoch; opening = true; paint(); changed();
    try {
      const camera = await navigator.mediaDevices.getUserMedia({ video:{width:{ideal:1280},height:{ideal:720},facingMode:'user'},audio:false });
      if (disposed || !visible || token !== epoch) { camera.getTracks().forEach(track=>track.stop()); return; }
      stream = camera; opening = false; preview.removeAttribute('src'); preview.removeAttribute('poster'); preview.srcObject = stream;
      preview.muted = true; preview.controls = false; await preview.play();
      stream.getVideoTracks()[0].addEventListener('ended', () => { if (stream) { closeCamera(); changed(); } });
    } catch (error) {
      if (token === epoch && !disposed) {
        opening = false;
        $('#lightVideoError').textContent = error.name === 'NotAllowedError' ? '摄像头权限未获允许，请在浏览器地址栏授权' : error.name === 'NotFoundError' ? '未检测到摄像头，请连接摄像头或上传视频' : `摄像头无法打开：${error.message}`;
        if (stream) closeCamera();
      }
    } finally { if (!disposed && token === epoch) { paint(); changed(); } }
  };
  $('#recordLightVideo').onclick = () => {
    if (recording()) { finalizing = true; clearInterval(timer); recorder.stop(); paint(); return; }
    if (!stream || disabled) return;
    if (!window.MediaRecorder) { $('#lightVideoError').textContent = '当前浏览器不支持录制，请上传视频'; return; }
    const mime = ['video/webm;codecs=vp9','video/webm;codecs=vp8','video/mp4'].find(type=>MediaRecorder.isTypeSupported(type));
    try {
      const chunks = [], token = epoch;
      recorder = new MediaRecorder(stream, mime ? { mimeType:mime } : undefined);
      recorder.ondataavailable = event => { if (event.data.size) chunks.push(event.data); };
      recorder.onerror = () => { $('#lightVideoError').textContent = '录制失败，请重试'; closeCamera(); changed(); };
      recorder.onstop = () => {
        if (disposed || token !== epoch) return;
        const type = recorder.mimeType; recorder = null; clearInterval(timer);
        const blob = new Blob(chunks,{type});
        upload(new File([blob],type.includes('mp4') ? 'camera.mp4' : 'camera.webm',{type}));
      };
      recordedSeconds = 0; recorder.start(250);
      timer = setInterval(() => { recordedSeconds++; if (recordedSeconds >= 30) { finalizing = true; clearInterval(timer); recorder.stop(); } paint(); },1000);
      paint(); changed();
    } catch (error) { $('#lightVideoError').textContent = `无法录制：${error.message}`; closeCamera(); changed(); }
  };
  const release = () => closeCamera(); window.addEventListener('pagehide',release);
  showClip(); paint();
  return {
    setVisible(value) { if (!value && visible) { closeCamera(); uploading = false; } visible = value; section.hidden = !value; },
    setDisabled(value) { disabled = value; if (value && (stream || opening)) closeCamera(); paint(); },
    source: () => info ? {url:info.poster_url,width:info.width,height:info.height} : null,
    value: () => info,
    blockers: () => uploading ? ['视频正在上传处理'] : opening || stream ? ['请先完成录制并关闭摄像头'] : info ? [] : ['请上传视频或录制摄像头视频'],
    fps: () => Number($('#lightVideoFps').value),
    snapshot: () => ({uploaded:info,fps:Number($('#lightVideoFps').value)}),
    dispose() { disposed = true; closeCamera(); window.removeEventListener('pagehide',release); },
  };
}
