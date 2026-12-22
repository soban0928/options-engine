import { post } from "../api.js";
import { colour, lines } from "../charts.js";
import { h } from "../dom.js";
import { fixed, percent, price } from "../format.js";
import { keyValues, numberField, panel, readAll, slot, warnings } from "../ui.js";

const STATUS = {
  converged: ["Solved", "ok"],
  expired: ["Expired", "warn"],
  below_lower_bound: ["Below the lower bound", "fail"],
  at_lower_bound: ["No time value", "warn"],
  at_or_above_upper_bound: ["At or above the upper bound", "fail"],
  outside_search_range: ["Outside the search range", "warn"],
};

export function impliedTab({ contract, bar, content }) {
  const output = slot();
  const observed = numberField({ name: "observed_price", label: "Observed price", value: 10.45, limit: { min: 0, max: 1_000_000 } });
  const uncertainty = numberField({ name: "price_uncertainty", label: "Price known to ±", value: 0.005, limit: { min: 0.000001, max: 1000 } });
  const form = contract.form({ volatility: false }, {
    extra: [observed.el, uncertainty.el],
    async onsubmit(values) {
      const prices = readAll([observed, uncertainty]);
      if (!prices) return false;
      return output.run(async () => {
        const result = await post("/api/implied-volatility", { ...values, ...prices });
        const high = Math.min(Math.max(50, (result.volatility_pct ?? 0) * 1.6), 500);
        const curve = await post("/api/curve", { ...values, kind: undefined, volatility_pct: 20, variable: "volatility_pct", low: 0, high });
        return { result, curve, observed: prices.observed_price, kind: values.kind };
      }, draw);
    },
  });
  bar.append(form.el);
  content.append(output.el);
  form.submit();
}

function draw(el, { result, curve, observed, kind }) {
  const [label, tone] = STATUS[result.status];
  const chart = h("div", { class: "chart", role: "img", "aria-label": "Option price against volatility with the observed price marked" });
  const solved = result.volatility_pct !== null;
  el.append(
    h("div", { class: "gap-below" }, warnings(result.warnings)),
    h("div", { class: "grid" },
      panel("Implied volatility", { width: "w4", aside: h("span", { class: `tag ${tone}` }, label), foot: `Brent's method on the supported range ${percent(result.search_range_pct[0])} to ${percent(result.search_range_pct[1], 0)}. This is a numerical limit, not a mathematical bound. European exercise only.` },
        h("div", { class: "result", "data-testid": "implied-volatility" }, solved ? percent(result.volatility_pct, 4) : "Not available"),
        h("p", { class: "result-note" }, solved ? "per year" : result.message),
        keyValues([
          ["Uncertainty from the price", result.volatility_uncertainty_points === null ? (result.uncertainty_reason ? "no finite limit" : "–") : `± ${fixed(result.volatility_uncertainty_points, 4)} points`],
          ["Vega, per volatility point", fixed(result.vega_per_point, 6)],
          ["Repricing error", fixed(result.repricing_error, 6)],
          ["Lower no-arbitrage bound", price(result.lower_bound)],
          ["Upper no-arbitrage bound", price(result.upper_bound)],
        ]),
        result.uncertainty_reason && h("p", { class: "muted" }, result.uncertainty_reason)),
      panel("Price against volatility", { width: "w8", sub: "The solution is where the curve meets the observed price. A flat curve means the price says little about volatility." }, chart)));
  const instance = lines(chart, {
    x: { name: "Volatility (% per year)" }, xs: curve.x, y: { name: "Price (currency)" },
    marks: solved ? [{ value: result.volatility_pct, label: `σ = ${percent(result.volatility_pct)}` }] : [],
    series: [{ name: "Black–Scholes price", data: curve[kind].price, colour: "--c-bsm" }],
    tipX: (v) => `σ = ${percent(v)}`, tipY: price,
  });
  const line = instance.getOption().series[0].markLine?.data ?? [];
  instance.setOption({
    yAxis: { max: (range) => Math.max(range.max, observed) },
    series: [{ markLine: { silent: true, symbol: "none", lineStyle: { color: colour("--text-muted"), type: "dotted" }, label: { color: colour("--text-muted") },
      data: [...line, { yAxis: observed, label: { position: "insideEndTop", formatter: `Observed ${fixed(observed, 4)}` } }] } }],
  });
}
