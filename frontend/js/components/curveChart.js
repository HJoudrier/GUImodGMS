// Rendu ECharts des courbes personnalisées : courbes 2D (ligne, escalier, aire, histogramme, nuage) et surfaces
// (carte de chaleur en 2D, surface / barres / nuage en 3D via echarts-gl chargé à la demande).

import { h } from "../dom.js";
import { buildSurfaceGrid } from "../curveModel.js";
import { formatNumber } from "../chartModel.js";
import { currentTheme } from "../theme.js";
import { LINE_DASH_TYPES, SERIES_PALETTES, readCssColor } from "./chart.js";

const GL_SCRIPT_URL = "/vendor/echarts-gl.min.js";
const MAX_AXIS_LABELS_3D = 12;
let glLoadingPromise = null;
let isGlLoaded = false;

/** Charge echarts-gl une seule fois ; rejette si le script ou WebGL est indisponible. */
export function ensureEchartsGl() {
  if (!glLoadingPromise) {
    glLoadingPromise = new Promise((resolve, reject) => {
      const canvas = document.createElement("canvas");
      if (!(canvas.getContext("webgl2") || canvas.getContext("webgl"))) return reject(new Error("WebGL n'est pas disponible dans ce navigateur."));
      const script = document.createElement("script");
      script.src = GL_SCRIPT_URL;
      script.onload = () => { isGlLoaded = true; resolve(); };
      script.onerror = () => reject(new Error("La bibliothèque 3D (echarts-gl) n'a pas pu être chargée."));
      document.head.append(script);
    });
    glLoadingPromise.catch(() => { glLoadingPromise = null; });
  }
  return glLoadingPromise;
}

const unitSuffix = (unit) => (unit ? ` ${unit}` : "");

/** Couleurs et textes du thème courant. */
function themeColors() {
  return {
    text: readCssColor("--color-text-muted"), strong: readCssColor("--color-text"), grid: readCssColor("--color-border"),
    surface: readCssColor("--color-surface-raised"), palette: SERIES_PALETTES[currentTheme()],
  };
}

/** Séries ECharts correspondant à un type de tracé de l'application. */
function echartsSeriesFor(serie, position, colors, categoryX) {
  const base = {
    name: serie.name, yAxisIndex: serie.valueAxis === "right" ? 1 : 0, color: colors.palette[position % colors.palette.length],
    emphasis: { focus: "series" },
  };
  const stackKey = `pile-${serie.valueAxis}`;
  const lineBase = { ...base, type: "line", showSymbol: serie.points.length <= 40, symbolSize: 6, connectNulls: false, lineStyle: { width: 2, type: LINE_DASH_TYPES[position % LINE_DASH_TYPES.length] } };
  switch (serie.chartType) {
    case "smooth": return { ...lineBase, smooth: true };
    case "step": return { ...lineBase, step: "end", showSymbol: false };
    case "step_start": return { ...lineBase, step: "start", showSymbol: false };
    case "step_middle": return { ...lineBase, step: "middle", showSymbol: false };
    case "area": return { ...lineBase, areaStyle: { opacity: 0.25 } };
    case "stacked_area": return { ...lineBase, areaStyle: { opacity: 0.3 }, stack: stackKey };
    case "bar": return { ...base, type: "bar", barMaxWidth: 40, itemStyle: { borderRadius: [3, 3, 0, 0] } };
    case "stacked_bar": return { ...base, type: "bar", barMaxWidth: 40, stack: stackKey };
    case "scatter": return { ...base, type: "scatter", symbolSize: 9 };
    default: return { ...lineBase, showSymbol: categoryX ? false : serie.points.length <= 40 };
  }
}

