/* Data are read-only. Browser layer edits are a separate, disposable preview. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const ops = {add:'增加对象', remove:'删除对象', move:'移动对象', replace:'替换对象', attribute:'编辑属性'};
  const statuses = {accepted:'自动验收通过', rejected_visual:'视觉审核未通过', blocked_by_audit:'图层审核拦截', rejected_program:'像素检查未通过'};
  const modes = {canvas_only:'图上涂鸦 + 图中文字', scribble_text:'图上涂鸦 + 外部文本', canvas_text:'图上涂鸦、图中文字 + 外部文本'};
  const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const fmt = (n, unit='ms') => n == null ? '—' : `${Number(n).toFixed(unit === 's' ? 2 : 1)} ${unit}`;
  let apiBase = '/api/datasets/', data, timing, activeUid, currentMode = 'canvas_only', detailSerial = 0;
  let scene, layers = [], selected = new Set(), undo = [], editorSerial = 0, drag = null;
  const collection = new URLSearchParams(location.search).get('collection') || 'v2';
  const url = (resource, params={}) => apiBase + resource + '?' + new URLSearchParams({collection,...params});
  const asset = (key, layer) => url('asset', {scene:key, layer});
  function showError(error) { $('error').textContent = String(error.message || error); $('error').hidden = false; }
  function clearError() { $('error').hidden = true; }
  async function get(resource, params={}) {
    const response = await fetch(url(resource, params));
    if (!response.ok) throw new Error(`数据读取失败 (${response.status})：${resource}`);
    return response.json();
  }
  function metric(value, label) { return `<div class="metric"><strong>${escape(value)}</strong><span>${escape(label)}</span></div>`; }
  function openImage(src) { $('largeImage').src = src; $('imageDialog').showModal(); }
  $('closeImage').onclick = () => $('imageDialog').close();
  $('imageDialog').onclick = event => { if (event.target === $('imageDialog')) $('imageDialog').close(); };
  document.addEventListener('click', event => { const im = event.target.closest('[data-zoom]'); if (im) openImage(im.src); });
  async function tab(name) {
    for (const button of document.querySelectorAll('[data-tab]')) button.setAttribute('aria-selected', String(button.dataset.tab === name));
    for (const n of ['quality','layers','timing']) $(n+'Panel').hidden = n !== name;
    if (name === 'layers' && !scene) await loadScene($('sceneSelect').value);
    if (name === 'timing') await loadTiming();
  }
  document.querySelectorAll('[data-tab]').forEach(button => button.onclick = () => tab(button.dataset.tab).catch(showError));

  function filteredRecords() {
    const search = $('recordSearch').value.trim().toLowerCase();
    return data.records.filter(r => (!$('datasetFilter').value || r.scene_key.startsWith($('datasetFilter').value+'/')) &&
      (!$('operationFilter').value || r.operation === $('operationFilter').value) &&
      (!$('statusFilter').value || r.status === $('statusFilter').value) &&
      (!search || `${r.uid} ${r.scope_name} ${r.instruction.external_text}`.toLowerCase().includes(search)));
  }
  function renderList() {
    const rows = filteredRecords();
    $('recordCount').textContent = `${rows.length} 条`;
    if (!rows.some(r => r.uid === activeUid)) activeUid = rows[0]?.uid;
    $('recordList').innerHTML = rows.length ? rows.map(r => `<button class="record-button ${r.uid === activeUid?'active':''}" data-uid="${escape(r.uid)}" role="listitem"><small>${escape(r.scene_key.split('/')[0])}</small><strong>${escape(r.scene_key.split('/')[1])}</strong><em>${ops[r.operation]}</em><span>${escape(r.edit_id)} · ${escape(r.scope_name)}</span></button>`).join('') : '<div class="empty">没有符合筛选条件的记录</div>';
    $('recordList').querySelectorAll('[data-uid]').forEach(button => button.onclick = () => { activeUid = button.dataset.uid; renderList(); });
    showRecord();
  }
  function imageCard(title, kind, record) {
    return `<figure class="image-card"><figcaption>${title}<span>点击查看原分辨率</span></figcaption><img data-zoom alt="${title}" src="${escape(url('preview',{uid:record.uid,mode:currentMode,kind}))}"></figure>`;
  }
  async function showRecord() {
    const serial = ++detailSerial;
    const record = data.records.find(r => r.uid === activeUid);
    if (!record) { $('recordDetail').innerHTML = '<div class="empty">请选择编辑记录</div>'; return; }
    const blocked = record.status === 'blocked_by_audit';
    const measurement = timing?.records.find(r => r.uid === record.uid);
    const note = currentMode === 'canvas_only' ? '无外部文本；指令已绘制在输入图中。' : record.instruction.external_text;
    $('recordDetail').innerHTML = `
      <div class="detail-heading"><div><h2>${ops[record.operation]} <span class="muted">/ ${escape(record.scene_key.split('/')[1])}</span></h2><p>${escape(record.uid)}</p></div><span class="badge ${record.status}">${statuses[record.status]}</span></div>
      ${blocked ? '<p class="notice">该方案被图层审核拦截，没有有效训练输入或 GT。下方只展示原始场景，供检查原因。</p>' : `<div class="mode-row"><label for="inputMode">输入方式</label><select id="inputMode">${Object.entries(modes).map(([key,label])=>`<option value="${key}" ${currentMode===key?'selected':''}>${label}</option>`).join('')}</select><span class="muted">三种模式共享同一 GT</span></div>`}
      ${blocked ? `<figure class="image-card"><figcaption>原始场景（非训练输入 / GT）</figcaption><img data-zoom alt="被拦截方案的原始场景" src="${escape(asset(record.scene_key,'whole'))}"></figure>` : `<div class="image-pair">${imageCard('输入 · 含涂鸦','annotated',record)}${imageCard(record.status==='accepted'?'GT · 目标图':'候选目标图 · 未通过验收','target',record)}</div><div class="input-text"><h3>模型收到的外部文本</h3><p id="externalText">${escape(note)}</p></div>`}
      <div class="detail-meta"><span>编辑图层：${escape(record.target_layer_ids.join(', '))}</span>${record.preserve_layer_ids?.length?`<span>明确保留：${escape(record.preserve_layer_ids.join(', '))}</span>`:''}${record.operation==='move'?'<span>移动后置前景 · 保留组内层序</span>':''}<span>输入 + GT：${fmt(measurement?.measurement?.input_gt_ms)}</span></div>
      <div class="quality-note"><b>自动质量审核 · 尚未人工标注</b><br>${escape(record.quality?.reason || record.audit_block_reason || '图层不满足该编辑操作的条件，详见下方审核信息。')}${record.program_qc ? `<br>编辑范围外变化像素：${record.program_qc.outside_changed_pixels} · 像素检查：${record.program_qc.passed?'通过':'未通过'}`:''}</div>
      <details id="auditDetails"><summary>查看图层内容与污染筛选依据</summary><div id="recordAudit">正在读取图层审核…</div></details>
      ${blocked?'':`<details><summary>查看未标注源图与变化区域</summary><div class="thumbs"><img data-zoom alt="未标注源图" src="${escape(url('preview',{uid:record.uid,mode:currentMode,kind:'source'}))}" loading="lazy"><img data-zoom alt="实际像素变化区域" src="${escape(url('preview',{uid:record.uid,mode:currentMode,kind:'actual_change_mask'}))}" loading="lazy"></div></details>`}
      <details><summary>完整编辑 recipe 与保留的文本指令</summary><pre>${escape(JSON.stringify(record,null,2))}</pre></details>`;
    if ($('inputMode')) $('inputMode').onchange = () => { currentMode = $('inputMode').value; showRecord(); };
    $('recordDetail').querySelectorAll('img').forEach(im => im.onerror = () => { if (serial === detailSerial) showError('预览加载失败。请检查数据服务连接；被修改的源文件或像素哈希不一致会拒绝显示。'); });
    try {
      const s = await get('scene',{scene:record.scene_key});
      if (serial !== detailSerial) return;
      $('recordAudit').innerHTML = `<p>${escape(s.audit?.scene_reason || '该场景没有审核记录。')}</p><div class="audit-items">${(s.audit?.layers || []).map(l=>`<div class="audit-item"><b>${escape(l.layer_id)} · ${l.contaminated?'含污染 / 关联残留':'独立可用'}</b><p>${escape(l.visible_content)}</p><p>${escape(l.reason)}</p><div class="thumbs"><img loading="lazy" data-zoom alt="${escape(l.layer_id)} 原始透明图层" src="${escape(asset(record.scene_key,l.layer_id))}"></div></div>`).join('')}</div>`;
    } catch (error) { if (serial === detailSerial) showError(error); }
  }
  for (const id of ['datasetFilter','operationFilter','statusFilter']) $(id).onchange = renderList;
  $('recordSearch').oninput = renderList;

  // Interactive Pro editor: original base and native alpha layers, no model calls.
  function snapshot() { return layers.map(({image,...l})=>({...l})); }
  function saveUndo() { undo.push(snapshot()); if (undo.length > 30) undo.shift(); }
  function selectedLayers() { return layers.filter(l=>selected.has(l.id)); }
  function bringFront() { layers = [...layers.filter(l=>!selected.has(l.id)), ...selectedLayers()]; }
  function svgNode(name, attributes={}) { const el=document.createElementNS('http://www.w3.org/2000/svg',name); for (const [k,v] of Object.entries(attributes)) el.setAttribute(k,v); return el; }
  function transform(l) { return `translate(${l.x} ${l.y}) rotate(${l.rotation} ${l.width*l.scale/2} ${l.height*l.scale/2}) scale(${l.scale})`; }
  async function loadScene(key) {
    clearError(); const serial = ++editorSerial;
    $('layerCanvas').innerHTML = ''; $('layerList').innerHTML = '<div class="empty">正在读取图层…</div>';
    const next = await get('scene',{scene:key});
    const loaded = await Promise.all(next.layers.map(async l => {
      const image = new Image(); image.crossOrigin = 'anonymous'; image.src = asset(key,l.id); await image.decode();
      return {...l,image,x:l.box[0],y:l.box[1],scale:1,rotation:0,visible:true};
    }));
    const base = new Image(); base.crossOrigin = 'anonymous'; base.src = asset(key,'base'); await base.decode();
    if (serial !== editorSerial) return;
    scene = {...next,base}; layers = loaded; undo = []; selected = new Set(layers.length?[layers[layers.length-1].id]:[]);
    const svg = $('layerCanvas'); svg.setAttribute('viewBox',`0 0 ${scene.size.join(' ')}`);
    svg.setAttribute('width',scene.size[0]); svg.setAttribute('height',scene.size[1]); svg.dataset.scene = key;
    $('sceneCaption').textContent = scene.caption;
    $('layerCount').textContent = `${layers.length} 层 · 顶层在上`;
    if (![...$('sceneSelect').options].some(o=>o.value===key)) $('sceneSelect').add(new Option(`${key.split('/')[1]} · 原始 Pro`,key));
    $('sceneSelect').value=key; renderEditor();
  }
  function renderEditor() {
    if (!scene) return;
    const svg=$('layerCanvas'); svg.replaceChildren(svgNode('image',{href:scene.base.src,x:0,y:0,width:scene.size[0],height:scene.size[1],'data-base':'true'}));
    for (const l of layers) {
      const group=svgNode('g',{'data-layer':l.id,transform:transform(l),opacity:l.visible?1:0});
      group.style.pointerEvents=l.visible?'auto':'none'; group.style.cursor='move';
      group.append(svgNode('image',{href:l.image.src,width:l.width,height:l.height,preserveAspectRatio:'none'}));
      if (selected.has(l.id) && l.visible) group.append(svgNode('rect',{width:l.width,height:l.height,fill:'none',stroke:'#3466ff','stroke-width':2,'vector-effect':'non-scaling-stroke','stroke-dasharray':'6 3','pointer-events':'none'}));
      svg.append(group);
    }
    $('layerList').innerHTML = [...layers].reverse().map(l => `<div class="layer-row ${selected.has(l.id)?'active':''}" data-layer-id="${escape(l.id)}" tabindex="0" role="button" aria-label="选择 ${escape(l.id)}"><input type="checkbox" data-visible="${escape(l.id)}" ${l.visible?'checked':''} aria-label="显示 ${escape(l.id)}"><img src="${escape(l.image.src)}" alt=""><span>${escape(l.id)}<small>${Math.round(l.width*l.scale)} × ${Math.round(l.height*l.scale)}</small></span></div>`).join('');
    $('layerList').querySelectorAll('[data-layer-id]').forEach(row => {
      const select = event => { if(event.target.matches('input')) return; const id=row.dataset.layerId; if(event.shiftKey) { if(selected.has(id)) selected.delete(id); else selected.add(id); } else selected=new Set([id]); renderEditor(); };
      row.onclick=select; row.onkeydown=event=>{ if(event.key==='Enter'||event.key===' ') { event.preventDefault(); select(event); } };
    });
    $('layerList').querySelectorAll('[data-visible]').forEach(input=>input.onchange=()=>{ saveUndo(); layers.find(l=>l.id===input.dataset.visible).visible=input.checked; renderEditor(); });
    syncProperties();
  }
  function syncProperties() {
    const picked=selectedLayers(), l=picked[0];
    $('selectedLabel').textContent=picked.length>1?`已选 ${picked.length} 层 · 拖动可整体移动`:(l?.id || '选择图层以调整');
    for (const [id,key,factor] of [['layerX','x',1],['layerY','y',1],['layerScale','scale',100],['layerRotation','rotation',1]]) {
      $(id).disabled=picked.length!==1; $(id).value=l?Math.round(l[key]*factor):'';
    }
    $('layerCaption').textContent=l?.caption || '';
    const audit=scene?.audit?.layers.find(a=>a.layer_id===l?.id);
    $('layerAudit').textContent=audit?`${audit.contaminated?'原始图层存在污染，构造时需限制操作。':'试验中的图层审核：可用。'} ${audit.reason}`:'该原始 Pro 样本不在本轮审核范围内，手动操作只用于观察图层质量。';
    $('undoLayer').disabled=!undo.length;
  }
  function point(event) {
    const p = new DOMPoint(event.clientX,event.clientY);
    return p.matrixTransform($('layerCanvas').getScreenCTM().inverse());
  }
  $('layerCanvas').onpointerdown=event=>{
    if(event.button!==0) return;
    const target=event.target.closest('[data-layer]');
    if(!target) { selected.clear(); renderEditor(); return; }
    event.preventDefault(); const id=target.dataset.layer;
    if(event.shiftKey) { if(selected.has(id)) selected.delete(id); else selected.add(id); renderEditor(); return; }
    if(!selected.has(id)) selected=new Set([id]);
    saveUndo(); bringFront(); const start=point(event);
    drag={start, positions:selectedLayers().map(l=>({id:l.id,x:l.x,y:l.y}))};
    $('layerCanvas').setPointerCapture(event.pointerId); $('layerCanvas').focus(); renderEditor();
  };
  $('layerCanvas').onpointermove=event=>{
    if(!drag) return;
    const p=point(event),dx=p.x-drag.start.x,dy=p.y-drag.start.y;
    for(const original of drag.positions) {
      const l=layers.find(v=>v.id===original.id); l.x=original.x+dx; l.y=original.y+dy;
      $('layerCanvas').querySelector(`[data-layer="${l.id}"]`).setAttribute('transform',transform(l));
    }
    syncProperties();
  };
  const endDrag=()=>{ if(drag) { drag=null; renderEditor(); } };
  $('layerCanvas').onpointerup=endDrag; $('layerCanvas').onpointercancel=endDrag;
  $('layerCanvas').onkeydown=event=>{
    if(!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(event.key)||!selected.size) return;
    event.preventDefault();saveUndo();bringFront();const delta=event.shiftKey?10:1;
    selectedLayers().forEach(l=>{ l.x+=event.key==='ArrowLeft'?-delta:event.key==='ArrowRight'?delta:0; l.y+=event.key==='ArrowUp'?-delta:event.key==='ArrowDown'?delta:0; });renderEditor();
  };
  for (const [id,key,factor] of [['layerX','x',1],['layerY','y',1],['layerScale','scale',100],['layerRotation','rotation',1]]) $(id).onchange=()=>{
    const l=selectedLayers()[0], value=Number($(id).value)/factor;
    if(!l||!Number.isFinite(value)|| (key==='scale' && (value<.05||value>5))) {syncProperties();return;}
    saveUndo();l[key]=value;if(key==='x'||key==='y') bringFront();renderEditor();
  };
  $('layerFront').onclick=()=>{if(!selected.size)return;saveUndo();bringFront();renderEditor();};
  $('layerBack').onclick=()=>{if(!selected.size)return;saveUndo();layers=[...selectedLayers(),...layers.filter(l=>!selected.has(l.id))];renderEditor();};
  $('undoLayer').onclick=()=>{if(!undo.length)return;const images=new Map(layers.map(l=>[l.id,l.image]));layers=undo.pop().map(l=>({...l,image:images.get(l.id)}));renderEditor();};
  $('resetLayers').onclick=()=>{
    if(!scene)return;
    const images=new Map(layers.map(l=>[l.id,l.image]));
    layers=scene.layers.map(l=>({...l,image:images.get(l.id),x:l.box[0],y:l.box[1],scale:1,rotation:0,visible:true}));
    undo=[];selected=new Set(layers.length?[layers[layers.length-1].id]:[]);renderEditor();
  };
  $('sceneSelect').onchange=()=>loadScene($('sceneSelect').value).catch(showError);
  $('viewZoom').onchange=()=>{const factor=Number($('viewZoom').value),svg=$('layerCanvas');svg.style.maxWidth=factor===1?'100%':'none';svg.style.maxHeight=factor===1?'100%':'none';svg.style.height=`${factor*100}%`;};
  $('proSearchForm').onsubmit=async event=>{
    event.preventDefault();try {const result=await get('pro-scenes',{q:$('proSearch').value.trim()});
      $('proResults').innerHTML=result.ids.map(id=>`<option value="PrismLayersPro/${escape(id)}">${escape(id)}</option>`).join('');
      $('proResults').hidden=$('loadPro').hidden=!result.ids.length;
      $('proTotal').textContent=`找到 ${result.total.toLocaleString()} 个，展示前 ${result.ids.length} 个`;
    }catch(error){showError(error);}
  };
  $('loadPro').onclick=()=>loadScene($('proResults').value).catch(showError);
  function download(blob,name) {const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),3000);}
  $('exportPng').onclick=()=>{
    if(!scene)return;
    try {const canvas=document.createElement('canvas');[canvas.width,canvas.height]=scene.size;const ctx=canvas.getContext('2d');ctx.drawImage(scene.base,0,0,canvas.width,canvas.height);
      for(const l of layers.filter(l=>l.visible)) {const w=l.width*l.scale,h=l.height*l.scale;ctx.save();ctx.translate(l.x+w/2,l.y+h/2);ctx.rotate(l.rotation*Math.PI/180);ctx.drawImage(l.image,-w/2,-h/2,w,h);ctx.restore();}
      canvas.toBlob(blob=>{if(blob)download(blob,scene.key.split('/')[1]+'-manual-preview.png');},'image/png');
    }catch(error){showError(error);}
  };

  async function loadTiming() {
    timing=await get('timings');
    if(timing.status!=='complete') { $('timingSummary').innerHTML='<p class="notice">逐样本计时尚未完成。稍后重新点击此页签刷新；缺失耗时不会用估计值代替。</p>'; return; }
    const summary=timing.summary.input_gt_ms;
    $('timingSummary').innerHTML=`<div class="metrics">${metric(timing.counts.measured,'实测可重建记录')}${metric(fmt(summary.mean),'输入 + GT · 平均')}${metric(fmt(summary.p50),'输入 + GT · P50')}${metric(fmt(summary.p95),'输入 + GT · P95')}${metric(timing.counts.blocked,'审核拦截 · 未生成')}</div><p class="timing-info">${escape(timing.timestamp_utc)} · CPU · Pillow ${escape(timing.protocol.pillow)} · 每条 ${timing.protocol.repeats} 次取均值。无应用图片缓存，操作系统文件缓存未清空。<br>“合成图像”单独测量源图、目标图与对象 mask；“完整重建”已包含合成、涂鸦和像素检查；“输入 + GT PNG”再加两张 PNG 的内存编码，三列不能相加。<br>${timing.protocol.attribute_origin==='fresh'?'Qwen 耗时来自本次实际生成的日志':'Qwen 耗时来自 v1 原始日志，v2 复用属性图'}；累计尝试包含被拒绝尝试。计时可能包含首次模型加载与保存 PNG。历史每条编辑的端到端构造耗时未记录，统一留空。</p>`;
    const max=Math.max(...Object.values(timing.by_operation).map(s=>s.input_gt_ms.mean || 0));
    $('timingSummary').insertAdjacentHTML('beforeend','<p class="timing-info">运行条件：共享 CPU 机器，非独占性能测试。以上为 recipe 重建速度，不含规划、模型生成与审核的端到端时间。</p>');
    $('timingSummary').insertAdjacentHTML('beforeend',`<div class="timing-bars">${Object.entries(timing.by_operation).map(([op,s])=>`<div class="timing-bar">${ops[op]}<b>${fmt(s.input_gt_ms.mean)}</b><i><span style="width:${100*s.input_gt_ms.mean/max}%"></span></i></div>`).join('')}</div>`);
    renderTimingRows();
    $('sceneTimingRows').innerHTML=timing.scenes.map(s=>`<tr><td>${escape(s.scene_key)}</td><td>${fmt(s.audit_seconds,'s')}</td><td>${fmt(s.review_seconds,'s')}</td><td>${s.review_calls}</td></tr>`).join('');
  }
  function renderTimingRows() {
    if(timing?.status!=='complete')return;
    let rows=timing.records.filter(r=>(!$('timingOperation').value||r.operation===$('timingOperation').value)&&(!$('timingStatus').value||r.status===$('timingStatus').value));
    const sort=$('timingSort').value;
    rows.sort((a,b)=>sort==='uid'?a.uid.localeCompare(b.uid):!a.measurement?1:!b.measurement?-1:(a.measurement.input_gt_ms-b.measurement.input_gt_ms)*(sort==='slow'?-1:1));
    $('timingCount').textContent=`${rows.length} 条记录`;
    $('timingRows').innerHTML=rows.map(r=>`<tr><td><button data-record="${escape(r.uid)}">${escape(r.scene_key)}</button><small>${escape(r.uid.split('/').pop())}</small></td><td>${ops[r.operation]}<small>${statuses[r.status]}</small></td><td>${fmt(r.measurement?.compose_ms)}</td><td>${fmt(r.measurement?.bundle_ms)}</td><td>${fmt(r.measurement?.input_gt_ms)}</td><td>${fmt(r.historical_attribute?.selected_attempt_seconds,'s')}</td><td>${fmt(r.historical_attribute?.total_attempt_seconds,'s')}${r.historical_attribute?.attempts?`<small>${r.historical_attribute.attempts.length} 次尝试 · ${r.historical_attribute.reused_in_v2===false?'本次生成':'v1 复用'}</small>`:''}</td><td>未记录</td></tr>`).join('');
    $('timingRows').querySelectorAll('[data-record]').forEach(button=>button.onclick=()=>{
      for(const id of ['datasetFilter','operationFilter','statusFilter','recordSearch'])$(id).value='';activeUid=button.dataset.record;tab('quality');renderList();
    });
  }
  for(const id of ['timingOperation','timingStatus','timingSort'])$(id).onchange=renderTimingRows;
  $('downloadTiming').onclick=()=>{if(timing?.status==='complete')download(new Blob([JSON.stringify(timing,null,2)],{type:'application/json'}),'prism-v2-timings.json');};

  async function init() {
    if(location.protocol==='file:') throw new Error('请通过生成评测台的“查看数据集”入口打开，或访问 http://服务器地址:8777；此 HTML 使用按需渲染接口。');
    try { data=await get('catalog'); }
    catch (_) {
      const bridge=new URL(location.origin);bridge.port='8777';apiBase=bridge.origin+'/api/datasets/';
      data=await get('catalog');
    }
    $('service').textContent=data.name+' · 只读数据服务已连接';
    $('collectionSelect').innerHTML=(data.collections || [{id:'v2',name:'v2 · 20 场景试验'}]).map(c=>`<option value="${escape(c.id)}" ${c.id===collection?'selected':''}>${escape(c.name)}</option>`).join('');
    $('collectionSelect').onchange=()=>{const next=new URL(location.href);next.searchParams.set('collection',$('collectionSelect').value);location.assign(next.href);};
    if(location.port==='8777'){const home=new URL(location.href);home.port='7861';home.pathname='/';home.search='';$('backHome').href=home.href;}
    const s=data.summary;
    $('metrics').innerHTML=metric(s.scenes,'本轮原始场景')+metric(s.records,'编辑方案')+metric(s.states.accepted||0,'自动验收通过')+metric(s.records-(s.states.accepted||0),'未通过 / 拦截')+metric('0','派生图像落盘 · 按需重建');
    const pilot=data.scenes.filter(s=>s.dataset==='PrismLayersPro');
    const keys=[data.pro_demo,...pilot.map(s=>s.key).filter(k=>k!==data.pro_demo)];
    $('sceneSelect').innerHTML=keys.map(key=>`<option value="${escape(key)}">${escape(key.split('/')[1])} · ${key===data.primary_scene?'本次构造样本':key===data.pro_demo?'官网同编号样本':'v2 试验 / 参考样本'}</option>`).join('');
    $('proTotal').textContent=`可查找全部 ${data.pro_total.toLocaleString()} 个 Pro 样本`;
    try{timing=await get('timings');}catch(_){timing=null;}
    activeUid=data.records.find(r=>r.operation==='move'&&r.status==='accepted')?.uid;
    const requested=data.records.find(r=>r.uid===new URLSearchParams(location.search).get('uid'));
    if(requested){activeUid=requested.uid;$('statusFilter').value=requested.status==='rejected_program'?'':requested.status;}
    if(!s.states.accepted)$('statusFilter').value='';
    renderList();
  }
  init().catch(error=>{ $('service').textContent='连接失败';showError(`${error.message}。若通过 SSH 访问，请同时转发 7861 与 8777 端口。`); });
})();
