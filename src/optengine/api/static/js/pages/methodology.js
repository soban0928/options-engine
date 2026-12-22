// Page 5. Prose and equations are fixed text; limits and results come from the API.
import { h } from "../dom.js";
import { integer, percent, plain } from "../format.js";
import { keyValues, message, slot, table } from "../ui.js";
import { loadReport, reportTable } from "../report.js";

/** Trusted MathML written in this file, never data from the API. */
function equation(label, markup) {
  const el = h("div", { class: "equation", tabindex: "0", role: "group", "aria-label": label });
  el.innerHTML = `<math displaystyle="true">${markup}</math>`;
  return el;
}
const i = (x) => `<mi>${x}</mi>`;
const o = (x) => `<mo>${x}</mo>`;
const n = (x) => `<mn>${x}</mn>`;
const row = (...x) => `<mrow>${x.join("")}</mrow>`;
const sup = (a, b) => `<msup>${a}${row(b)}</msup>`;
const sub = (a, b) => `<msub>${a}${row(b)}</msub>`;
const frac = (a, b) => `<mfrac>${row(a)}${row(b)}</mfrac>`;
const root = (x) => `<msqrt>${x}</msqrt>`;
const text = (x) => `<mtext>${x}</mtext>`;
const gap = '<mspace width="1.6em"/>';
const fn = (name, x) => row(i(name), o("("), x, o(")"));
const yieldFactor = sup(i("e"), row(o("−"), i("q"), i("T")));
const discount = sup(i("e"), row(o("−"), i("r"), i("T")));
const dt = row(i("Δ"), i("t"));

const EQUATIONS = {
  process: ["Risk-neutral terminal price", row(sub(i("S"), i("T")), o("="), i("S"), text("&nbsp;exp"), o("("), row(o("("), i("r"), o("−"), i("q"), o("−"), frac(sup(i("σ"), n("2")), n("2")), o(")"), i("T"), o("+"), i("σ"), root(i("T")), i("Z")), o(")"), gap, i("Z"), o("~"), i("N"), o("("), n("0"), o(","), n("1"), o(")"))],
  price: ["Black–Scholes–Merton price", row(i("V"), o("="), i("φ"), o("["), i("S"), yieldFactor, fn("N", row(i("φ"), sub(i("d"), n("1")))), o("−"), i("K"), discount, fn("N", row(i("φ"), sub(i("d"), n("2")))), o("]"))],
  d: ["d1 and d2", row(sub(i("d"), n("1")), o("="), frac(row(text("ln"), o("("), i("S"), o("/"), i("K"), o(")"), o("+"), o("("), i("r"), o("−"), i("q"), o("+"), sup(i("σ"), n("2")), o("/"), n("2"), o(")"), i("T")), row(i("σ"), root(i("T")))), gap, sub(i("d"), n("2")), o("="), sub(i("d"), n("1")), o("−"), i("σ"), root(i("T")))],
  parity: ["Put–call parity", row(i("C"), o("−"), i("P"), o("="), i("S"), yieldFactor, o("−"), i("K"), discount)],
  tree: ["Tree parameters", row(i("u"), o("="), sup(i("e"), row(i("σ"), root(dt))), gap, i("d"), o("="), frac(n("1"), i("u")), gap, i("p"), o("="), frac(row(sup(i("e"), row(o("("), i("r"), o("−"), i("q"), o(")"), dt)), o("−"), i("d")), row(i("u"), o("−"), i("d"))))],
  node: ["American node value", row(i("V"), o("="), text("max"), o("{"), i("φ"), o("("), i("S"), o("−"), i("K"), o(")"), o(","), text("&nbsp;"), sup(i("e"), row(o("−"), i("r"), dt)), o("["), i("p"), sub(i("V"), text("up")), o("+"), o("("), n("1"), o("−"), i("p"), o(")"), sub(i("V"), text("down")), o("]"), o("}"))],
  valid: ["Valid step count", row(i("N"), o(">"), frac(row(sup(row(o("("), i("r"), o("−"), i("q"), o(")")), n("2")), i("T")), sup(i("σ"), n("2"))))],
  mc: ["Monte Carlo estimate and standard error", row(i("V"), o("≈"), `<mover>${i("X")}<mo>¯</mo></mover>`, gap, text("SE"), o("="), frac(i("s"), root(i("n"))), gap, text("interval"), o("="), `<mover>${i("X")}<mo>¯</mo></mover>`, o("±"), i("z"), text("&nbsp;SE"))],
  pair: ["Antithetic pair average", row(sub(i("Y"), i("i")), o("="), frac(n("1"), n("2")), o("["), fn("X", sub(i("Z"), i("i"))), o("+"), fn("X", row(o("−"), sub(i("Z"), i("i")))), o("]"))],
  forward: ["Forward from parity", row(i("F"), o("="), i("K"), o("+"), sup(i("e"), row(i("r"), i("T"))), o("("), i("C"), o("−"), i("P"), o(")"))],
  attribution: ["Greek estimate", row(text("ΔV"), o("≈"), text("Delta"), o("·"), i("dS"), o("+"), frac(n("1"), n("2")), text("Gamma"), o("·"), sup(i("dS"), n("2")), o("+"), text("Vega"), o("·"), i("dσ"), o("+"), text("Theta"), o("·"), i("dt"), o("+"), text("Rho"), o("·"), i("dr"))],
};
const show = (name) => equation(...EQUATIONS[name]);
const list = (...items) => h("ul", {}, items.map((item) => h("li", {}, item)));
const p = (...content) => h("p", {}, content);