/** Option ECharts d'une courbe 2D (abscisse en catégories ou en valeurs numériques). */
function buildXyOption(evaluation) {
  const colors = themeColors();
  const [xView] = evaluation.axes;
  const categoryX = xView.kind === "category";
  const leftUnits = [...new Set(evaluation.series.filter((s) => s.valueAxis !== "right").map((s) => s.unit).filter(Boolean))];
  const rightUnits = [...new Set(evaluation.series.filter((s) => s.valueAxis === "right").map((s) => s.unit).filter(Boolean))];
  const hasRightAxis = evaluation.series.some((s) => s.valueAxis === "right");
  const valueAxis = (units, position) => ({
    type: "value", position, name: units.join(" / "), nameTextStyle: { color: colors.text, align: position === "left" ? "left" : "right" },
    axisLabel: { color: colors.text }, splitLine: { show: position === "left", lineStyle: { color: colors.grid } },
  });
  const onlyScatter = evaluation.series.every((serie) => serie.chartType === "scatter");
  const series = evaluation.series.map((serie, position) => {
    const points = categoryX
      ? xView.categories.map((category) => serie.points.find((point) => point.coords[0] === category)?.value ?? null)
      : [...serie.points].sort((a, b) => a.coords[0] - b.coords[0]).map((point) => [point.coords[0], point.value]);
    return { ...echartsSeriesFor(serie, position, colors, categoryX), data: points };
  });
  return {
    animation: false,
    color: colors.palette,
    textStyle: { fontFamily: "Fira Sans, system-ui, sans-serif" },
    grid: { left: 64, right: hasRightAxis ? 64 : 24, top: 44, bottom: 64 },
    tooltip: {
      trigger: onlyScatter ? "item" : "axis", confine: true, backgroundColor: colors.surface, borderColor: colors.grid, textStyle: { color: colors.strong },
      valueFormatter: (value) => (Array.isArray(value) ? value.map(formatNumber).join(" ; ") : formatNumber(value)),
    },
    legend: evaluation.series.length > 1 ? { type: "scroll", top: 0, textStyle: { color: colors.text } } : undefined,
    xAxis: categoryX
      ? { type: "category", data: xView.categories, name: xView.title, nameLocation: "middle", nameGap: 30, nameTextStyle: { color: colors.text }, boundaryGap: evaluation.series.some((s) => s.chartType.includes("bar")),
          axisLabel: { color: colors.text, hideOverlap: true }, axisLine: { lineStyle: { color: colors.grid } } }
      : { type: "value", scale: true, name: `${xView.title}${unitSuffix(xView.unit)}`, nameLocation: "middle", nameGap: 30, nameTextStyle: { color: colors.text },
          axisLabel: { color: colors.text }, axisLine: { lineStyle: { color: colors.grid } }, splitLine: { show: false } },
    yAxis: hasRightAxis ? [valueAxis(leftUnits, "left"), valueAxis(rightUnits, "right")] : [valueAxis(leftUnits, "left")],
    dataZoom: [{ type: "inside", xAxisIndex: 0 }, { type: "slider", xAxisIndex: 0, height: 18, bottom: 8, borderColor: colors.grid, textStyle: { color: colors.text } }],
    series,
  };
}

/** Libellés d'un axe de surface : textes tels quels (catégories) ou nombres formatés. */
const axisLabels = (view, values) => values.map((value) => (view.kind === "category" ? String(value) : formatNumber(value)));

/** Carte de chaleur : axes X et Y en catégories (les valeurs numériques sont triées et listées). */
function buildHeatmapOption(evaluation) {
  const colors = themeColors();
  const [xView, yView] = evaluation.axes;
  const { xValues, yValues, matrix } = buildSurfaceGrid(evaluation);
  const flat = matrix.flat().filter((value) => value !== null);
  const unit = evaluation.series[0]?.unit ?? "";
  const data = [];
  matrix.forEach((row, rowIndex) => row.forEach((value, columnIndex) => { if (value !== null) data.push([columnIndex, rowIndex, value]); }));
  return {
    animation: false,
    textStyle: { fontFamily: "Fira Sans, system-ui, sans-serif" },
    grid: { left: 80, right: 90, top: 24, bottom: 64 },
    tooltip: {
      confine: true, backgroundColor: colors.surface, borderColor: colors.grid, textStyle: { color: colors.strong },
      formatter: (params) => `${xView.title} : ${axisLabels(xView, xValues)[params.value[0]]}<br/>${yView.title} : ${axisLabels(yView, yValues)[params.value[1]]}<br/><b>${formatNumber(params.value[2])}${unitSuffix(unit)}</b>`,
    },
    xAxis: { type: "category", data: axisLabels(xView, xValues), name: xView.title, nameLocation: "middle", nameGap: 32, nameTextStyle: { color: colors.text }, axisLabel: { color: colors.text, hideOverlap: true }, splitArea: { show: true } },
    yAxis: { type: "category", data: axisLabels(yView, yValues), name: yView.title, nameTextStyle: { color: colors.text }, axisLabel: { color: colors.text }, splitArea: { show: true } },
    visualMap: {
      min: flat.length ? Math.min(...flat) : 0, max: flat.length ? Math.max(...flat) : 1, calculable: true, orient: "vertical", right: 0, top: "center",
      text: [unit || "max", "min"], textStyle: { color: colors.text }, inRange: { color: ["#0b3a53", "#2a9d8f", "#e9c46a", "#f4a261", "#e63946"] },
    },
    series: [{ type: "heatmap", data, emphasis: { itemStyle: { borderColor: colors.strong, borderWidth: 1 } }, progressive: 0 }],
  };
}

