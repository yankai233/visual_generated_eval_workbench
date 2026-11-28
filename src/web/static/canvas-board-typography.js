export const BOARD_FONTS = {
  sans: { label: "思源黑体", family: '"Canvas Sans", sans-serif' },
  serif: { label: "思源宋体", family: '"Canvas Serif", serif' },
  handwriting: { label: "手写体", family: '"Canvas Handwriting", "Canvas Sans", sans-serif' },
  mono: { label: "等宽字体", family: '"Canvas Mono", "Canvas Sans", monospace' },
};
export const TEXT_DEFAULTS = {
  row_label: { align: "center", font_size: 12, font_family: "sans" },
  column_label: { align: "center", font_size: 12, font_family: "sans" },
  caption: { align: "center", font_size: 12, font_family: "sans" },
  text: { align: "center", font_size: 16, font_family: "sans" },
};
export function boardTextStyle(board, item, kind) {
  const style = { ...TEXT_DEFAULTS[kind], ...board.text_styles?.[kind], ...item?.[`${kind}_style`] };
  return { align: ["left", "center", "right"].includes(style.align) ? style.align : "left",
    font_size: Math.max(8, Math.min(72, Number(style.font_size) || TEXT_DEFAULTS[kind].font_size)),
    font_family: BOARD_FONTS[style.font_family] ? style.font_family : "sans" };
}
export function boardTextCSS(board, item, kind) {
  const style = boardTextStyle(board, item, kind);
  return `text-align:${style.align};font-size:${style.font_size}px;font-family:${BOARD_FONTS[style.font_family].family}`;
}
export async function loadBoardFonts(board) {
  const families = new Set();
  if (board.column_labels?.some(label => label.trim())) families.add(boardTextStyle(board, null, "column_label").font_family);
  for (const row of board.rows) {
    families.add(boardTextStyle(board, row, "row_label").font_family);
    for (const cell of row.cells) {
      families.add(boardTextStyle(board, cell, "caption").font_family);
      if (cell.kind === "text") families.add(boardTextStyle(board, cell, "text").font_family);
    }
  }
  await Promise.all([...families].map(key => document.fonts.load(`24px ${BOARD_FONTS[key].family}`, "文字 Aa")));
}
