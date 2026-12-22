// Lookups in the stored validation report.
import { get } from "./api.js";
import { table } from "./ui.js";

let cached = null;
export const loadReport = () => (cached ??= get("/api/validation").catch((error) => { cached = null; throw error; }));

/** A table from the report, by section title and the start of its own title. */
export function find(report, sectionTitle, tableTitle) {
  const section = report.sections.find((s) => s.title === sectionTitle);
  const found = section?.tables.find((t) => t.title.startsWith(tableTitle));
  if (!found) throw new Error(`The report has no table "${tableTitle}" in "${sectionTitle}"`);
  return found;
}

/** Shows a report table with the number formatting chosen by the report itself. */
export const reportTable = (t) =>
  table(
    t.columns.map((label, i) => ({ label, numeric: t.formats[i] !== "" })),
    t.display.map((row) => row.map((cell, i) => (t.formats[i] === "" ? cell : cell.replaceAll("-", "−")))),
    t.title,
  );
