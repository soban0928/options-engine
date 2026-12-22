import { post } from "../api.js";
import { axis, colour, layout, lines, mount, tip, tooltip, whiskers } from "../charts.js";
import { h } from "../dom.js";
import { fixed, integer, priceExact, signed, tick } from "../format.js";
import { choice, legend, message, numberField, panel, slot, warnings } from "../ui.js";
import { find, loadReport, reportTable } from "../report.js";

const BENCHMARK_CONTRACT = "S = K = 100, one year, r = 5%, q = 0, σ = 20%, European call";

export const convergence = {
  id: "convergence",
  nav: "Convergence",
  title: "Model comparison and convergence",
  lead: "How fast each method approaches the exact price, and what the accuracy costs.",

  show({ meta, contract, bar, content }) {
    const tree = slot();
    const simulation = slot();
    const stored = slot();
    const seed = numberField({ name: "seed", label: "Random seed", value: meta.defaults.seed, limit: meta.limits.seed, wholeNumber: true });
    const form = contract.form({}, {
      extra: [seed.el],
      async onsubmit(values) {
        const chosen = seed.read();
        if (chosen === null) return false;
        const done = await Promise.all([
          tree.run(() => post("/api/convergence/tree", values), showTree),
          simulation.run(() => post("/api/convergence/monte-carlo", { ...values, seed: chosen }), showSimulation),
        ]);
        return done.every(Boolean);
      },
    });
    bar.append(form.el);
    content.append(
      h("div", { class: "tools" }, h("h2", {}, "Your contract"), h("span", { class: "tag" }, "Calculated now"), h("span", { class: "muted" }, "European exercise, measured against Black–Scholes.")),
      h("div", { class: "grid gap-below" }, h("div", { class: "w6" }, tree.el), h("div", { class: "w6" }, simulation.el)),
      stored.el);
    stored.run(loadReport, showStored);
    form.submit();
  },
};

function showTree(el, data) {
  const chart = h("div", { class: "chart", role: "img", "aria-label": "Binomial tree error against number of steps" });
  const guide = legend([["Even N", "--c-tree"], ["Odd N", "--c-tree", "dashed"], ["Theory: slope −1", "--c-theory", "dotted"]]);
  const view = choice({ label: "Error scale", hideLabel: true, options: [["log", "Size, log scale"], ["signed", "Signed"]], value: "log", onchange: render });
  const order = data.measured_order;
  el.append(panel("Binomial tree error", {
    foot: ["Measured order: even N ", h("strong", {}, fixed(order.even, 3)), ", odd N ", h("strong", {}, fixed(order.odd, 3)), `. Theory: ${fixed(data.theoretical_order, 0)}. The dotted line has the theoretical slope and is moved to touch the largest measured N × error.`],
  }, data.unavailable.length ? message("warning", "Small step counts are not valid.", `${data.unavailable[0]}.`) : null, h("div", { class: "tools" }, view.el, guide), chart));

  function render() {
    const log = view.get() === "log";
    window.echarts.getInstanceByDom(chart)?.dispose();
    const points = (parity) => data.points.filter((p) => p.parity === parity && p.error !== null && (!log || p.error !== 0)).map((p) => [p.steps, log ? Math.abs(p.error) : p.error]);
    const type = log ? "log" : "value";
    lines(chart, {
      x: { name: "Tree steps N (log scale)", type: "log", min: data.points[0].steps, max: data.points.at(-1).steps }, y: { name: log ? "Absolute error (currency, log scale)" : "Tree − Black–Scholes (currency)", type },
      series: [
        { name: "Even N", data: points("even"), colour: "--c-tree", symbol: "circle", symbolSize: 5 },
        { name: "Odd N", data: points("odd"), colour: "--c-tree", dash: "dashed", symbol: "circle", symbolSize: 6, hollow: true },
        ...(log && data.envelope[0] !== null ? [{ name: "Theory", data: data.points.map((p, i) => [p.steps, data.envelope[i]]), colour: "--c-theory", dash: "dotted", width: 1.5 }] : []),
      ],
      tipX: (v) => `N = ${integer(v)}`, tipY: (v) => (log ? fixed(v, 6) : signed(v, 6)),
    });
  }
  render();
}

