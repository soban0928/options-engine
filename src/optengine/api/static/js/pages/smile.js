import { get, post } from "../api.js";
import { axis, colour, layout, mount, tip, tooltip } from "../charts.js";
import { h } from "../dom.js";
import { fixed, integer, moment, percent, plain, price } from "../format.js";
import { choice, key, keyValues, message, numberField, panel, slot, table, warnings } from "../ui.js";

const REASONS = {
  malformed_symbol: "Contract symbol cannot be read",
  wrong_root: "Belongs to another instrument",
  non_standard: "Not a standard USD contract",
  missing_quote: "Bid, ask or strike missing",
  strike_mismatch: "Strike disagrees with the symbol",
  duplicate: "Listed more than once",
  expired: "Already expired",
  no_bid: "No bid",
  crossed: "Ask below bid",
  wide_spread: "Spread too wide",
  outside_strikes: "Outside the strike range",
};
const COLOURS = ["--c-e1", "--c-e2", "--c-e3", "--c-e4", "--c-e5", "--c-e6"];

export function smileTab({ meta, bar, content, setProvenance }) {
  const output = slot();
  const source = choice({ label: "Quotes", options: [["SPX", "Synthetic SPX and SPXW"], ["SPY", "Synthetic SPY"], ["csv", "My CSV file"]], value: "SPX", onchange: select });
  const upload = csvForm(meta, (request) => load(() => post("/api/smile/csv", request)));
  bar.append(h("div", { class: "inputs" }, source.el), upload);
  content.append(output.el);

  async function load(request) {
    const done = await output.run(request, (el, data) => {
      setProvenance(
        data.is_synthetic ? "These quotes are invented for this project. They are not market observations." : "Quotes supplied by you, not checked against any market. Volatilities are model output.",
        data.is_synthetic ? "Synthetic data." : "Your file.");
      draw(el, data, meta);
    });
    return done;
  }
  function select(value) {
    upload.hidden = value !== "csv";
    if (value !== "csv") load(() => get(`/api/smile/synthetic?instrument=${value}`));
    else {
      output.run(async () => null, (el) => el.append(message("", "Choose a CSV file.", "Use only quotes you are entitled to use. The file is read in memory and is not saved.")));
      setProvenance("No quotes loaded.", "Your file.");
    }
  }
  select("SPX");
}

function csvForm(meta, send) {
  const example = meta.synthetic_chain;
  const instrument = choice({ label: "Instrument", options: [["SPX", "SPX / SPXW"], ["SPY", "SPY"]], value: "SPX", onchange: toggleYield });
  const file = h("input", { type: "file", accept: ".csv,text/csv", id: "csv-file" });
  const spot = numberField({ name: "spot", label: "Underlying price", value: "", limit: meta.limits.spot });
  const asOf = h("input", { type: "text", class: "wide", id: "csv-as-of", autocomplete: "off", placeholder: "2027-01-04T15:00:00-05:00" });
  const rate = numberField({ name: "rate_pct", label: "Rate r", unit: "%", value: "", limit: meta.limits.rate_pct });
  const dividend = numberField({ name: "dividend_yield_pct", label: "Dividend yield q", unit: "%", value: "", limit: meta.limits.dividend_yield_pct });
  const problem = h("p", { class: "row-note stale", role: "alert" });
  const link = h("a", {}, "Download an example file");
  const form = h("form", { class: "inputs", novalidate: true, hidden: true, "aria-label": "CSV option chain", style: { "margin-top": "12px" }, onsubmit: submit },
    instrument.el,
    h("div", { class: "field span" }, h("label", { for: "csv-file" }, "Option chain (CSV)"), file),
    spot.el,
    h("div", { class: "field span" }, h("label", { for: "csv-as-of" }, "Quotes valid at (with UTC offset)"), h("div", { class: "input-wrap" }, asOf)),
    rate.el, dividend.el,
    h("div", { class: "actions" }, h("button", { class: "btn primary", type: "submit" }, "Build smiles")),
    problem,
    h("p", { class: "row-note" }, "Required columns: contractSymbol, strike, bid, ask. ", link, " (synthetic) or ",
      h("button", { type: "button", class: "btn link", onclick: fill }, "fill in its settings"), "."));
  toggleYield("SPX");

  function toggleYield(value) {
    dividend.el.hidden = value !== "SPY"; // SPX forwards come from parity, so no yield is asked for
    link.href = `/api/smile/synthetic.csv?instrument=${value}`;
  }
  function fill() {
    spot.set(example.spot[instrument.get()]);
    asOf.value = example.as_of;
    rate.set(example.rate_pct);
    dividend.set(example.dividend_yield_pct);
  }
  async function submit(event) {
    event.preventDefault();
    problem.textContent = "";
    const chosen = file.files[0];
    const values = [spot.read(), rate.read()];
    const spy = instrument.get() === "SPY";
    const dividendYield = spy ? dividend.read() : null;
    if (!chosen) problem.textContent = "Choose a CSV file.";
    else if (chosen.size > meta.csv_limits.characters) problem.textContent = `The file is larger than ${integer(meta.csv_limits.characters / 1e6)} MB.`;
    else if (!asOf.value.trim()) problem.textContent = "State when the quotes were valid, with a UTC offset.";
    if (problem.textContent || values.includes(null) || (spy && dividendYield === null)) return;
    // Only the text is sent, not the file's name or location.
    send({ instrument: instrument.get(), csv_text: await chosen.text(), spot: values[0], as_of: asOf.value.trim(), rate_pct: values[1], dividend_yield_pct: dividendYield });
  }
  return form;
}

