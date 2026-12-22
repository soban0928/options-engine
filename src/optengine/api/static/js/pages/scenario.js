import { post } from "../api.js";
import { axis, colour, layout, mount, tip, tooltip } from "../charts.js";
import { h } from "../dom.js";
import { integer, plain, price, signed } from "../format.js";
import { choice, keyValues, message, numberField, panel, readAll, slot, warnings } from "../ui.js";

const TERMS = [["delta", "Delta"], ["gamma", "Gamma"], ["vega", "Vega"], ["theta", "Theta"], ["rho", "Rho"], ["residual", "Residual"]];
const RANGES = {
  small: { spots: [-5, -4, -3, -2, -1, 0, 1, 2, 3, 4, 5], points: [-3, -2, -1, 0, 1, 2, 3] },
  medium: { spots: [-20, -15, -10, -5, 0, 5, 10, 15, 20], points: [-10, -5, 0, 5, 10, 15, 20] },
  large: { spots: [-50, -40, -30, -20, -10, 0, 10, 20, 30, 40, 50], points: [-15, 0, 10, 20, 30, 40, 60] },
};

export function scenarioTab({ meta, contract, bar, content }) {
  const output = slot();
  const box = (name, label, unit, value, min, max, wholeNumber) => numberField({ name, label, unit, value, limit: { min, max }, wholeNumber });
  const quantity = numberField({ name: "quantity", label: "Quantity (− is short)", value: 1, limit: meta.limits.quantity, wholeNumber: true });
  const shocks = [
    box("spot_change_pct", "Spot change", "%", -10, -99, 500),
    box("volatility_change_points", "Volatility change", "points", 10, -500, 500),
    box("rate_change_points", "Rate change", "points", 0, -50, 50),
    box("days_elapsed", "Time elapsed", "days", 5, 0, meta.limits.expiry_days.max),
  ];
  const range = choice({ label: "Grid range", options: [["small", "±5%"], ["medium", "±20%"], ["large", "±50%"]], value: "medium", onchange: () => form.changed() });
  const form = contract.form({ style: true }, {
    async onsubmit(values) {
      const settings = readAll([quantity, ...shocks]);
      if (!settings) return false;
      const grid = RANGES[range.get()];
      const request = { ...values, ...settings, grid_spot_changes_pct: grid.spots, grid_volatility_changes_points: grid.points };
      return output.run(() => post("/api/scenarios", request), (el, data) => draw(el, data, request));
    },
  });
  bar.append(form.el, h("form", { class: "inputs", novalidate: true, "aria-label": "Position and shocks", style: { "margin-top": "12px" }, onsubmit: (e) => form.submit(e), oninput: () => form.changed() }, quantity.el, shocks.map((s) => s.el), range.el));
  content.append(output.el);
  form.submit();
}