function showSimulation(el, data) {
  const chart = h("div", { class: "chart", role: "img", "aria-label": "Monte Carlo estimates and intervals against number of paths" });
  const last = data.plain.at(-1);
  const pair = data.antithetic.at(-1);
  el.append(panel("Monte Carlo estimate", {
    foot: `One seeded run per size, so where each point falls is partly luck. At ${integer(last.paths)} paths the standard error is ${fixed(last.standard_error, 5)} plain and ${fixed(pair.standard_error, 5)} antithetic. The convergence rate is measured below over many seeds.`,
  }, warnings(data.warnings), data.unavailable.length ? message("error", "Not available.", data.unavailable) : null,
  h("div", { class: "tools" }, legend([["Plain", "--c-mc", "dot"], ["Antithetic", "--c-anti", "dot"], ["Black–Scholes", "--c-bsm"]]), h("span", { class: "muted" }, "Whiskers: 95% intervals")), chart));
  const names = data.paths.map((n) => (n >= 1000 ? `${n / 1000}k` : String(n)));
  const points = (s) => s.map((p, i) => [i, p.price]).filter((p) => p[1] !== null);
  const bars = (s) => s.map((p, i) => [i, p.ci_low, p.ci_high]).filter((p) => p[1] !== null);
  const dots = (name, s, token, shift) => ({ type: "scatter", name, data: points(s), symbolSize: 7, symbolOffset: [shift, 0], color: colour(token), z: 4 });
  mount(chart, {
    grid: layout(),
    xAxis: axis("x", { name: "Paths (payoff evaluations)", type: "category", data: names }),
    yAxis: axis("y", { name: "Price (currency)" }),
    tooltip: tooltip((all) => {
      const i = all[0].dataIndex;
      const row = (name, p, token) => [name, `${priceExact(p.price)} ± ${fixed(p.standard_error, 5)}`, colour(token)];
      return tip(`${integer(data.paths[i])} paths (± one standard error)`, [row("Plain", data.plain[i], "--c-mc"), row("Antithetic", data.antithetic[i], "--c-anti"), ["Black–Scholes", priceExact(data.benchmark), colour("--c-bsm")]]);
    }, { trigger: "axis", axisPointer: { type: "line", lineStyle: { color: colour("--text-muted") } } }),
    series: [
      { ...dots("Plain", data.plain, "--c-mc", -5), markLine: { silent: true, symbol: "none", lineStyle: { color: colour("--c-bsm"), width: 1.5, type: "solid" }, label: { show: false }, data: [{ yAxis: data.benchmark }] } },
      dots("Antithetic", data.antithetic, "--c-anti", 5),
      whiskers(bars(data.plain), "--c-mc", "y", -5),
      whiskers(bars(data.antithetic), "--c-anti", "y", 5),
    ],
  });
}

