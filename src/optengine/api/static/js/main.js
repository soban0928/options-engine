// Page shell and hash routing.
import { get } from "./api.js";
import { disposeCharts } from "./charts.js";
import { createContract } from "./contract.js";
import { h } from "./dom.js";
import { message } from "./ui.js";
import { convergence } from "./pages/convergence.js";
import { greeks } from "./pages/greeks.js";
import { methodology } from "./pages/methodology.js";
import { pricing } from "./pages/pricing.js";
import { volatility } from "./pages/volatility.js";

const PAGES = [pricing, greeks, convergence, volatility, methodology];
const HYPOTHETICAL = "Hypothetical contract. Model output, not market data.";

async function start() {
  const root = document.getElementById("root");
  let meta;
  try {
    meta = await get("/api/meta");
  } catch (error) {
    root.append(message("error", "The dashboard could not start.", error.message));
    return;
  }
  const nav = h("nav", { class: "nav", "aria-label": "Pages" }, PAGES.map((p) => h("a", { href: `#/${p.id}` }, p.nav)));
  const title = h("h1", { tabindex: "-1" });
  const lead = h("p");
  const provenance = h("div", { class: "provenance", role: "note" });
  const bar = h("div", { class: "bar" });
  const content = h("main", { class: "content", id: "main" });
  root.append(
    h("a", { class: "skip-link", href: "#main", onclick: (e) => { e.preventDefault(); title.focus(); } }, "Skip to content"),
    h("div", { class: "app" },
      h("aside", { class: "sidebar" },
        h("div", { class: "brand" }, h("div", { class: "brand-name" }, "optengine"), h("div", { class: "brand-sub" }, "Options pricing and risk")),
        nav,
        h("div", { class: "sidebar-foot" }, h("div", {}, `Version ${meta.version}`), h("div", {}, "Runs on this computer"), h("div", {}, "No live market data"))),
      h("div", { class: "workspace" }, h("header", { class: "header" }, title, lead), provenance, bar, content)));

  const context = {
    meta,
    contract: createContract(meta),
    setProvenance(text = HYPOTHETICAL, label = "") {
      provenance.replaceChildren(...(label ? [h("strong", {}, label)] : []), text);
    },
  };

  function show() {
    const [, id, tab] = location.hash.split("/");
    const page = PAGES.find((p) => p.id === id) ?? pricing;
    disposeCharts(content);
    bar.replaceChildren();
    content.replaceChildren();
    title.textContent = page.title;
    lead.textContent = page.lead;
    document.title = `${page.title} · optengine`;
    [...nav.children].forEach((a, i) => (PAGES[i] === page ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
    nav.querySelector('[aria-current]').scrollIntoView({ block: "nearest", inline: "center" });
    context.setProvenance();
    page.show({ ...context, bar, content, tab });
    window.scrollTo(0, 0);
  }
  window.addEventListener("hashchange", show);
  show();
}

start();
