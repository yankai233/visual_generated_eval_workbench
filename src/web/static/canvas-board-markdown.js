const cache = new Map();
let exportStyles;

export function hasBoardMarkdown(text) {
  return /^[ \t]*(?:#{1,6}(?:[ \t]|$)|>|(?:[-+*]|\d+[.)])[ \t]|[-*_]{3,}[ \t]*$|\|)/m.test(text)
    || /[*_`~]|\[[^\]]+\]|<https?:\/\/|\n[ \t]*\n| {2}\n/.test(text);
}

export function renderBoardMarkdown(text) {
  if (!cache.has(text)) {
    if (cache.size >= 128) cache.delete(cache.keys().next().value);
    cache.set(text, fetch("/api/tools/markdown/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content: text }),
      signal: AbortSignal.timeout(8000),
    }).then(async response => {
      if (!response.ok) throw new Error("Markdown 渲染失败");
      const { html } = await response.json();
      const template = document.createElement("template");
      template.innerHTML = html;
      for (const image of template.content.querySelectorAll("img")) image.replaceWith(document.createTextNode(image.alt));
      for (const link of template.content.querySelectorAll("a")) {
        link.target = "_blank";
        link.rel = "noopener noreferrer";
      }
      return template.content;
    }).catch(error => {
      cache.delete(text);
      throw error;
    }));
  }
  return cache.get(text);
}

export function loadBoardMarkdownStyles() {
  exportStyles ||= fetch("/static/canvas-board-markdown.css?v=1").then(response => {
    if (!response.ok) throw new Error("Markdown 样式加载失败");
    return response.text();
  }).catch(error => { exportStyles = null; throw error; });
  return exportStyles;
}

export async function renderMarkdownImage(text, width, height, typography) {
  const [fragment, css] = await Promise.all([renderBoardMarkdown(text), loadBoardMarkdownStyles()]);
  const frame = document.createElementNS("http://www.w3.org/1999/xhtml", "div");
  Object.assign(frame.style, { width: "100%", height: "100%", padding: "16px", boxSizing: "border-box",
    display: "flex", alignItems: "center", overflow: "hidden" });
  const content = document.createElement("div");
  content.className = "canvas-markdown";
  Object.assign(content.style, { font: typography.font, textAlign: typography.align, width: "100%", maxHeight: "100%", overflow: "hidden" });
  content.append(fragment.cloneNode(true));
  const style = document.createElement("style");
  style.textContent = css;
  frame.append(style, content);
  const html = new XMLSerializer().serializeToString(frame);
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}"><foreignObject width="100%" height="100%">${html}</foreignObject></svg>`;
  const image = new Image();
  image.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
  await image.decode();
  return image;
}
