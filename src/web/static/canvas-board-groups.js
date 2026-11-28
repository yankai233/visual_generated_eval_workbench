export function toggleSelection(selection, axis, value, multiple) {
  const sameAxis = selection?.axis === axis;
  const values = new Set(sameAxis && (multiple || selection.values.has(value)) ? selection.values : []);
  if (values.has(value)) values.delete(value);
  else values.add(value);
  return values.size ? { axis, values } : null;
}

export function shiftSelection(length, indices, direction) {
  const selected = [...indices].sort((left, right) => left - right);
  if (!selected.length || !direction || selected[0] + direction < 0 || selected.at(-1) + direction >= length) return null;
  const order = Array.from({ length }, (_, index) => index);
  if (direction > 0) selected.reverse();
  for (const index of selected) {
    [order[index], order[index + direction]] = [order[index + direction], order[index]];
  }
  return { order, moved: selected.map(index => index + direction) };
}
