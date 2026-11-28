export const DEFAULT_BULB_COLOR = "#F7DF8A";
export const DEFAULT_BULB_SIZE = 80;
const revision = "provided-svg-20261120-v1";
const cache = new Map();
let iconText;

export function bulbStyle(cell) {
  const color = cell?.provenance?.bulb_color || DEFAULT_BULB_COLOR;
  const size = Number(cell?.provenance?.bulb_size || DEFAULT_BULB_SIZE);
  return { color: /^#[0-9a-f]{6}$/i.test(color) ? color : DEFAULT_BULB_COLOR,
    size: size >= 64 && size <= 256 ? size : DEFAULT_BULB_SIZE };
}

export function bulbSourceUrl(url) {
  return url.endsWith(".svg") ? `${url}?bulb=${revision}` : url;
}

export function clearBulbImageCache() {
  for (const pending of cache.values()) pending.then(url => { if (url.startsWith("blob:")) URL.revokeObjectURL(url); }).catch(() => {});
  cache.clear();
}

export async function bulbImageUrl(url, style = {}) {
  if (!url.endsWith(".svg")) return url;
  const { color, size } = { color: DEFAULT_BULB_COLOR, size: DEFAULT_BULB_SIZE, ...style };
  const key = `${url}|${color}|${size}`;
  if (!cache.has(key)) cache.set(key, (async () => {
    iconText ||= fetch(`/static/icons/relighting-bulb.svg?v=1`).then(response => {
      if (!response.ok) throw new Error("灯泡图标加载失败");
      return response.text();
    });
    const response = await fetch(bulbSourceUrl(url));
    if (!response.ok) throw new Error("图片加载失败");
    const parser = new DOMParser();
    const document = parser.parseFromString(await response.text(), "image/svg+xml");
    const old = document.querySelector("#light-bulb");
    if (!old) return bulbSourceUrl(url);
    const x = Number(old.getAttribute("data-anchor-x")), y = Number(old.getAttribute("data-anchor-y"));
    if (!Number.isFinite(x) || !Number.isFinite(y)) throw new Error("灯泡位置数据不完整");
    const bounds = document.documentElement.viewBox.baseVal;
    const bulb = parser.parseFromString(await iconText, "image/svg+xml").documentElement;
    bulb.setAttribute("id", "light-bulb");
    bulb.setAttribute("width", size); bulb.setAttribute("height", size);
    bulb.setAttribute("x", Math.max(4, Math.min(bounds.width - size - 4, x - size * .5)));
    bulb.setAttribute("y", Math.max(4, Math.min(bounds.height - size - 4, y - size * 438.4 / 1024)));
    bulb.setAttribute("data-anchor-x", x); bulb.setAttribute("data-anchor-y", y);
    bulb.querySelector("[data-bulb-color]").setAttribute("fill", color);
    old.replaceWith(document.importNode(bulb, true));
    return URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(document)], { type: "image/svg+xml" }));
  })());
  try { return await cache.get(key); }
  catch (error) { cache.delete(key); throw error; }
}

export function applyBoardBulbStyles(root, cells, onError) {
  const byId = new Map(cells.map(cell => [cell.id, cell]));
  return Promise.all(Array.from(root.querySelectorAll("img[data-bulb-source]"), image => {
    const cell = byId.get(image.closest("[data-cell]").dataset.cell);
    const request = `${cell.url}|${JSON.stringify(bulbStyle(cell))}`;
    image.dataset.bulbRequest = request;
    return bulbImageUrl(cell.url, bulbStyle(cell)).then(url => {
      if (image.isConnected && image.dataset.bulbRequest === request) image.src = url;
      return url.startsWith("blob:") ? cell.id : null;
    }).catch(onError);
  }));
}
