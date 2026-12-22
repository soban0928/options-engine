// Panels, tables, form fields and the loading, error and warning states.
import { ApiError } from "./api.js";
import { disposeCharts } from "./charts.js";
import { h } from "./dom.js";

export function panel(title, { sub, aside, width = "w12", flush = false, foot, id } = {}, ...body) {
  const heading = h("h2", {}, title);
  return h("section", { class: `panel ${width}`, id, "aria-label": title },
    h("div", { class: "panel-head" }, heading, sub && h("p", {}, sub), aside && h("span", { class: "aside" }, aside)),
    h("div", { class: `panel-body${flush ? " flush" : ""}` }, body),
    foot && h("div", { class: "panel-foot" }, foot));
}

/** columns: [{label, numeric, wrap}]; rows: arrays of text or nodes. The first cell is a row header. */
export function table(columns, rows, caption) {
  return h("div", { class: "table-wrap", tabindex: "0", role: "region", "aria-label": caption },
    h("table", { class: "data" },
      h("caption", { class: "visually-hidden" }, caption),
      h("thead", {}, h("tr", {}, columns.map((c) => h("th", { scope: "col", class: c.numeric ? "n" : null }, c.label)))),
      h("tbody", {}, rows.map((row) => h("tr", {}, row.map((cell, i) =>
        h(i ? "td" : "th", { scope: i ? null : "row", class: columns[i].numeric ? "n" : columns[i].wrap ? "wrap" : null }, cell)))))));
}

export const keyValues = (pairs, className = "") =>
  h("dl", { class: `kv ${className}` }, pairs.filter(Boolean).map(([name, value]) => [h("dt", {}, name), h("dd", {}, value)]));

export const key = (colour, shape = "") => h("span", { class: `key ${shape}`, style: { "--c": `var(${colour})` }, "aria-hidden": "true" });
export const legend = (items) => h("div", { class: "legend" }, items.map(([label, colour, shape]) => h("span", {}, key(colour, shape), label)));

export function message(kind, title, texts = []) {
  const list = [].concat(texts);
  return h("div", { class: `message ${kind}`, role: kind === "error" ? "alert" : "status" },
    h("strong", {}, title), list.length > 1 ? h("ul", {}, list.map((t) => h("li", {}, t))) : list[0]);
}
/** Engine warnings, word for word. */
export const warnings = (texts) => (texts.length ? message("warning", texts.length > 1 ? "Warnings" : "Warning", texts) : null);

/** A region that shows loading, error or ready. A late reply to an old request is dropped. */
export function slot() {
  const el = h("div", { class: "slot" });
  let latest = 0;
  return {
    el,
    async run(request, draw) {
      const mine = ++latest;
      el.setAttribute("aria-busy", "true");
      if (!el.childElementCount) el.append(message("", "Calculating…"));
      try {
        const data = await request();
        if (mine !== latest) return true;
        disposeCharts(el);
        el.replaceChildren();
        draw(el, data);
        return true;
      } catch (error) {
        if (mine !== latest) return true;
        if (!(error instanceof ApiError)) console.error(error);
        disposeCharts(el);
        const text = error instanceof ApiError ? error.message : "The result could not be displayed.";
        el.replaceChildren(message("error", "No result.", error.field ? `${error.field}: ${text}` : text));
        return false;
      } finally {
        if (mine === latest) el.removeAttribute("aria-busy");
      }
    },
  };
}

let nextId = 0;

/** A labelled number box that knows its limits. read() gives a number, or null and shows why. */
export function numberField({ name, label, unit, value, limit, wholeNumber = false }) {
  const id = `f${++nextId}`;
  const input = h("input", { id, name, type: "number", step: wholeNumber ? 1 : "any", min: limit?.min, max: limit?.max, value, inputmode: "decimal", autocomplete: "off", "aria-describedby": `${id}p` });
  const problem = h("span", { class: "problem", id: `${id}p`, "aria-live": "polite" });
  const el = h("div", { class: "field" }, h("label", { for: id }, label),
    h("div", { class: "input-wrap" }, input, unit && h("span", { class: "unit" }, unit)), problem);
  const show = (text) => {
    problem.textContent = text ?? "";
    el.classList.toggle("invalid", Boolean(text));
    input.setAttribute("aria-invalid", String(Boolean(text)));
  };
  input.addEventListener("input", () => show(null));
  return {
    el, name, show,
    set: (v) => { input.value = v; show(null); },
    read() {
      const number = input.value.trim() === "" ? NaN : Number(input.value);
      let text = null;
      if (!Number.isFinite(number)) text = "Enter a number";
      else if (wholeNumber && !Number.isInteger(number)) text = "Enter a whole number";
      else if (limit && (number < limit.min || number > limit.max)) text = `Allowed: ${limit.min.toLocaleString("en-GB")} to ${limit.max.toLocaleString("en-GB")}`;
      show(text);
      return text ? null : number;
    },
  };
}

/** Segmented buttons. options: [[value, label]]. */
export function choice({ label, options, value, onchange, hideLabel = false }) {
  let current = value;
  const buttons = options.map(([v, text]) => h("button", { type: "button", "aria-pressed": String(v === value), onclick: () => { set(v); onchange?.(v); } }, text));
  function set(v) {
    current = v;
    buttons.forEach((b, i) => b.setAttribute("aria-pressed", String(options[i][0] === v)));
  }
  const group = h("div", { class: "seg", role: "group", "aria-label": label }, buttons);
  return { el: hideLabel ? group : h("div", { class: "field" }, h("span", { class: "label" }, label), group), get: () => current, set };
}

/** Reads several fields. Returns null if any is invalid, after marking all of them. */
export function readAll(fields) {
  const values = Object.fromEntries(fields.map((f) => [f.name, f.read()]));
  return Object.values(values).includes(null) ? null : values;
}
