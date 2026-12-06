// Graphique ECharts (rendu Canvas) pour courbes temporelles et barres, avec zoom clavier/souris et thème.

import { useEffect, useImperativeHandle, useRef, forwardRef } from "react";
import * as echarts from "echarts/core";
import { BarChart, LineChart } from "echarts/charts";
import { DataZoomComponent, GridComponent, LegendComponent, TooltipComponent } from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import { useTheme, type ThemeName } from "../lib/theme";
import { formatNumber, type ChartModel } from "../lib/chartModel";

echarts.use([LineChart, BarChart, GridComponent, TooltipComponent, LegendComponent, DataZoomComponent, CanvasRenderer]);

// Palettes catégorielles validées pour le contraste sur fond sombre / clair.
const SERIES_PALETTES: Record<ThemeName, string[]> = {
  dark: ["#38bdf8", "#fbbf24", "#4ade80", "#c4b5fd", "#f472b6", "#2dd4bf", "#fb923c", "#cbd5e1"],
  light: ["#0369a1", "#b45309", "#15803d", "#6d28d9", "#be185d", "#0f766e", "#c2410c", "#334155"],
};
// Styles de trait alternés : on ne distingue jamais les séries par la seule teinte.
const LINE_DASH_TYPES = ["solid", "dashed", "dotted"] as const;

export interface SeriesChartHandle {
  zoomIn: () => void;
  zoomOut: () => void;
  resetZoom: () => void;
}

interface SeriesChartProps {
  model: Extract<ChartModel, { kind: "line" | "bar" }>;
  unit: string;
  stacked?: boolean;
  ariaLabel: string;
  height?: number;
}

/** Lit une variable CSS du thème courant (ex. --color-text). */
function readCssColor(variableName: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(variableName).trim();
}

/** Construit l'option ECharts correspondant au modèle de graphique et au thème. */
function buildOption(props: SeriesChartProps, theme: ThemeName): echarts.EChartsCoreOption {
  const textColor = readCssColor("--color-text-muted");
  const gridColor = readCssColor("--color-border");
  const palette = SERIES_PALETTES[theme];
  const unitSuffix = props.unit ? ` ${props.unit}` : "";
  const base = {
    animation: false,
    color: palette,
    textStyle: { fontFamily: "Fira Sans, system-ui, sans-serif" },
    grid: { left: 60, right: 20, top: 40, bottom: props.model.kind === "line" ? 64 : 36, containLabel: false },
    tooltip: {
      trigger: "axis",
      confine: true,
      backgroundColor: readCssColor("--color-surface-raised"),
      borderColor: gridColor,
      textStyle: { color: readCssColor("--color-text") },
      valueFormatter: (value: unknown) => `${formatNumber(value as number)}${unitSuffix}`,
    },
    yAxis: {
      type: "value",
      name: props.unit,
      nameTextStyle: { color: textColor, align: "left" },
      axisLabel: { color: textColor },
      splitLine: { lineStyle: { color: gridColor } },
    },
  };

  if (props.model.kind === "bar") {
    return {
      ...base,
      xAxis: { type: "category", data: props.model.categories, axisLabel: { color: textColor }, axisLine: { lineStyle: { color: gridColor } } },
      series: [{ type: "bar", data: props.model.values, itemStyle: { color: palette[0], borderRadius: [4, 4, 0, 0] }, barMaxWidth: 48 }],
    };
  }
  const { xLabels, series } = props.model;
  return {
    ...base,
    legend: series.length > 1 ? { type: "scroll", top: 0, textStyle: { color: textColor } } : undefined,
    xAxis: {
      type: "category",
      data: xLabels,
      boundaryGap: false,
      axisLabel: { color: textColor, hideOverlap: true },
      axisLine: { lineStyle: { color: gridColor } },
    },
    dataZoom: [
      { type: "inside", xAxisIndex: 0 },
      { type: "slider", xAxisIndex: 0, height: 18, bottom: 8, borderColor: gridColor, textStyle: { color: textColor } },
    ],
    series: series.map((serie, position) => ({
      name: serie.name,
      type: "line",
      data: serie.values,
      showSymbol: false,
      sampling: "lttb",
      connectNulls: false,
      stack: props.stacked ? "total" : undefined,
      areaStyle: props.stacked ? { opacity: 0.25 } : undefined,
      lineStyle: { width: 2, type: LINE_DASH_TYPES[position % LINE_DASH_TYPES.length] },
    })),
  };
}

/** Graphique redimensionnable ; expose zoom avant/arrière/réinitialisation pour une utilisation au clavier. */
export const SeriesChart = forwardRef<SeriesChartHandle, SeriesChartProps>(function SeriesChart(props, ref) {
  const { theme } = useTheme();
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);
  const zoomRangeRef = useRef({ start: 0, end: 100 });

  useEffect(() => {
    if (!containerRef.current) return;
    const chart = echarts.init(containerRef.current, undefined, { renderer: "canvas" });
    chartRef.current = chart;
    chart.on("datazoom", () => {
      const zoomOption = (chart.getOption().dataZoom as { start: number; end: number }[] | undefined)?.[0];
      if (zoomOption) zoomRangeRef.current = { start: zoomOption.start, end: zoomOption.end };
    });
    const resizeObserver = new ResizeObserver(() => chart.resize());
    resizeObserver.observe(containerRef.current);
    return () => {
      resizeObserver.disconnect();
      chart.dispose();
      chartRef.current = null;
    };
  }, []);

  useEffect(() => {
    chartRef.current?.setOption(buildOption(props, theme), true);
  }, [props.model, props.unit, props.stacked, theme]); // eslint-disable-line react-hooks/exhaustive-deps

  /** Applique une plage de zoom (en % de l'axe) et la mémorise. */
  const applyZoom = (start: number, end: number) => {
    zoomRangeRef.current = { start, end };
    chartRef.current?.dispatchAction({ type: "dataZoom", start, end });
  };

  useImperativeHandle(ref, () => ({
    zoomIn: () => {
      const { start, end } = zoomRangeRef.current;
      const quarterSpan = (end - start) / 4;
      applyZoom(start + quarterSpan, end - quarterSpan);
    },
    zoomOut: () => {
      const { start, end } = zoomRangeRef.current;
      const halfSpan = (end - start) / 2;
      applyZoom(Math.max(0, start - halfSpan), Math.min(100, end + halfSpan));
    },
    resetZoom: () => applyZoom(0, 100),
  }));

  return <div ref={containerRef} className="chart-box" role="img" aria-label={props.ariaLabel} style={{ height: props.height ?? 300 }} />;
});