const seriesName = (s) => `${s.root} ${s.expiry} ${s.settlement.toUpperCase()}`;

function draw(el, data, meta) {
  const failures = data.failures.map((f) => `${f.root} ${f.expiry}: ${f.reason}`);
  const uncertain = data.smiles.filter((s) => s.poorly_identified).map((s) => `${seriesName(s)}: ${s.poorly_identified} of ${s.points.length} volatilities are uncertain by more than one point given the bid–ask spread.`);
  el.append(h("div", { class: "gap-below stack" }, warnings(data.warnings),
    uncertain.length ? message("warning", "Poorly identified volatilities.", uncertain) : null,
    failures.length ? message("error", "No smile for some expiries.", failures) : null));
  const grid = h("div", { class: "grid" });
  el.append(grid);
  if (data.smiles.length) grid.append(smilePanel(data));
  grid.append(quality(data, meta), provenance(data));
  if (data.smiles.length) grid.append(forwards(data), quotes(data));
  grid.querySelector("[data-draw]")?.dispatchEvent(new Event("draw"));
}

function smilePanel(data) {
  // Colour marks the expiry and the marker shape marks settlement, so neither relies on the other.
  const expiries = [...new Set(data.smiles.map((s) => s.expiry))];
  let visible = expiries.slice(0, COLOURS.length);
  const slots = new Map(visible.map((e, i) => [e, COLOURS[i]]));
  const chart = h("div", { class: "chart tall", role: "img", "aria-label": "Implied volatility against moneyness by expiry; every point is also in the quote table" });
  chart.dataset.draw = "";
  const legendBox = h("div", { class: "legend" });
  const pick = expiries.length > 1 ? h("div", { class: "checks", style: { height: "auto", "flex-wrap": "wrap" } }, expiries.map((e) => {
    const box = h("input", { type: "checkbox", checked: visible.includes(e), onchange: () => {
      if (box.checked && visible.length >= COLOURS.length) { box.checked = false; return; }
      if (box.checked) { visible.push(e); slots.set(e, COLOURS.find((c) => ![...slots.values()].includes(c))); } else { visible = visible.filter((v) => v !== e); slots.delete(e); }
      render();
    } });
    return h("label", {}, box, e);
  })) : null;
  chart.addEventListener("draw", render);

  function render() {
    window.echarts.getInstanceByDom(chart)?.dispose();
    const shown = data.smiles.filter((s) => visible.includes(s.expiry));
    legendBox.replaceChildren(...shown.map((s) => h("span", {}, key(slots.get(s.expiry), s.settlement === "am" ? "dot" : "diamond"), `${s.root}, ${s.expiry}, ${s.settlement_label}`)));
    mount(chart, {
      grid: layout(),
      xAxis: axis("x", { name: "Moneyness: strike / forward" }),
      yAxis: axis("y", { name: "Implied volatility (% per year)" }),
      tooltip: tooltip((p) => {
        const q = p.data.point;
        return tip(p.seriesName, [["Strike", `${plain(q.strike)} ${q.kind}`], ["Implied volatility", percent(q.volatility_pct)], ["Uncertainty", q.volatility_uncertainty_points === null ? "no finite limit" : `± ${fixed(q.volatility_uncertainty_points, 2)} points`], ["Midpoint", price(q.mid)]]);
      }, { trigger: "item" }),
      series: shown.map((s) => ({
        type: "line", name: seriesName(s), color: colour(slots.get(s.expiry)),
        lineStyle: { width: 1, opacity: 0.55 },
        symbol: s.settlement === "am" ? "circle" : "diamond", symbolSize: s.settlement === "am" ? 5 : 12,
        itemStyle: s.settlement === "am" ? undefined : { color: "transparent", borderColor: colour(slots.get(s.expiry)), borderWidth: 1.5 },
        data: s.points.filter((p) => p.volatility_pct !== null).map((p) => ({ value: [p.moneyness, p.volatility_pct], point: p })),
      })),
    });
  }
  return panel("Volatility smiles", {
    sub: "Out-of-the-money quotes. Thin lines join the points and are not a fitted curve.",
    aside: data.is_synthetic ? h("span", { class: "tag warn" }, "Synthetic data") : h("span", { class: "tag" }, "Your file"),
    foot: data.exercise_style === "american" ? "European approximation of American SPY prices." : "European exercise. AM- and PM-settled series are kept apart because they expire at different times. A dot inside a diamond means the two agree closely.",
  }, h("div", { class: "tools" }, legendBox), pick, chart);
}

