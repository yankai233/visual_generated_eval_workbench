export function mountBenchmarkImageViewer(root) {
  const $ = selector => root.querySelector(selector);
  const dialog = $("#benchmarkImageDialog"), stage = $("#benchmarkImageStage");
  const details = $("#benchmarkImageDetails"), zoom = $("#benchmarkImageZoom");
  let sample = null, assets = [], index = 0, visibleImage = null, disposed = false;
  const label = i => assets[i]?.label || (sample?.task_type === "CanvasEdit" ? ["干净原图", "画布指令"][i] || `输入图 ${i + 1}` : `参考图 ${i + 1}`);

  function layout() {
    if (!dialog.open || !visibleImage || !stage.clientWidth || !stage.clientHeight) return;
    const { naturalWidth, naturalHeight } = visibleImage;
    const fit = Math.min((stage.clientWidth - 24) / naturalWidth, (stage.clientHeight - 24) / naturalHeight);
    const scale = zoom.value === "actual" ? 1 : Math.max(.001, fit) * Number(zoom.value);
    visibleImage.style.width = `${Math.max(1, Math.floor(naturalWidth * scale))}px`;
    visibleImage.style.height = `${Math.max(1, Math.floor(naturalHeight * scale))}px`;
  }

  function clearImages() {
    for (const image of stage.querySelectorAll("img")) image.removeAttribute("src");
    stage.replaceChildren();
    visibleImage = null;
  }

  function showImage(image) {
    if (visibleImage) visibleImage.hidden = true;
    visibleImage = image;
    image.hidden = false;
    layout();
    stage.scrollTop = 0;
    stage.scrollLeft = 0;
  }

  function render() {
    if (!sample || disposed) return;
    clearImages();
    const asset = assets[index];
    const position = `${index + 1} / ${assets.length}`;
    $("#benchmarkImageTitle").textContent = `${sample.extra?.title || sample.id} · ${label(index)}`;
    details.textContent = `${position} · 载入原图…`;
    $("#benchmarkImageError").textContent = "";
    $("#benchmarkImagePrompt").textContent = sample.prompt || "";
    $("#benchmarkImagePrompt").hidden = !sample.prompt?.trim();
    zoom.value = "1";
    zoom.disabled = true;
    $("#benchmarkPrevImage").disabled = index <= 0;
    $("#benchmarkNextImage").disabled = index >= assets.length - 1;
    const tabs = $("#benchmarkImageTabs"); tabs.replaceChildren();
    assets.forEach((_, i) => {
      const button = document.createElement("button"); button.type = "button";
      button.textContent = label(i); button.className = "secondary-button";
      button.setAttribute("aria-pressed", String(i === index));
      button.onclick = () => { if (i !== index) { index = i; render(); } };
      tabs.append(button);
    });

    const original = new Image();
    original.id = "benchmarkPreviewImage";
    original.alt = `${sample.id} · ${label(index)}`;
    original.hidden = true;
    original.fetchPriority = "high";
    stage.append(original);
    const isCurrent = () => dialog.open && !disposed && original.parentNode === stage;

    original.onload = () => {
      if (!isCurrent()) return;
      showImage(original);
      details.textContent = `${position} · ${original.naturalWidth} × ${original.naturalHeight}`;
      zoom.disabled = false;
    };
    original.onerror = () => {
      if (!isCurrent()) return;
      $("#benchmarkImageError").textContent = "原图载入失败，请切换图片或关闭后重试。";
      details.textContent = position;
    };

    if (asset.thumbnail_url && asset.thumbnail_url !== asset.url) {
      const thumbnail = new Image();
      thumbnail.className = "benchmark-image-placeholder";
      thumbnail.alt = original.alt;
      thumbnail.hidden = true;
      thumbnail.onload = () => {
        if (isCurrent() && visibleImage !== original) showImage(thumbnail);
      };
      stage.append(thumbnail);
      thumbnail.src = asset.thumbnail_url;
    }
    original.src = asset.url;
    tabs.children[index]?.focus({ preventScroll: true });
  }

  zoom.onchange = () => { stage.scrollTop = 0; stage.scrollLeft = 0; layout(); };
  $("#closeBenchmarkImageBtn").onclick = () => dialog.close();
  $("#benchmarkPrevImage").onclick = () => { if (index > 0) { index--; render(); } };
  $("#benchmarkNextImage").onclick = () => { if (index < assets.length - 1) { index++; render(); } };
  dialog.addEventListener("keydown", event => {
    if (["INPUT", "TEXTAREA", "SELECT"].includes(event.target.tagName)) return;
    if (event.key === "ArrowLeft") { event.preventDefault(); $("#benchmarkPrevImage").click(); }
    if (event.key === "ArrowRight") { event.preventDefault(); $("#benchmarkNextImage").click(); }
  });
  dialog.addEventListener("close", () => {
    if (dialog.open) return;
    sample = null;
    assets = [];
    clearImages();
  });
  const observer = new ResizeObserver(layout); observer.observe(stage);
  return {
    open(record, imageIndex = 0) {
      if (disposed || (!record?.input_image_urls?.length && !record?.preview_images?.length)) return;
      sample = record;
      assets = record.preview_images?.length ? record.preview_images : record.input_image_urls.map((url, i) => ({
        url, thumbnail_url: record.input_thumbnail_urls?.[i],
      }));
      index = Math.max(0, Math.min(assets.length - 1, Number(imageIndex) || 0));
      if (!dialog.open) dialog.showModal();
      render();
    },
    close() { dialog.close(); },
    dispose() { disposed = true; observer.disconnect(); dialog.close(); },
  };
}