function draw(el, data, request) {
  el.append(h("div", { class: "gap-below" }, warnings(data.warnings)));
  const chart = h("div", { class: "chart", role: "img", "aria-label": "Profit or loss explained by each Greek, also listed beside the chart" });
  const parts = data.attribution;
  const side = data.quantity > 0 ? "Long" : "Short";
  const shock = `Spot ${signed(request.spot_change_pct, 1)}%, volatility ${signed(request.volatility_change_points, 1)} points, rate ${signed(request.rate_change_points, 2)} points, ${plain(request.days_elapsed)} days elapsed.`;
  el.append(h("div", { class: "grid" },
    panel("Scenario result", { width: "w4", sub: `${side} ${integer(Math.abs(data.quantity))}, ${data.style === "american" ? "American" : "European"} exercise.`, foot: `${shock} No probability is attached, so this is not Value at Risk.` },
      h("div", { class: "result", "data-testid": "profit-and-loss" }, signed(data.profit_and_loss, 4)),
      h("p", { class: "result-note" }, `Profit or loss by full repricing (${data.valuation}), currency`),
      keyValues([
        ["Value before", price(data.base_value)],
        ["Value after", price(data.shocked_value)],
        parts && ["Greek estimate", signed(parts.estimate, 4)],
        parts && ["Residual", signed(parts.residual, 4)],
      ])),
    panel("What explains it", { width: "w8", sub: "Currency. Greeks before the shock, second order in spot only." },
      parts ? chart : message("", "No attribution.", "The Greeks needed for it are not available for this position. Full repricing still applies.")),
    heatmap(data)));
  if (!parts) return;
  mount(chart, {
    grid: layout({ top: 12 }),
    // Padding leaves room for the value labels on both sides of the bars.
    xAxis: { ...axis("x", { min: (r) => Math.min(r.min, 0) - 0.3 * (r.max - r.min), max: (r) => Math.max(r.max, 0) + 0.3 * (r.max - r.min) }),
      axisLabel: { show: false }, axisTick: { show: false }, axisLine: { show: false }, splitLine: { show: false } },
    yAxis: { ...axis("y", { type: "category", data: TERMS.map((t) => t[1]), inverse: true }), axisLabel: { color: colour("--text"), fontFamily: colour("--font-sans"), fontSize: 12 } },
    tooltip: tooltip((p) => tip(p.name, [["Contribution", signed(p.value, 6)]]), { trigger: "item" }),
    series: [{
      type: "bar", barWidth: 16,
      markLine: { silent: true, symbol: "none", label: { show: false }, lineStyle: { color: colour("--border-strong"), type: "solid" }, data: [{ xAxis: 0 }] },
      data: TERMS.map(([id]) => ({ value: parts[id], itemStyle: { color: id === "residual" ? colour("--c-theory") : colour(parts[id] < 0 ? "--c-loss" : "--c-gain") },
        label: { show: true, position: parts[id] < 0 ? "left" : "right", formatter: signed(parts[id], 4), color: colour("--text"), fontFamily: colour("--font-sans"), fontSize: 12 } })),
    }],
  });
}

function heatmap(data) {
  const grid = data.grid;
  const views = [["full_repricing", "Full repricing"], ["greek_estimate", "Greek estimate"], ["residual", "Residual"]];
  const holder = h("div", { class: "table-wrap", tabindex: "0", role: "region", "aria-label": "Profit or loss by spot and volatility change" });
  const view = choice({ label: "Values shown", hideLabel: true, options: data.attribution ? views : views.slice(0, 1), value: "full_repricing", onchange: render });
  // One scale for all three views, so their colours can be compared.
  const largest = Math.max(...grid.full_repricing.flat().map((v) => Math.abs(v ?? 0)), 1e-300);
  const shade = (v) => `color-mix(in srgb, var(${v < 0 ? "--c-loss" : "--c-gain"}) ${Math.round(Math.min(Math.abs(v) / largest, 1) * 62)}%, var(--raised))`;
  const digits = largest >= 1000 ? 0 : largest >= 10 ? 2 : 3;

  function render() {
    const rows = grid[view.get()];
    holder.replaceChildren(h("table", { class: "heat" },
      h("caption", { class: "visually-hidden" }, "Profit or loss by spot change (columns) and volatility change (rows)"),
      h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Volatility \\ Spot"), grid.spot_changes_pct.map((s) => h("th", { scope: "col" }, `${signed(s, 0)}%`)))),
      h("tbody", {}, rows.map((row, i) => h("tr", {}, h("th", { scope: "row" }, `${signed(grid.volatility_changes_points[i], 0)} pts`),
        row.map((v, j) => (v === null ? h("td", { class: "none" }, "n/a")
          : h("td", { class: grid.spot_changes_pct[j] === 0 && grid.volatility_changes_points[i] === 0 ? "origin" : null, style: { background: shade(v) } }, signed(v, digits)))))))));
  }
  render();
  return panel("Spot and volatility grid", {
    sub: "Profit or loss in currency. Every cell also includes the rate change and time elapsed above.",
    foot: ["Blue is a gain and red a loss, on one scale for all views. The outlined cell has no spot or volatility change.", grid.unavailable.length ? ` Cells marked n/a: ${grid.unavailable.join("; ")}.` : ""],
  }, h("div", { class: "tools" }, view.el), holder);
}
