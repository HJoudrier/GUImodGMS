// Graphique ECharts (rendu Canvas) pour courbes temporelles et barres, avec zoom clavier/souris et thème.
// La bibliothèque ECharts est chargée globalement par index.html (vendor/echarts.min.js).

import { h } from "../dom.js";
import { formatNumber } from "../chartModel.js";
import { currentTheme } from "../theme.js";

// Palettes catégorielles validées pour le contraste sur fond sombre / clair.
export const SERIES_PALETTES = {
  dark: ["#38bdf8", "#fbbf24", "#4ade80", "#c4b5fd", "#f472b6", "#2dd4bf", "#fb923c", "#cbd5e1"],
  light: ["#0369a1", "#b45309", "#15803d", "#6d28d9", "#be185d", "#0f766e", "#c2410c", "#334155"],
};
// Styles de trait alternés : on ne distingue jamais les séries par la seule teinte.
export const LINE_DASH_TYPES = ["solid", "dashed", "dotted"];

/** Lit une variable CSS du thème courant (ex. --color-text). */
export function readCssColor(variableName) {
  return getComputedStyle(document.documentElement).getPropertyValue(variableName).trim();
}

/** Construit l'option ECharts correspondant au modèle de graphique, à l'unité et au thème courant. */
function buildOption({ model, unit, stacked }) {
  const textColor = readCssColor("--color-text-muted");
  const gridColor = readCssColor("--color-border");
  const palette = SERIES_PALETTES[currentTheme()];
  const unitSuffix = unit && unit !== "-" ? ` ${unit}` : "";
  const base = {
    animation: false,
    color: palette,
    textStyle: { fontFamily: "Fira Sans, system-ui, sans-serif" },
    grid: { left: 60, right: 20, top: 40, bottom: model.kind === "line" ? 64 : 36, containLabel: false },
    tooltip: {
      trigger: "axis",
      confine: true,
      backgroundColor: readCssColor("--color-surface-raised"),
      borderColor: gridColor,
      textStyle: { color: readCssColor("--color-text") },
      valueFormatter: (value) => `${formatNumber(value)}${unitSuffix}`,
    },
    yAxis: {
      type: "value",
      name: unit === "-" ? "" : unit,
      nameTextStyle: { color: textColor, align: "left" },
      axisLabel: { color: textColor },
      splitLine: { lineStyle: { color: gridColor } },
    },
  };

  if (model.kind === "bar") {
    return {
      ...base,
      xAxis: { type: "category", data: model.categories, axisLabel: { color: textColor }, axisLine: { lineStyle: { color: gridColor } } },
      series: [{ type: "bar", data: model.values, itemStyle: { color: palette[0], borderRadius: [4, 4, 0, 0] }, barMaxWidth: 48 }],
    };
  }
  return {
    ...base,
    legend: model.series.length > 1 ? { type: "scroll", top: 0, textStyle: { color: textColor } } : undefined,
    xAxis: {
      type: "category",
      data: model.xLabels,
      boundaryGap: false,
      axisLabel: { color: textColor, hideOverlap: true },
      axisLine: { lineStyle: { color: gridColor } },
    },
    dataZoom: [
      { type: "inside", xAxisIndex: 0 },
      { type: "slider", xAxisIndex: 0, height: 18, bottom: 8, borderColor: gridColor, textStyle: { color: textColor } },
    ],
    series: model.series.map((serie, position) => ({
      name: serie.name,
      type: "line",
      data: serie.values,
      showSymbol: false,
      sampling: "lttb",
      connectNulls: false,
      stack: stacked ? "total" : undefined,
      areaStyle: stacked ? { opacity: 0.25 } : undefined,
      lineStyle: { width: 2, type: LINE_DASH_TYPES[position % LINE_DASH_TYPES.length] },
    })),
  };
}

/**
 * Crée un graphique redimensionnable. Renvoie { element, update, zoomIn, zoomOut, resetZoom }.
 * L'instance ECharts est créée au premier affichage réel (taille non nulle) et détruite avec `scope`.
 */
export function createSeriesChart({ model, unit, stacked = false, ariaLabel, height = 300 }, scope) {
  const container = h("div", { class: "chart-box", role: "img", "aria-label": ariaLabel, style: { height: `${height}px` } });
  let chart = null;
  let current = { model, unit, stacked };
  let zoomRange = { start: 0, end: 100 };

  const draw = () => chart?.setOption(buildOption(current), true);

  const resizeObserver = new ResizeObserver(() => {
    if (container.clientWidth === 0) return;
    if (!chart) {
      chart = echarts.init(container, undefined, { renderer: "canvas" });
      chart.on("datazoom", () => {
        const zoomOption = chart.getOption().dataZoom?.[0];
        if (zoomOption) zoomRange = { start: zoomOption.start, end: zoomOption.end };
      });
      draw();
    }
    chart.resize();
  });
  resizeObserver.observe(container);
  const onThemeChange = () => draw();
  window.addEventListener("themechange", onThemeChange);
  scope.add(() => {
    resizeObserver.disconnect();
    window.removeEventListener("themechange", onThemeChange);
    chart?.dispose();
    chart = null;
  });

  /** Applique une plage de zoom (en % de l'axe) et la mémorise. */
  const applyZoom = (start, end) => {
    zoomRange = { start, end };
    chart?.dispatchAction({ type: "dataZoom", start, end });
  };

  return {
    element: container,
    /** Remplace le modèle affiché (ex. après une saisie ou le changement de l'option « Empiler »). */
    update(changes) {
      current = { ...current, ...changes };
      container.setAttribute("aria-label", changes.ariaLabel ?? container.getAttribute("aria-label"));
      draw();
    },
    zoomIn() {
      const quarterSpan = (zoomRange.end - zoomRange.start) / 4;
      applyZoom(zoomRange.start + quarterSpan, zoomRange.end - quarterSpan);
    },
    zoomOut() {
      const halfSpan = (zoomRange.end - zoomRange.start) / 2;
      applyZoom(Math.max(0, zoomRange.start - halfSpan), Math.min(100, zoomRange.end + halfSpan));
    },
    resetZoom() {
      applyZoom(0, 100);
    },
  };
}
