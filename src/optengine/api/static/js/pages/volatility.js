// Page 4: implied volatility, smiles and risk scenarios, one tab each.
import { h } from "../dom.js";
import { impliedTab } from "./implied.js";
import { scenarioTab } from "./scenario.js";
import { smileTab } from "./smile.js";

const TABS = [["implied", "Implied volatility", impliedTab], ["smile", "Volatility smiles", smileTab], ["scenarios", "Risk scenarios", scenarioTab]];

export const volatility = {
  id: "volatility",
  nav: "Implied vol and risk",
  title: "Implied volatility and risk scenarios",
  lead: "What volatility a price implies, and how a position responds to shocks.",

  show(context) {
    const active = TABS.find(([id]) => id === context.tab) ?? TABS[0];
    const links = h("nav", { class: "seg gap-below", "aria-label": "Sections of this page" }, TABS.map((tab) =>
      h("button", { type: "button", "aria-pressed": String(tab === active), onclick: () => { location.hash = `#/volatility/${tab[0]}`; } }, tab[1])));
    const content = h("div");
    context.content.append(links, content);
    active[2]({ ...context, content });
  },
};
