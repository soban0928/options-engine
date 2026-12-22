// The shared contract inputs. Values persist while moving between pages.
import { h } from "./dom.js";
import { choice, numberField } from "./ui.js";

const FIELDS = [
  ["spot", "Spot S", ""],
  ["strike", "Strike K", ""],
  ["expiry_days", "Expiry T", "days"],
  ["volatility_pct", "Volatility σ", "%"],
  ["rate_pct", "Rate r", "%"],
  ["dividend_yield_pct", "Dividend yield q", "%"],
];

export function createContract(meta) {
  const saved = { ...meta.defaults };

  /** Builds the form. uses: {kind, style, volatility} says which inputs the page needs. */
  function form(uses, { onsubmit, onstyle, extra = [] }) {
    const kind = choice({ label: "Type", options: [["call", "Call"], ["put", "Put"]], value: saved.kind, onchange: changed });
    const style = choice({
      label: "Exercise", options: [["european", "European"], ["american", "American"]], value: saved.style,
      onchange: (v) => { changed(); onstyle?.(v); },
    });
    const fields = FIELDS.filter(([name]) => name !== "volatility_pct" || uses.volatility !== false)
      .map(([name, label, unit]) => numberField({ name, label, unit, value: saved[name], limit: meta.limits[name] }));
    const stale = h("span", { class: "stale", role: "status" });
    const el = h("form", { class: "inputs", novalidate: true, "aria-label": "Contract and market inputs", onsubmit: submit, oninput: changed },
      uses.kind !== false && kind.el, uses.style && style.el, fields.map((f) => f.el), extra,
      h("div", { class: "actions" }, h("button", { class: "btn primary", type: "submit" }, "Calculate"), stale));

    function changed() { stale.textContent = "Inputs changed. Results are out of date."; }
    function read() {
      let valid = true;
      const values = {};
      for (const field of fields) {
        const value = field.read();
        if (value === null) valid = false;
        else values[field.name] = value;
      }
      if (!valid) return null;
      if (uses.kind !== false) values.kind = kind.get();
      if (uses.style) values.style = style.get();
      Object.assign(saved, values);
      return values;
    }
    async function submit(event) {
      event?.preventDefault();
      const values = read();
      if (!values) { stale.textContent = "Correct the marked inputs."; return; }
      if (await onsubmit(values)) stale.textContent = "";
    }
    return { el, submit, changed, style: () => (uses.style ? style.get() : "european") };
  }
  return { form };
}