/** Axe 3D : positions 0..n-1 libellées par les catégories ou les nombres triés (surface / barres), valeurs réelles sinon. */
function axis3d(view, values, title, usePositions) {
  const colors = themeColors();
  const base = { name: title, nameTextStyle: { color: colors.strong }, axisLabel: { color: colors.text }, axisLine: { lineStyle: { color: colors.grid } }, splitLine: { lineStyle: { color: colors.grid } }, axisPointer: { show: true } };
  if (!usePositions) return { ...base, type: "value", scale: true };
  const labels = axisLabels(view, values);
  const interval = Math.max(1, Math.ceil((labels.length - 1) / MAX_AXIS_LABELS_3D));
  return { ...base, type: "value", min: 0, max: Math.max(1, labels.length - 1), interval, axisLabel: { color: colors.text, formatter: (value) => labels[Math.round(value)] ?? "" } };
}

/** Surface, barres ou nuage 3D (echarts-gl doit être chargé). */
function build3dOption(evaluation, chartType) {
  const colors = themeColors();
  const [xView, yView] = evaluation.axes;
  const serie = evaluation.series[0];
  const unit = serie?.unit ?? "";
  const grid = buildSurfaceGrid(evaluation);
  const usePositions = chartType !== "scatter3d";
  const labelOf = (view, values, value) => (usePositions ? axisLabels(view, values)[value] : view.kind === "category" ? value : formatNumber(value));
  const scatterAsPosition = (view, values, value) => (view.kind === "category" ? values.indexOf(value) : value);
  let data;
  if (usePositions) {
    data = [];
    grid.matrix.forEach((row, rowIndex) => row.forEach((value, columnIndex) => { data.push([columnIndex, rowIndex, value]); }));
    data = data.filter((item) => item[2] !== null || chartType === "surface3d"); // cases vides : trous dans la surface, rien pour les barres
  } else {
    data = (serie?.points ?? []).map((point) => [scatterAsPosition(xView, grid.xValues, point.coords[0]), scatterAsPosition(yView, grid.yValues, point.coords[1]), point.value]);
  }
  const values = data.map((item) => item[2]).filter((value) => value !== null && !Number.isNaN(value));
  const seriesBase = {
    data, name: serie?.name,
    tooltip: { formatter: (params) => `${xView.title} : ${labelOf(xView, grid.xValues, params.value[0])}<br/>${yView.title} : ${labelOf(yView, grid.yValues, params.value[1])}<br/><b>${formatNumber(params.value[2])}${unitSuffix(unit)}</b>` },
  };
  const typeSpecific = chartType === "surface3d"
    ? { type: "surface", dataShape: [grid.yValues.length, grid.xValues.length], shading: "color", wireframe: { show: grid.xValues.length * grid.yValues.length <= 400, lineStyle: { color: colors.grid } } }
    : chartType === "bar3d" ? { type: "bar3D", shading: "lambert", bevelSize: 0.1 }
    : { type: "scatter3D", symbolSize: 9 };
  return {
    animation: false,
    backgroundColor: "transparent",
    tooltip: { confine: true, backgroundColor: colors.surface, borderColor: colors.grid, textStyle: { color: colors.strong } },
    visualMap: {
      show: true, dimension: 2, min: values.length ? Math.min(...values) : 0, max: values.length ? Math.max(...values) : 1, calculable: true, orient: "vertical", right: 0, top: "center",
      text: [unit || "max", "min"], textStyle: { color: colors.text }, inRange: { color: ["#0b3a53", "#2a9d8f", "#e9c46a", "#f4a261", "#e63946"] },
    },
    xAxis3D: axis3d(xView, grid.xValues, `${xView.title}${unitSuffix(xView.unit)}`, usePositions),
    yAxis3D: axis3d(yView, grid.yValues, `${yView.title}${unitSuffix(yView.unit)}`, usePositions),
    zAxis3D: { type: "value", name: `${serie?.name ?? ""}${unitSuffix(unit)}`, nameTextStyle: { color: colors.strong }, axisLabel: { color: colors.text }, axisLine: { lineStyle: { color: colors.grid } }, splitLine: { lineStyle: { color: colors.grid } } },
    grid3D: {
      boxWidth: 110, boxDepth: 90, boxHeight: 70, viewControl: { projection: "perspective", alpha: 25, beta: 35, autoRotate: false },
      light: { main: { intensity: 1.1 }, ambient: { intensity: 0.5 } }, axisPointer: { show: false },
    },
    series: [{ ...seriesBase, ...typeSpecific }],
  };
}

