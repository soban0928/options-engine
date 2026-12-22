// Display formatting only. Values arrive from the API in the unit that is shown.
const NONE = "–";
const ok = (v) => typeof v === "number" && Number.isFinite(v);
const grouped = (digits) =>
  new Intl.NumberFormat("en-GB", { minimumFractionDigits: digits, maximumFractionDigits: digits });
const minus = (text) => text.replaceAll("-", "−");

/** Fixed decimals. A value that would round to zero is shown in scientific form instead. */
export function fixed(v, digits = 4) {
  if (!ok(v)) return NONE;
  if (v !== 0 && Math.abs(v) < 0.5 * Number(`1e-${digits}`)) return minus(v.toExponential(1));
  return minus(grouped(digits).format(v));
}
export const signed = (v, digits = 4) => (ok(v) && v > 0 ? "+" : "") + fixed(v, digits);
export const percent = (v, digits = 2) => (ok(v) ? `${fixed(v, digits)}%` : NONE);
export const signedPercent = (v, digits = 3) => (ok(v) ? `${signed(v, digits)}%` : NONE);
export const integer = (v) => (ok(v) ? grouped(0).format(v) : NONE);
/** Prices: six decimals where methods are compared, four elsewhere. */
export const price = (v) => fixed(v, 4);
export const priceExact = (v) => fixed(v, 6);
/** A plain number with no fixed decimals, for echoing inputs. */
export const plain = (v) => (ok(v) ? minus(String(v)) : NONE);
/** Axis ticks. */
export const tick = (v) =>
  v !== 0 && (Math.abs(v) < 0.001 || Math.abs(v) >= 1e7) ? minus(v.toExponential(0)) : minus(new Intl.NumberFormat("en-GB", { maximumFractionDigits: 6 }).format(v));
export const moment = (iso) => (iso ? iso.replace("T", " ").replace("+00:00", " UTC").replace(/\.\d+/, "") : NONE);
