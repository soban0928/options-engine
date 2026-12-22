import { post } from "../api.js";
import { lines } from "../charts.js";
import { h } from "../dom.js";
import { fixed, plain, price } from "../format.js";
import { choice, legend, message, panel, slot, table } from "../ui.js";

const GREEKS = [
  ["delta", "Delta", "Change in price when spot rises"],
  ["gamma", "Gamma", "Change in Delta when spot rises"],
  ["vega", "Vega", "Change in price when volatility rises"],
  ["theta", "Theta", "Change in price as one day passes"],
  ["rho", "Rho", "Change in price when the rate rises"],
];
const VARIABLES = {
  spot: ["Spot", "Spot (currency)", "S", ""],
  volatility_pct: ["Volatility", "Volatility (% per year)", "σ", "%"],
  expiry_days: ["Time to expiry", "Time to expiry (calendar days)", "T", " days"],
};

export const greeks = {
  id: "greeks",
  nav: "Greeks",
  title: "Greeks and sensitivities",
  lead: "Analytical Greeks for European options, in the units a desk would quote.",

  show({ contract, bar, content }) {
    const values = slot();
    const curves = slot();
    let current = null;
    const variable = choice({ label: "Horizontal axis", hideLabel: true, options: Object.entries(VARIABLES).map(([k, v]) => [k, v[0]]), value: "spot", onchange: () => current && drawCurves() });
    const drawCurves = () => {
      const chosen = variable.get();
      return curves.run(() => post("/api/curve", { ...current, variable: chosen }), (el, data) => showCurves(el, data, current[chosen]));
    };
    const form = contract.form({ kind: false }, {
      async onsubmit(request) {
        current = request;
        const done = await Promise.all([values.run(() => post("/api/greeks", request), showValues), drawCurves()]);
        return done.every(Boolean);
      },
    });
    bar.append(form.el, h("p", { class: "row-note", style: { "margin-top": "8px" } }, "European exercise only. American options have no analytical Greeks, so none are shown."));
    content.append(
      h("div", { class: "gap-below" }, values.el),
      h("div", { class: "tools" }, h("h2", {}, "Sensitivity curves"), variable.el, legend([["Call", "--c-call"], ["Put", "--c-put", "dashed"]])),
      curves.el);
    form.submit();
  },
};

function showValues(el, data) {
  if (data.call.reason) el.append(h("div", { class: "gap-below" }, message("warning", "Greeks are not defined here.", `${data.call.reason}. The price is still shown.`)));
  const n = (label) => ({ label, numeric: true });
  el.append(panel("Greeks at the current inputs", { flush: true, sub: "European call and put." },
    table([{ label: "Measure" }, n("Call"), n("Put"), { label: "Reporting unit" }, n("Call, raw"), n("Put, raw"), { label: "Raw unit" }, { label: "Meaning" }], [
      ["Price", price(data.call.price), price(data.put.price), "currency", "–", "–", "–", "Black–Scholes value of one option"],
      ...GREEKS.map(([id, name, meaning]) => [
        name, fixed(data.call.greeks[id], 6), fixed(data.put.greeks[id], 6), data.units[id],
        fixed(data.call.raw[id], 4), fixed(data.put.raw[id], 4), data.raw_units[id], meaning]),
    ], "Greeks at the current inputs")));
}

function showCurves(el, data, now) {
  const [, axisName, symbol, unit] = VARIABLES[data.variable];
  if (data.unavailable.length) el.append(h("div", { class: "gap-below" }, message("", "Gaps in the curves.", `${data.unavailable.join(". ")}.`)));
  const grid = h("div", { class: "grid small-multiples" });
  el.append(grid);
  for (const [id, name] of [["price", "Price"], ...GREEKS]) {
    const chart = h("div", { class: "chart small", role: "img", "aria-label": `${name} against ${axisName}, call and put` });
    grid.append(panel(name, { width: "w4", aside: data.units[id] }, chart));
    lines(chart, {
      x: { name: axisName }, xs: data.x, y: {}, top: 18,
      marks: now >= data.x[0] && now <= data.x.at(-1) ? [{ value: now, label: `${symbol} ${plain(now)}${unit}` }] : [],
      series: [{ name: "Call", data: data.call[id], colour: "--c-call" }, { name: "Put", data: data.put[id], colour: "--c-put", dash: "dashed" }],
      tipX: (v) => `${symbol} = ${fixed(v, 2)}${unit}`, tipY: (v) => fixed(v, id === "price" ? 4 : 6),
    });
  }
}
