export function mountBenchmarkImageViewer(root) {
  const $ = selector => root.querySelector(selector);
  const dialog = $("#benchmarkImageDialog"), image = $("#benchmarkPreviewImage"), stage = $("#benchmarkImageStage");
  let sample = null, index = 0, loaded = false, disposed = false;
  const urls = () => sample?.preview_images?.length ? sample.preview_images.map(asset => asset.url) : sample?.input_image_urls || [];
  const label = i => sample?.preview_images?.[i]?.label || (sample?.task_type === "CanvasEdit" ? ["干净原图", "画布指令"][i] || `输入图 ${i + 1}` : `参考图 ${i + 1}`);

  function layout() {
    if (!dialog.open || !loaded || !image.naturalWidth || !stage.clientWidth || !stage.clientHeight) return;
    const fit = Math.min((stage.clientWidth - 24) / image.naturalWidth, (stage.clientHeight - 24) / image.naturalHeight);
    const zoom = $("#benchmarkImageZoom").value;
    const scale = zoom === "actual" ? 1 : Math.max(.001, fit) * Number(zoom);
    image.style.width = `${Math.max(1, Math.floor(image.naturalWidth * scale))}px`;
    image.style.height = `${Math.max(1, Math.floor(image.naturalHeight * scale))}px`;
  }

  function render() {
    if (!sample || disposed) return;
    loaded = false; image.hidden = true;
    $("#benchmarkImageTitle").textContent = `${sample.extra?.title || sample.id} · ${label(index)}`;
    $("#benchmarkImageDetails").textContent = `${index + 1} / ${urls().length} · 载入原图…`;
    $("#benchmarkImageError").textContent = "";
    $("#benchmarkImagePrompt").textContent = sample.prompt || "";
    $("#benchmarkImagePrompt").hidden = !sample.prompt?.trim();
    $("#benchmarkImageZoom").value = "1";
    $("#benchmarkImageZoom").disabled = true;
    $("#benchmarkPrevImage").disabled = index <= 0;
    $("#benchmarkNextImage").disabled = index >= urls().length - 1;
    const tabs = $("#benchmarkImageTabs"); tabs.replaceChildren();
    urls().forEach((url, i) => {
      const button = document.createElement("button"); button.type = "button";
      button.textContent = label(i); button.className = "secondary-button";
      button.setAttribute("aria-pressed", String(i === index));
      button.onclick = () => { if (i !== index) { index = i; render(); } };
      tabs.append(button);
    });
    image.alt = `${sample.id} · ${label(index)}`;
    image.src = urls()[index];
    tabs.children[index]?.focus({ preventScroll: true });
  }

  image.addEventListener("load", () => {
    if (!sample || disposed) return;
    loaded = true; image.hidden = false;
    $("#benchmarkImageDetails").textContent = `${index + 1} / ${urls().length} · ${image.naturalWidth} × ${image.naturalHeight}`;
    $("#benchmarkImageZoom").disabled = false;
    stage.scrollTop = 0; stage.scrollLeft = 0; layout();
  });
  image.addEventListener("error", () => {
    if (!sample || disposed) return;
    loaded = false;
    $("#benchmarkImageError").textContent = "图像载入失败，请切换图片或关闭后重试。";
    $("#benchmarkImageDetails").textContent = `${index + 1} / ${urls().length}`;
  });
  $("#benchmarkImageZoom").onchange = () => { stage.scrollTop = 0; stage.scrollLeft = 0; layout(); };
  $("#closeBenchmarkImageBtn").onclick = () => dialog.close();
  $("#benchmarkPrevImage").onclick = () => { if (index > 0) { index--; render(); } };
  $("#benchmarkNextImage").onclick = () => { if (index < urls().length - 1) { index++; render(); } };
  dialog.addEventListener("keydown", event => {
    if (["INPUT", "TEXTAREA", "SELECT"].includes(event.target.tagName)) return;
    if (event.key === "ArrowLeft") { event.preventDefault(); $("#benchmarkPrevImage").click(); }
    if (event.key === "ArrowRight") { event.preventDefault(); $("#benchmarkNextImage").click(); }
  });
  dialog.addEventListener("close", () => { sample = null; loaded = false; image.hidden = true; image.removeAttribute("src"); });
  const observer = new ResizeObserver(layout); observer.observe(stage);
  return {
    open(record, imageIndex = 0) {
      if (disposed || (!record?.input_image_urls?.length && !record?.preview_images?.length)) return;
      sample = record; index = Math.max(0, Math.min(urls().length - 1, Number(imageIndex) || 0));
      if (!dialog.open) dialog.showModal();
      render();
    },
    close() { dialog.close(); },
    dispose() { disposed = true; observer.disconnect(); dialog.close(); },
  };
}
