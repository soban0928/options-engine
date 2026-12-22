import { post } from "../api.js";
import { axis, colour, layout, lines, mount, tip, tooltip, whiskers } from "../charts.js";
import { h } from "../dom.js";
import { fixed, integer, plain, price, priceExact, signed, signedPercent } from "../format.js";
import { choice, key, keyValues, legend, message, numberField, panel, readAll, slot, table, warnings } from "../ui.js";

const METHODS = [["black_scholes", "Black–Scholes"], ["binomial", "Binomial tree"], ["monte_carlo", "Monte Carlo"]];

export const pricing = {
  id: "pricing",
  nav: "Pricing",
  title: "Pricing calculator",
  lead: "One option, every method that applies, and how far each is from the formula.",

  show({ meta, contract, bar, content }) {
    const output = slot();
    const boxes = METHODS.map(([value, label]) => {
      const input = h("input", { type: "checkbox", value, checked: true });
      return { value, input, el: h("label", {}, input, label) };
    });
    const [steps, paths, seed] = [
      ["steps", "Tree steps"], ["paths", "Monte Carlo paths"], ["seed", "Random seed"],
    ].map(([name, label]) => numberField({ name, label, value: meta.defaults[name], limit: meta.limits[name], wholeNumber: true }));
    const confidence = choice({ label: "Confidence interval", options: [[90, "90%"], [95, "95%"], [99, "99%"]], value: meta.defaults.confidence_pct, onchange: () => form.changed() });
    const note = h("p", { class: "row-note" });

    const form = contract.form({ style: true }, {
      onstyle: applyStyle,
      async onsubmit(values) {
        const settings = readAll([steps, paths, seed]);
        const methods = boxes.filter((b) => b.input.checked && !b.input.disabled).map((b) => b.value);
        if (!methods.length) { note.textContent = "Select at least one method."; return false; }
        note.textContent = styleNote(form.style());
        if (settings && settings.paths % 2) { paths.show("Enter an even number"); return false; }
        if (!settings) return false;
        const request = { ...values, ...settings, methods, confidence_pct: confidence.get() };
        return output.run(() => post("/api/price", request), (el, data) => draw(el, data, request));
      },
    });
    const styleNote = (style) => style === "american"
      ? "American exercise: only the tree applies. Black–Scholes and terminal Monte Carlo assume exercise at expiry only."
      : "";
    const wanted = new Map(boxes.map((b) => [b, true])); // the European choice, restored on return
    for (const box of boxes) box.input.addEventListener("change", () => wanted.set(box, box.input.checked));
    function applyStyle(style) {
      const american = style === "american";
      for (const box of boxes) {
        const blocked = american && box.value !== "binomial";
        box.input.disabled = blocked;
        box.el.classList.toggle("off", blocked);
        box.input.checked = !blocked && (american || wanted.get(box));
      }
      note.textContent = styleNote(style);
    }
    const settings = h("form", { class: "inputs", novalidate: true, "aria-label": "Numerical settings", onsubmit: (e) => form.submit(e), oninput: () => form.changed(), style: { "margin-top": "12px" } },
      h("fieldset", { class: "field span" }, h("legend", {}, "Methods"), h("div", { class: "checks" }, boxes.map((b) => b.el))),
      steps.el, paths.el, seed.el, confidence.el, note);
    bar.append(form.el, settings);
    content.append(output.el);
    applyStyle(form.style());
    form.submit();
  },
};

function draw(el, data, request) {
  const european = data.style === "european";
  el.append(
    h("div", { class: "gap-below" }, warnings(data.warnings), failures(data)),
    h("div", { class: "grid" },
      panel("Prices by method", {
        flush: true,
        sub: european ? "Errors are measured against the Black–Scholes formula." : "American exercise has no exact benchmark, so no error is shown.",
        foot: european
          ? "Agreement between methods checks the numerics. It does not show that the model describes a real market."
          : data.american.note,
      }, comparison(data, request)),
      profile(data), estimates(data),
      panel(european ? "Checks" : "Early exercise", { width: "w3" }, european ? checks(data) : exercise(data))));
  drawProfile(el.querySelector("#profile"), data, request);
  drawEstimates(el.querySelector("#estimates"), data);
}

function failures(data) {
  const parts = [["Black–Scholes", data.black_scholes], ["Binomial tree", data.binomial], ["Monte Carlo, plain", data.monte_carlo?.plain], ["Monte Carlo, antithetic", data.monte_carlo?.antithetic]];
  const texts = parts.filter(([, part]) => part?.reason).map(([name, part]) => `${name}: ${part.reason}.`);
  return texts.length ? message("error", "Not available.", texts) : null;
}

function comparison(data, request) {
  const rows = [];
  const add = (name, mark, work, part) => rows.push([
    h("span", {}, key(mark), name), work, priceExact(part.price), signed(part.error, 6), signedPercent(part.error_pct),
    fixed(part.standard_error, 6),
    part.ci_low === null || part.ci_low === undefined ? "–" : `${price(part.ci_low)} to ${price(part.ci_high)}`,
    part.error_in_standard_errors === null || part.error_in_standard_errors === undefined ? "–" : signed(part.error_in_standard_errors, 2),
    part.interval_contains_benchmark === true ? "yes" : part.interval_contains_benchmark === false ? "no" : "–",
  ]);
  if (data.black_scholes) add("Black–Scholes", "--c-bsm", "formula", data.black_scholes);
  if (data.binomial) add(data.style === "american" ? "Tree, American" : "Binomial tree", "--c-tree", `${integer(data.binomial.steps)} steps`, data.binomial);
  if (data.monte_carlo) {
    add("Monte Carlo, plain", "--c-mc", `${integer(data.monte_carlo.plain.paths)} paths`, data.monte_carlo.plain);
    add("Monte Carlo, antithetic", "--c-anti", `${integer(data.monte_carlo.antithetic.paths)} paths`, data.monte_carlo.antithetic);
  }
  const n = (label) => ({ label, numeric: true });
  return table([{ label: "Method" }, { label: "Work" }, n("Price"), n("Error"), n("Error, %"), n("Standard error"), n(`${request.confidence_pct}% interval`), n("Error / SE"), n("Covers exact")], rows, "Prices by method");
}