export const methodology = {
  id: "methodology",
  nav: "Methodology",
  title: "Methodology and validation",
  lead: "What is assumed, how each number is calculated, and how it was checked.",

  show({ meta, content }) {
    const report = slot();
    const parts = sections(meta, report.el);
    content.append(h("div", { class: "doc" },
      h("nav", { class: "toc", "aria-label": "On this page" }, parts.map(([id, title]) => h("a", { href: `#${id}`, onclick: (e) => { e.preventDefault(); document.getElementById(id).scrollIntoView(); } }, title))),
      h("div", {}, parts.map(([id, title, ...body]) => h("section", { id }, h("h2", {}, title), body)))));
    report.run(loadReport, showReport);
  },
};

function sections(meta, report) {
  return [
    ["assumptions", "Model and assumptions",
      p("All three pricing methods use one model. Under risk-neutral pricing the underlying grows at the rate r minus the dividend yield q, whatever investors expect it to earn, because the option can be replicated by trading the underlying and cash."),
      show("process"),
      list("Volatility, the rate and the dividend yield are constant and known.", "Trading is continuous and free of costs, and borrowing and lending use the same rate.", "Prices do not jump, and there is no arbitrage."),
      p("Real markets break every one of these. A volatility smile is itself evidence that volatility is not constant. Because the methods share the model, their agreement checks the arithmetic and not the model.")],
    ["conventions", "Units and conventions",
      keyValues([
        ["Time", "Calendar days divided by 365"],
        ["Rates and yields", "Continuously compounded, per year; negative values are allowed"],
        ["Volatility", "Standard deviation of log returns per year"],
        ["Sign φ", "+1 for a call, −1 for a put"],
        ["Quantity", "Units of the underlying. There is no hidden contract multiplier of 100"],
        ["Theta", "Change as one calendar day passes, so usually negative"],
      ], "left")],
    ["black-scholes", "Black–Scholes–Merton",
      p("A closed formula for European options, and the benchmark for the other methods."),
      show("price"), show("d"), show("parity"),
      p("Greeks are exact derivatives of this formula. At expiry or at zero volatility the price still exists, but some Greeks are infinite or undefined, so none is reported there.")],
    ["tree", "Binomial tree",
      p("Cox, Ross and Rubinstein's tree moves the price up or down at each of N steps and works backwards from the payoffs. American options compare waiting with exercising at every node before expiry."),
      show("tree"), show("node"),
      p("The probability p lies between 0 and 1 only when there are enough steps. Otherwise the engine refuses and states the minimum. It never adjusts p, because that would price a different model."),
      show("valid"),
      p("The European error falls in proportion to 1/N and alternates between even and odd N. An American tree can exercise only at its own steps, so with few steps it can fall below the exact lower bound; the engine then warns.")],
    ["monte-carlo", "Monte Carlo",
      p("A European payoff depends only on the final price, whose distribution is known, so one exact random step to expiry is enough. The only error is statistical."),
      show("mc"),
      p("Antithetic sampling uses each random draw Z twice, as Z and −Z. The two payoffs are dependent, so the standard error is based on the pair averages. Both estimators evaluate the same number of payoffs."),
      show("pair"),
      p("When few paths pay off, or volatility over the option's life is very high, the standard error is itself unreliable. The engine warns, and it gives no interval when the sample contains no information.")],
    ["implied", "Implied volatility",
      p(`Brent's method searches from ${percent(meta.implied_volatility_search_pct[0])} to ${percent(meta.implied_volatility_search_pct[1], 0)}. A European price always rises with volatility, so there is at most one solution. In-the-money prices are first converted to the matching out-of-the-money price by parity, which avoids subtracting large, nearly equal numbers.`),
      p("The solver repeats the search at the price plus and minus its uncertainty and reports the larger move. It warns when that exceeds one volatility point, and it returns a named status when no solution exists.")],
    ["smiles", "Smiles and the SPX forward",
      p("SPX and SPXW options are European. SPX settles at the morning opening and SPXW at the afternoon close, so they are never combined. The forward is the median over matching call and put strikes near the money."),
      show("forward"),
      p("At least five pairs are needed, and 80% of them must agree within their bid–ask ranges."),
      p("SPY options are American. Their volatilities here come from a European model, ignore early exercise and tend to be too high. They are an approximation, not an American calibration.")],
    ["scenarios", "Risk scenarios",
      p("The main result is a full recalculation with the shocked inputs. The Greek estimate explains it, and the residual is what the Greeks miss."),
      show("attribution"),
      p("Scenarios are hypothetical and carry no probability. The result is not Value at Risk.")],
    ["domains", "Supported inputs",
      p("Values outside these ranges are refused. They are never adjusted silently."),
      h("div", { class: "panel" }, table([{ label: "Input" }, { label: "Minimum", numeric: true }, { label: "Maximum", numeric: true }, { label: "Unit" }],
        Object.entries(meta.limits).map(([name, l]) => [name.replaceAll("_pct", "").replaceAll("_days", "").replaceAll("_", " "), Number.isInteger(l.min) ? integer(l.min) : plain(l.min), l.max > 1e6 ? "2⁵³ − 1" : integer(l.max), l.unit]), "Supported inputs"))],
    ["validation", "Validation report", report],
    ["tests", "Tests and reproducibility",
      list("Reference prices come from 50-digit arithmetic and were confirmed by numerical integration of the payoff.",
        "Greeks are compared with finite differences of the price.",
        "American prices are compared with a finite-difference solution of the pricing equation, which is a different algorithm.",
        "The same seed, inputs and library versions give the same numbers. NumPy does not promise identical random numbers between versions.",
        "No test checks a run time, and no test depends on one random interval containing the true price."),
      p("Run every test with ", h("code", {}, "uv run pytest"), " and regenerate the report with ", h("code", {}, "uv run optengine validate"), ".")],
    ["limitations", "Known limitations",
      list("Constant volatility, a continuous dividend yield and frictionless trading are simplifications.",
        "American Greeks and American implied volatility are out of scope.",
        "American prices have no exact benchmark. The independent reference has an error of up to about 0.2 cents.",
        "Quotes taken at slightly different times shift the forward, and small shifts cannot be detected.",
        "Holidays and early closes are not modelled.",
        "Nothing here is investment advice.")],
    ["data", "Data sources",
      list("Every built-in quote is synthetic, invented for this project from a known smile.",
        "A CSV file you load is held in memory for the calculation and is not saved.",
        "No market data is included in this project, and no result here is a live market calibration."),
      p("Live data: ", meta.live_data)],
    ["credits", "AI assistance and licences",
      p("This project was developed with substantial assistance from Anthropic's Claude, through Claude Code. Claude drafted the code, tests and documents from the owner's requirements, and the owner approved the design decisions and reviewed the milestone handoffs."),
      p("Charts use Apache ECharts (Apache License 2.0). Text uses Inter and IBM Plex Mono (SIL Open Font License 1.1). Their licences are included with the files.")],
  ];
}

