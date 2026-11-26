export function mountEvaluationDialog({ context, api, label, escapeHtml }) {
  const $ = (selector) => document.querySelector(selector);
  const dialog = $("#evaluationDialog");
  const taskSelect = $("#evaluationTaskSelect");
  const benchmarkSelect = $("#evaluationBenchmarkSelect");
  const status = $("#evaluationStatus");
  const table = $("#evaluationTableWrap");
  const heading = $("#evaluationTableHead");
  const body = $("#evaluationTableBody");
  let tasks = [];
  let requestId = 0;

  function setOptions(select, items) {
    select.replaceChildren(...items.map(({ id, label }) => new Option(label, id)));
    select.disabled = items.length === 0;
  }

  function showStatus(message) {
    status.textContent = message;
    status.hidden = !message;
    table.hidden = true;
  }

  function format(value, metric) {
    if (value === "Infinity") return "∞";
    if (typeof value !== "number") return "—";
    return metric.id === "hist_m"
      ? `${(value * 100).toFixed(metric.digits)}%`
      : value.toFixed(metric.digits);
  }

  function scoreRanks(rows, metric) {
    const values = new Set(rows.map(row => row.scores[metric.id])
      .filter(value => Number.isFinite(value) || value === "Infinity"));
    if (values.size < 2) return new Map();
    const direction = metric.label.includes("↓") ? 1 : -1;
    const ordered = [...values].sort((a, b) => direction * (Number(a) - Number(b)));
    const ranks = new Map([[ordered[0], "best"], [ordered.at(-1), "worst"]]);
    if (ordered.length > 2) ranks.set(ordered[1], "second");
    return ranks;
  }

  async function loadResults() {
    const request = ++requestId;
    const task = taskSelect.value;
    const benchmark = benchmarkSelect.value;
    if (!benchmark) {
      showStatus(task ? "当前任务尚未配置评估指标。" : "暂无已配置评估指标的任务。");
      return;
    }
    showStatus("加载中…");
    try {
      const data = await api(`/api/comparison/evaluation/results?${new URLSearchParams({ task, benchmark })}`);
      if (request !== requestId || !dialog.open) return;
      if (!data.rows.length) {
        showStatus("这个 Benchmark 暂无已保存的评估结果。");
        return;
      }
      showStatus("");
      heading.innerHTML = `<tr><th scope="col">模型</th><th scope="col">样本数</th>${data.metrics.map(
        (metric) => `<th scope="col">${escapeHtml(metric.label)}</th>`,
      ).join("")}</tr>`;
      const ranks = data.metrics.map(metric => scoreRanks(data.rows, metric));
      const rankLabels = { best: "最佳", second: "第二名", worst: "最差" };
      body.innerHTML = data.rows.map((row) => `<tr><td>${escapeHtml(label(row.pipeline))}</td><td>${escapeHtml(row.sample_count)}</td>${
        data.metrics.map((metric, index) => {
          const value = row.scores[metric.id];
          const rank = ranks[index].get(value);
          const style = rank ? ` class="evaluation-score-${rank}" title="${rankLabels[rank]}"` : "";
          return `<td${style}>${escapeHtml(format(value, metric))}</td>`;
        }).join("")
      }</tr>`).join("");
      table.hidden = false;
    } catch (error) {
      if (request === requestId && dialog.open) showStatus(error.message);
    }
  }

  function selectBenchmark(preferred = "") {
    const benchmarks = tasks.find((task) => task.id === taskSelect.value)?.benchmarks || [];
    setOptions(benchmarkSelect, benchmarks);
    if (benchmarks.some((benchmark) => benchmark.id === preferred)) benchmarkSelect.value = preferred;
    loadResults();
  }

  $("#evaluationBtn").addEventListener("click", async () => {
    const initial = context();
    const request = ++requestId;
    setOptions(taskSelect, []);
    setOptions(benchmarkSelect, []);
    showStatus("加载中…");
    dialog.showModal();
    try {
      const data = await api("/api/comparison/evaluation/catalog");
      if (request !== requestId || !dialog.open) return;
      tasks = data.tasks;
      const source = initial.source;
      const benchmark = (initial.subset || (source?.id.startsWith("benchmark:") ? source.id : "")).replace(/^benchmark:/, "");
      const selected = tasks.find((task) => task.id === source?.id)
        || (benchmark && tasks.find((task) => task.benchmarks.some((version) => version.id === benchmark)));
      if (!selected && source) tasks = [{ id: source.id, label: source.label, benchmarks: [] }, ...tasks];
      setOptions(taskSelect, tasks);
      if (selected || source) taskSelect.value = selected?.id || source.id;
      selectBenchmark(benchmark);
    } catch (error) {
      if (request === requestId && dialog.open) showStatus(error.message);
    }
  });
  taskSelect.addEventListener("change", () => selectBenchmark());
  benchmarkSelect.addEventListener("change", loadResults);
  dialog.addEventListener("close", () => { ++requestId; });
}