function checks(data) {
  const mc = data.monte_carlo;
  return keyValues([
    ["Lower no-arbitrage bound", price(data.bounds.lower)],
    ["Upper no-arbitrage bound", price(data.bounds.upper)],
    ["Put–call parity gap", fixed(data.parity_gap, 4)],
    mc && ["Paths paying off", mc.plain.positive_payoffs === null ? "–" : `${integer(mc.plain.positive_payoffs)} of ${integer(mc.plain.paths)}`],
    mc && ["Variance, plain / antithetic", mc.variance_ratio === null ? "–" : `${fixed(mc.variance_ratio, 2)} times`],
    mc && ["Random seed", plain(mc.seed)],
  ]);
}

function exercise(data) {
  const a = data.american;
  return keyValues([
    ["American, tree", price(data.binomial.price)],
    ["European, same tree", price(a.european_same_tree)],
    ["Early-exercise premium", price(a.early_exercise_premium)],
    ["European, Black–Scholes", price(a.european_black_scholes)],
    ["Lower no-arbitrage bound", price(data.bounds.lower)],
    ["Upper no-arbitrage bound", price(data.bounds.upper)],
  ]);
}

const profile = (data) =>
  panel("Payoff and value", { width: "w5", sub: `Value today: ${data.profile.value_method}.` },
    legend([["Value today", data.style === "american" ? "--c-tree" : "--c-bsm"], ["Payoff at expiry", "--c-theory", "dashed"]]),
    h("div", { class: "chart", id: "profile", role: "img", "aria-label": "Option payoff at expiry and value today against spot" }));

function drawProfile(el, data, request) {
  const p = data.profile;
  lines(el, {
    x: { name: "Spot (currency)" }, xs: p.spot, y: { name: "Value per option (currency)", min: 0 },
    marks: [{ value: request.spot, label: `S ${plain(request.spot)}` }, { value: request.strike, label: `K ${plain(request.strike)}` }],
    series: [
      { name: "Value today", data: p.value_today, colour: data.style === "american" ? "--c-tree" : "--c-bsm" },
      { name: "Payoff at expiry", data: p.payoff_at_expiry, colour: "--c-theory", dash: "dashed" },
    ],
    tipX: (v) => `Spot ${fixed(v, 2)}`, tipY: price,
  });
}

function estimateRows(data) {
  if (data.style === "american") {
    return [["American, tree", data.binomial.price, "--c-tree"], ["European, same tree", data.american.european_same_tree, "--c-theory"], ["European, formula", data.american.european_black_scholes, "--c-bsm"]];
  }
  const mc = data.monte_carlo;
  return [
    data.black_scholes && ["Black–Scholes", data.black_scholes.price, "--c-bsm"],
    data.binomial && ["Tree", data.binomial.price, "--c-tree"],
    mc && ["MC plain", mc.plain.price, "--c-mc", mc.plain],
    mc && ["MC antithetic", mc.antithetic.price, "--c-anti", mc.antithetic],
  ].filter(Boolean);
}

const estimates = (data) =>
  panel(data.style === "american" ? "American and European value" : "Estimates and intervals", {
    width: "w4",
    sub: data.monte_carlo ? `Whiskers: ${data.monte_carlo.confidence_pct}% confidence intervals.` : null,
  }, h("div", { class: "chart", id: "estimates", role: "img", "aria-label": "Price estimates by method, also listed in the table" }));

function drawEstimates(el, data) {
  const rows = estimateRows(data);
  const usable = rows.filter((r) => r[1] !== null);
  const intervals = rows.map((r, i) => [r, i]).filter(([r]) => r[3] && r[3].ci_low !== null && r[3].ci_low !== undefined);
  mount(el, {
    grid: layout({ top: 16 }),
    xAxis: axis("x", { name: "Price (currency)" }),
    yAxis: { ...axis("y", { type: "category", data: rows.map((r) => r[0]), inverse: true }), axisLabel: { color: colour("--text"), fontFamily: colour("--font-sans"), fontSize: 12 } },
    tooltip: tooltip((p) => {
      const row = rows[p.data.value[1]];
      return tip(row[0], [["Price", priceExact(row[1])], ...(row[3]?.ci_low != null ? [["Interval", `${price(row[3].ci_low)} to ${price(row[3].ci_high)}`]] : [])]);
    }, { trigger: "item" }),
    series: [
      {
        type: "scatter", symbolSize: 10,
        data: usable.map((r) => ({ value: [r[1], rows.indexOf(r)], itemStyle: { color: colour(r[2]) } })),
        markLine: data.benchmark === null ? undefined : { silent: true, symbol: "none", lineStyle: { color: colour("--c-bsm"), type: "dotted", width: 1 }, label: { show: false }, data: [{ xAxis: data.benchmark }] },
      },
      ...intervals.map(([r, i]) => whiskers([[i, r[3].ci_low, r[3].ci_high]], r[2], "x")),
    ],
  });
}