function showReport(el, report) {
  const checks = report.sections.flatMap((s) => s.checks);
  const passed = checks.filter((c) => c.passed).length;
  const findings = report.sections.flatMap((s) => s.findings.map((text) => h("li", {}, h("strong", {}, `${s.title}. `), text)));
  el.append(
    h("p", {}, `${passed} of ${checks.length} checks passed in the stored report of ${report.created}. Environment: ${Object.entries(report.environment).map(([k, v]) => `${k} ${v}`).join(", ")}.`),
    passed === checks.length ? "" : message("error", "Some checks failed.", "Open the marked sections below."),
    h("h3", {}, "Findings to keep in mind"), h("ul", {}, findings),
    h("h3", {}, "All experiments"),
    h("div", { class: "panel" }, report.sections.map((s) => {
      const good = s.checks.filter((c) => c.passed).length;
      const all = good === s.checks.length;
      return h("details", { class: "check" },
        h("summary", {}, s.title, h("span", { class: `tag ${s.checks.length ? (all ? "ok" : "fail") : ""}` }, s.checks.length ? `${good} of ${s.checks.length} passed` : "measured only")),
        h("div", { class: "body" }, h("p", { class: "muted" }, s.method),
          s.tables.map((t) => [h("h4", {}, t.title), reportTable(t)]),
          s.checks.length ? [h("h4", {}, "Checks"), table([{ label: "Check" }, { label: "Measured", numeric: true }, { label: "Limit", numeric: true }, { label: "Result" }],
            s.checks.map((c) => [c.name, Number(c.measured.toPrecision(4)).toString().replaceAll("-", "−"), c.limit.replaceAll("-", "−"), c.passed ? "pass" : "FAIL"]), `Checks: ${s.title}`)] : null));
    })));
}
