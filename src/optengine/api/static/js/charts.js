// ECharts set-up shared by every page: colours, axes, tooltips and resizing.
import { h } from "./dom.js";
import { tick } from "./format.js";

export const colour = (token) => getComputedStyle(document.documentElement).getPropertyValue(token).trim();
/** Reference lines. ECharts rounds their position to two decimals unless told otherwise. */
export const REFERENCE = { silent: true, symbol: "none", precision: 15 };
const observers = new WeakMap();

export function mount(el, option) {
  const chart = window.echarts.init(el, null, { renderer: "canvas" });
  el.dataset.chart = "";
  chart.setOption({ animation: false, ...option });
  const observer = new ResizeObserver(() => chart.resize());
  observer.observe(el);
  observers.set(el, observer);
  return chart;
}

export function disposeCharts(root) {
  for (const el of root.querySelectorAll("[data-chart]")) {
    observers.get(el)?.disconnect();
    window.echarts.getInstanceByDom(el)?.dispose();
  }
}

const font = () => ({ color: colour("--text-muted"), fontFamily: colour("--font-sans"), fontSize: 12 });

export function axis(which, { name, type = "value", min, max, format = tick, data, inverse } = {}) {
  const line = { lineStyle: { color: colour("--border-strong") } };
  const isX = which === "x";
  return {
    type, name, min, max, data, inverse,
    scale: type === "value",
    nameLocation: isX ? "middle" : "end",
    nameGap: isX ? 28 : 12,
    nameTextStyle: { ...font(), align: isX ? "center" : "left" },
    axisLine: { show: isX, ...line },
    axisTick: { show: isX, ...line },
    axisLabel: { ...font(), hideOverlap: true, formatter: type === "category" ? undefined : (v) => format(v) },
    splitLine: { show: type !== "category", lineStyle: { color: colour("--faint"), opacity: 0.35 } },
    minorTick: { show: false },
  };
}

export const layout = (extra = {}) => ({ left: 8, right: 26, top: 34, bottom: 26, containLabel: true, ...extra });

export function tooltip(format, extra = {}) {
  return {
    backgroundColor: colour("--raised"), borderColor: colour("--border-strong"), borderWidth: 1, padding: [7, 10],
    textStyle: { color: colour("--text"), fontFamily: colour("--font-sans"), fontSize: 12.5 },
    confine: true, transitionDuration: 0, formatter: format, ...extra,
  };
}

/** Tooltip body: a heading and rows of [label, value, colour]. */
export const tip = (heading, rows) =>
  h("div", { class: "tt" }, h("strong", {}, heading),
    h("table", {}, rows.map(([label, value, mark]) => h("tr", {},
      h("td", {}, mark && h("span", { class: "key", style: { "--c": mark } }), label), h("td", {}, value)))));

/** Vertical reference lines. Lines that sit close together share one label. */
export function verticals(marks, low, high) {
  const near = marks.length === 2 && Math.abs(marks[0].value - marks[1].value) < 0.12 * (high - low);
  const joined = marks.map((m) => m.label).join(", ");
  return {
    ...REFERENCE, animation: false,
    lineStyle: { color: colour("--text-muted"), type: "dotted", width: 1 },
    label: { ...font(), position: "end", distance: 4 },
    data: marks.map((m, i) => ({ xAxis: m.value, label: { show: !(near && i), formatter: near ? joined : m.label } })),
  };
}

/**
 * Lines that share their x values.
 * series: [{name, data: [y] or [[x, y]], colour (token), dash, width, symbol, line}]
 */
export function lines(el, { x, xs, y, series, marks = [], tipX = (v) => tick(v), tipY = (v) => tick(v), top }) {
  const crowded = marks.length > 0 && y.name; // keep the axis name clear of the marker labels
  const ends = xs ? [xs[0], xs.at(-1)] : [0, 1];
  return mount(el, {
    grid: layout(top ? { top } : crowded ? { top: 48 } : {}),
    xAxis: axis("x", { ...(x.type === "log" ? {} : { min: ends[0], max: ends[1] }), ...x }),
    yAxis: { ...axis("y", y), nameGap: crowded ? 26 : 12 },
    tooltip: tooltip((points) => tip(tipX(points[0].value[0]),
      points.filter((p) => p.value[1] !== null && p.value[1] !== undefined).map((p) => [p.seriesName, tipY(p.value[1], p), p.color])),
      { trigger: "axis", axisPointer: { type: "line", lineStyle: { color: colour("--text-muted"), width: 1 } } }),
    series: series.map((s, i) => ({
      type: "line", name: s.name,
      data: xs && !Array.isArray(s.data[0]) ? s.data.map((v, j) => [xs[j], v]) : s.data,
      color: colour(s.colour),
      lineStyle: { width: s.width ?? 2, type: s.dash ?? "solid", opacity: s.line === false ? 0 : 1 },
      showSymbol: Boolean(s.symbol), symbol: s.symbol ?? "circle", symbolSize: s.symbolSize ?? 7,
      itemStyle: s.hollow ? { color: colour("--panel"), borderColor: colour(s.colour), borderWidth: 2 } : undefined,
      connectNulls: false,
      markLine: i === 0 && marks.length ? verticals(marks, ...ends) : undefined,
    })),
  });
}

/** Whiskers from low to high. data: [[position, low, high]]; along: the axis they run on. */
export function whiskers(data, token, along = "y", offset = 0) {
  return {
    type: "custom", silent: true, data, z: 3, tooltip: { show: false },
    encode: along === "y" ? { x: 0, y: [1, 2] } : { y: 0, x: [1, 2] },
    renderItem(_, api) {
      const at = (value) => (along === "y" ? api.coord([api.value(0), value]) : api.coord([value, api.value(0)]));
      const [a, b] = [at(api.value(1)), at(api.value(2))];
      const cross = along === "y" ? 0 : 1; // shift and end caps are perpendicular to the whisker
      a[cross] += offset; b[cross] += offset;
      const cap = (p) => { const [m, n] = [[...p], [...p]]; m[cross] -= 4; n[cross] += 4; return [m, n]; };
      const line = ([p, q]) => ({ type: "line", shape: { x1: p[0], y1: p[1], x2: q[0], y2: q[1] }, style: { stroke: colour(token), lineWidth: 1.5 } });
      return { type: "group", children: [line([a, b]), line(cap(a)), line(cap(b))] };
    },
  };
}