/** Option ECharts pour une évaluation ; `null` si rien n'est à tracer. */
export function buildCurveOption(evaluation, mode, chartType) {
  if (evaluation.series.length === 0) return null;
  if (mode !== "surface") return buildXyOption(evaluation);
  if (chartType === "heatmap") return buildHeatmapOption(evaluation);
  return build3dOption(evaluation, chartType);
}

/**
 * Graphique redimensionnable d'une courbe. Renvoie { element, update({ evaluation, mode, chartType, ariaLabel }) }.
 * Les types 3D chargent echarts-gl au premier usage ; si WebGL est indisponible, `onFallback(message)` est appelé et
 * la surface est dessinée en carte de chaleur.
 */
export function createCurveChart({ height = 360, onFallback = () => {} }, scope) {
  const container = h("div", { class: "chart-box", role: "img", style: { height: `${height}px` } });
  let chart = null;
  let chartKnowsGl = false; // un graphique créé avant le chargement d'echarts-gl ne sait pas dessiner en 3D : il faut le recréer
  let current = null;
  let drawToken = 0;

  /** Crée l'instance ECharts (après echarts-gl si celui-ci est déjà chargé). */
  const createChartInstance = () => {
    chart?.dispose();
    chart = echarts.init(container, undefined, { renderer: "canvas" });
    chartKnowsGl = isGlLoaded;
    chart.resize();
  };

  const draw = async () => {
    if (!current) return;
    const token = ++drawToken;
    const { evaluation, mode, chartType } = current;
    let effectiveType = chartType;
    if (mode === "surface" && chartType !== "heatmap") {
      try { await ensureEchartsGl(); } catch (error) { effectiveType = "heatmap"; onFallback(`${error.message} Affichage en carte de chaleur.`); }
    }
    if (token !== drawToken || !chart) return;
    if (effectiveType !== "heatmap" && mode === "surface" && !chartKnowsGl) createChartInstance();
    const option = buildCurveOption(evaluation, mode, effectiveType);
    chart.clear();
    if (option) chart.setOption(option, true);
  };

  const resizeObserver = new ResizeObserver(() => {
    if (container.clientWidth === 0) return;
    if (!chart) { createChartInstance(); void draw(); }
    chart.resize();
  });
  resizeObserver.observe(container);
  const onThemeChange = () => { void draw(); };
  window.addEventListener("themechange", onThemeChange);
  scope.add(() => { resizeObserver.disconnect(); window.removeEventListener("themechange", onThemeChange); drawToken += 1; chart?.dispose(); chart = null; });

  return {
    element: container,
    update(next) {
      current = next;
      container.setAttribute("aria-label", next.ariaLabel ?? "Graphique");
      void draw();
    },
  };
}