function quality(data, meta) {
  const f = meta.quote_filter;
  const rejected = data.quotes_total - data.quotes_usable;
  const n = (label) => ({ label, numeric: true });
  return panel("Quote quality", { width: "w7", flush: true,
    sub: `${integer(data.quotes_total)} quotes: ${integer(data.quotes_usable)} usable, ${integer(rejected)} rejected.`,
    foot: `Each rejected row counts once, under its first failure. Limits: spread up to ${fixed(f.max_relative_spread_pct, 0)}% of the midpoint; strikes from ${fixed(f.min_strike_pct_of_spot, 0)}% to ${fixed(f.max_strike_pct_of_spot, 0)}% of spot.` },
  rejected
    ? table([{ label: "Reason for rejection" }, { label: "Code" }, n("Quotes")], Object.entries(data.rejection_counts).map(([code, count]) => [REASONS[code] ?? code, h("code", {}, code), integer(count)]), "Rejected quotes by reason")
    : message("", "No quote was rejected."));
}

const provenance = (data) =>
  panel("Source and timing", { width: "w5", foot: data.quote_times ? null : "Without quote times, stale or unsynchronised quotes cannot be detected." }, keyValues([
    ["Source", data.source],
    ["Instrument", `${data.instrument}, ${data.exercise_style === "american" ? "American" : "European"} exercise`],
    ["Valued at", moment(data.as_of)],
    ["Quote times", data.quote_times ? (data.quote_times[0] === data.quote_times[1] ? moment(data.quote_times[0]) : `${moment(data.quote_times[0])} to ${moment(data.quote_times[1])}`) : "not supplied by the file"],
    ["Underlying price", fixed(data.spot, 2)],
    ["Rate used", percent(data.rate_pct)],
  ], "left"));

function forwards(data) {
  const n = (label) => ({ label, numeric: true });
  const parity = data.smiles.some((s) => s.forward_estimate);
  return panel(parity ? "Forward estimates from put–call parity" : "Forwards", { flush: true,
    sub: parity ? "Median over matching call and put strikes within 5% of spot." : "Taken from the stated rate and dividend yield, because parity is not exact for American options.",
    foot: parity ? "A pair is consistent when its bid–ask range contains the estimate. The parity rate is a diagnostic: a large gap from the rate used suggests a wrong rate or unsynchronised quotes. Small timing differences between calls and puts cannot be detected." : null },
  table([{ label: "Series" }, { label: "Settlement" }, n("Days"), n("Forward"), n("Pairs"), n("Consistent"), n("Half-width"), n("Parity rate"), n("Strikes"), n("Uncertain"), n("Unsolved")],
    data.smiles.map((s) => [`${s.root} ${s.expiry}`, s.settlement_label, fixed(s.days_to_expiry, 1), fixed(s.forward, 2),
      ...(s.forward_estimate ? [integer(s.forward_estimate.pairs), percent(s.forward_estimate.consistent_pct, 0), fixed(s.forward_estimate.uncertainty, 2), percent(s.forward_estimate.parity_rate_pct)] : ["–", "–", "–", "–"]),
      integer(s.points.length), integer(s.poorly_identified), integer(s.unsolved)]), "Forwards by series"));
}

function quotes(data) {
  const american = data.exercise_style === "american";
  const body = h("div");
  const n = (label) => ({ label, numeric: true });
  const pick = h("select", { "aria-label": "Series", onchange: render }, data.smiles.map((s, i) => h("option", { value: i }, seriesName(s))));
  function render() {
    const s = data.smiles[Number(pick.value)];
    body.replaceChildren(table([{ label: "Strike" }, { label: "Type" }, n("K / F"), n("Midpoint"), n("Half-spread"), n("Implied volatility"), n("Uncertainty, points"), american && n("Early-exercise premium"), { label: "Status" }].filter(Boolean),
      s.points.map((p) => [plain(p.strike), p.kind, fixed(p.moneyness, 4), price(p.mid), price(p.half_spread), percent(p.volatility_pct),
        p.volatility_uncertainty_points === null ? "–" : fixed(p.volatility_uncertainty_points, 3), ...(american ? [price(p.early_exercise_premium)] : []),
        p.poorly_identified ? h("span", { class: "tag warn" }, "poorly identified") : p.status.replaceAll("_", " ")]), "Quotes and implied volatilities"));
  }
  render();
  return h("div", { class: "panel w12" }, h("details", { class: "plain" }, h("summary", {}, "Show every quote used"), h("div", { class: "panel-body" }, pick), body));
}
