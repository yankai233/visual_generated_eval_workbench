const escapeHtml = value => String(value ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;")
  .replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#039;");

export function needsChinese(text) {
  if (typeof text !== "string" || !/[A-Za-z]{2,}/.test(text)) return false;
  if (/\.(?:png|jpe?g|webp|gif|svg)$/i.test(text.trim()) || /^\*\*[\w.]+(?:、[\w.]+)+\*\*$/.test(text.trim())) return false;
  if (/\p{Script=Han}/u.test(text)) return /\b[A-Za-z]{2,}(?:[ \t]+[A-Za-z][A-Za-z'-]*){2}\b/.test(text);
  return !/^[A-Za-z0-9_.:/-]*[0-9_:/][A-Za-z0-9_.:/-]*$/.test(text.trim());
}

const translated = new Map();
const pending = new Map();
let timer = false;

async function flush() {
  timer = false;
  const entries = [...pending].filter(([, item]) => !item.sent);
  for (const [, item] of entries) item.sent = true;
  for (let offset = 0; offset < entries.length; offset += 48) {
    const batch = entries.slice(offset, offset + 48);
    const texts = batch.map(([text]) => text);
    let results;
    try {
      const response = await fetch("/api/display-translations", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ texts }),
        signal: AbortSignal.timeout(45000),
      });
      if (response.ok) results = (await response.json()).translations;
    } catch { /* Keep the original available and retry a later view. */ }
    batch.forEach(([text, item], index) => {
      const value = results?.[index] || "";
      if (value) translated.set(text, value);
      pending.delete(text);
      item.resolve(value);
    });
  }
}

export function chineseText(text) {
  if (!needsChinese(text)) return Promise.resolve("");
  if (translated.has(text)) return Promise.resolve(translated.get(text));
  if (!pending.has(text)) {
    let resolve;
    const promise = new Promise(done => { resolve = done; });
    pending.set(text, { promise, resolve, sent: false });
    if (!timer) {
      timer = true;
      queueMicrotask(flush);
    }
  }
  return pending.get(text).promise;
}

export const cachedChinese = text => translated.get(text) || "";

function excerpt(text) {
  const characters = Array.from(text);
  return characters.slice(0, 120).join("").replace(/\s+/g, " ").trimEnd() + (characters.length > 120 ? "…" : "");
}

const originalMarkup = text => `<details class="display-prompt-original"><summary>查看原文</summary><p>${escapeHtml(text)}</p></details>`;

export function promptMarkup(original, chinese = "", { label = "", fold = false } = {}) {
  if (!original && !chinese) return "";
  const display = chinese || translated.get(original) || original;
  const bilingual = Boolean(original && display !== original);
  const needs = !bilingual && needsChinese(original || "");
  const heading = label ? `<strong class="display-prompt-label">${escapeHtml(label)}</strong>` : "";
  const text = `<p class="display-prompt-text">${escapeHtml(display)}</p>`;
  const toggle = bilingual ? originalMarkup(original) : "";
  const contents = heading + text + toggle;
  const attributes = `class="display-prompt" ${needs ? 'data-awaiting-translation' : ''}`;
  if (fold && Array.from(display).length > 120) {
    return `<div ${attributes}><details class="sample-prompt prompt-details"><summary><span class="prompt-excerpt">${escapeHtml(excerpt(display))}</span><span class="prompt-more">展开提示词</span><span class="prompt-less">收起提示词</span></summary>${contents}</details></div>`;
  }
  return `<div ${attributes}>${fold ? `<div class="sample-prompt">${contents}</div>` : contents}</div>`;
}

export async function translatePrompts(root) {
  await Promise.all([...root.querySelectorAll("[data-awaiting-translation]")].map(async block => {
    const field = block.querySelector(".display-prompt-text");
    const original = field.textContent;
    const value = await chineseText(original);
    if (!value || !block.hasAttribute("data-awaiting-translation")) return;
    field.textContent = value;
    field.insertAdjacentHTML("afterend", originalMarkup(original));
    const summary = block.querySelector(".prompt-excerpt");
    if (summary) summary.textContent = excerpt(value);
    block.removeAttribute("data-awaiting-translation");
  }));
}

export function resultPrompts(record) {
  const effective = record.generation_prompt || record.prompt;
  const planned = record.editing_mode === "vlm_planned";
  return promptMarkup(effective, effective === record.prompt ? record.prompt_zh : "", { label: planned ? "VLM 生成的提示词（发送给图像模型）" : "发送给图像模型的提示词" })
    + (record.prompt && effective !== record.prompt ? promptMarkup(record.prompt, record.prompt_zh, { label: "原始请求提示词" }) : "")
    + promptMarkup(record.negative_prompt, "", { label: "负向提示词" });
}