function showStored(el, report) {
  const rmse = find(report, "Monte Carlo convergence", "RMS error");
  const orders = report.sections.find((s) => s.title === "Monte Carlo convergence").checks;
  const cost = find(report, "Run time and accuracy", "Cost and accuracy");
  const contracts = find(report, "Binomial convergence", "Largest N");
  const chart = (label) => h("div", { class: "chart", role: "img", "aria-label": label });
  const [rmseChart, costChart] = [chart("Root-mean-square Monte Carlo error against paths"), chart("Error against run time for each method")];
  const method = (title) => report.sections.find((s) => s.title === title).method;
  const environment = Object.entries(report.environment).map(([k, v]) => `${k} ${v}`).join(", ");
  el.append(
    h("div", { class: "tools" }, h("h2", {}, "Validation experiments"), h("span", { class: "tag" }, `Stored report, ${report.created}`), h("span", { class: "muted" }, "Not recalculated here. Regenerate with optengine validate.")),
    h("div", { class: "grid" },
      panel("Monte Carlo error over many seeds", { width: "w6", foot: `${method("Monte Carlo convergence")} Measured order: plain ${fixed(orders[0].measured, 3)}, antithetic ${fixed(orders[1].measured, 3)}. Theory: −0.5. B1 is ${BENCHMARK_CONTRACT}.` },
        h("div", { class: "tools" }, legend([["Plain", "--c-mc"], ["Antithetic", "--c-anti"], ["Theory: slope −½", "--c-theory", "dotted"]])), rmseChart),
      panel("Accuracy against run time", { width: "w6", sub: "Nearer the bottom left is better.", foot: `Black–Scholes takes ${fixed(cost.rows[0][2], 4)} ms with an error below 1e−12, too small for this scale. Monte Carlo points show the standard error. Times depend on the machine: ${environment}.` },
        h("div", { class: "tools" }, legend([["Tree", "--c-tree"], ["Monte Carlo, plain", "--c-mc"], ["Monte Carlo, antithetic", "--c-anti"]])), costChart),
      panel("Interval coverage", { width: "w6", flush: true, sub: "How often an interval contains the exact price.", foot: method("Confidence interval coverage") }, reportTable(find(report, "Confidence interval coverage", "Coverage"))),
      panel("Plain against antithetic", { width: "w6", flush: true, sub: "A ratio of 1 means no gain.", foot: method("Antithetic variance reduction") }, reportTable(find(report, "Antithetic variance reduction", "By strike"))),
      panel("American prices against an independent method", { flush: true, sub: "Tree compared with a finite-difference solution of the pricing equation.", foot: method("American prices against an independent method") }, reportTable(find(report, "American prices against an independent method", "Prices"))),
      panel("Run times", { width: "w7", flush: true, sub: method("Run time and accuracy") }, reportTable(find(report, "Run time and accuracy", "Run times"))),
      panel("Largest tree error by contract", { width: "w5", flush: true, sub: "N × absolute error over the tested step counts.", foot: "A bounded N × error is what first-order convergence means." }, reportTable(contracts))));

  lines(rmseChart, {
    x: { name: "Paths (log scale)", type: "log", min: rmse.rows[0][0], max: rmse.rows.at(-1)[0] }, y: { name: "RMS error (currency, log scale)", type: "log" },
    series: [
      { name: "Plain", data: rmse.rows.map((r) => [r[0], r[1]]), colour: "--c-mc", symbol: "circle" },
      { name: "Antithetic", data: rmse.rows.map((r) => [r[0], r[2]]), colour: "--c-anti", symbol: "circle" },
      { name: "Theory", data: rmse.rows.map((r, i) => [r[0], rmse.guide[i]]), colour: "--c-theory", dash: "dotted", width: 1.5 },
    ],
    tipX: (v) => `${integer(v)} paths`, tipY: (v) => fixed(v, 4),
  });
  const group = (method, name, token) => ({
    type: "line", name, color: colour(token), symbol: "circle", symbolSize: 8, lineStyle: { width: 1.5 },
    data: cost.rows.filter((r) => r[0] === method).map((r) => ({ value: [r[2], r[3]], size: r[1] })),
  });
  mount(costChart, {
    grid: layout(),
    xAxis: axis("x", { name: "Median run time (ms, log scale)", type: "log" }),
    yAxis: axis("y", { name: "Error (currency, log scale)", type: "log", format: tick }),
    tooltip: tooltip((p) => tip(`${p.seriesName}, ${p.data.size}`, [["Run time", `${fixed(p.value[0], 3)} ms`], ["Error", fixed(p.value[1], 6)]]), { trigger: "item" }),
    series: [group("Tree", "Tree", "--c-tree"), group("Monte Carlo", "Monte Carlo, plain", "--c-mc"), group("Antithetic", "Monte Carlo, antithetic", "--c-anti")],
  });
}
