// Affichage d'une courbe personnalisée : charge les valeurs nécessaires, évalue la courbe, trace le graphique et
// propose le tableau de lecture. Utilisé par la page d'un composant et par l'aperçu du dialogue d'édition.

import { api, ApiError } from "../api.js";
import { formatNumber } from "../chartModel.js";
import { CATEGORY_ONLY_TYPES, SURFACE_CHART_TYPES, XY_CHART_TYPES, axesOf, buildCurveContext, buildCurveTable, evaluateCurveForRuns } from "../curveModel.js";
import { h, setChildren } from "../dom.js";
import { icon } from "../icons.js";
import { state } from "../state.js";
import { createCurveChart } from "./curveChart.js";
import { errorBanner, infoBanner, loadingIndicator, selectElement } from "./ui.js";
import { createPagedTable } from "./valuesChart.js";

/** Types de tracé proposés pour une courbe (pas d'histogramme sur un axe numérique). */
export function chartTypesFor(curve) {
  if (curve.mode === "surface") return SURFACE_CHART_TYPES;
  const hasNumericAxis = axesOf(curve).some((axis) => axis.source_kind !== "set");
  return XY_CHART_TYPES.filter((type) => !(hasNumericAxis && CATEGORY_ONLY_TYPES.includes(type.id)));
}

/** Formate une abscisse du tableau : nombres à la française, textes tels quels. */
const formatCoordinate = (value) => (typeof value === "number" ? formatNumber(value) : String(value));

/**
 * Crée la vue d'une courbe. Options : { curve, runId, runs, deltaAgainstFirst, onChartTypeChange (facultatif : affiche le
 * sélecteur de type), height }. `runs` ([{ run_id, label }]) superpose plusieurs calculs pour les séries « sortie » ;
 * `deltaAgainstFirst` trace alors l'écart avec le premier. Sans `runs`, `runId` désigne l'unique calcul affiché.
 * Renvoie { element, update(curve) }.
 */
export function createCurveView({ curve: initialCurve, runId, runs: requestedRuns, deltaAgainstFirst = false, onChartTypeChange, height = 360 }, scope) {
  let curve = initialCurve;
  const allRuns = requestedRuns?.length ? requestedRuns : [{ run_id: runId ?? null, label: "" }];
  /** Calculs réellement tracés : une surface ne trace qu'un calcul. */
  const activeRuns = () => (curve.mode === "surface" ? allRuns.slice(0, 1) : allRuns);
  let refreshToken = 0;
  const valuesCache = new Map(); // « calcul:kind:name » -> promesse des valeurs (ou null si indisponibles)
  const cacheKey = (forRunId, kind, name) => `${kind === "output" ? forRunId : ""}:${kind}:${name}`;

  const messages = h("div", { class: "stack" });
  const toolbar = h("div", { class: "chart-toolbar" });
  const tableHolder = h("div", null);
  const root = h("div", { class: "stack" }, messages, toolbar, h("div", null), tableHolder);
  const chartSlot = root.children[2];
  const chart = createCurveChart({ height, onFallback: (message) => messages.append(infoBanner(message, "warning")) }, scope);
  chartSlot.append(chart.element);

  let isTableVisible = false;
  let tableButton = null;

  /** Valeurs d'une grandeur : paramètre = valeurs saisies ; sortie = valeurs du calcul choisi (null si absente). */
  const fetchEntries = (forRunId, kind, name) => {
    const key = cacheKey(forRunId, kind, name);
    if (!valuesCache.has(key)) {
      const request = kind === "parameter"
        ? api.getParameterValues(name).then((data) => data.entries)
        : forRunId ? api.getRunOutputValues(forRunId, name).then((data) => data.entries) : Promise.resolve(null);
      valuesCache.set(key, request.catch((error) => {
        if (error instanceof ApiError && error.statusCode === 404) return null;
        throw error;
      }));
    }
    return valuesCache.get(key);
  };

  /** Grandeurs dont les valeurs sont nécessaires (séries et axes « grandeur »). */
  const requiredQuantities = () => [
    ...curve.series.map((series) => [series.quantity_kind, series.quantity_name]),
    ...axesOf(curve).filter((axis) => axis.source_kind !== "set").map((axis) => [axis.source_kind, axis.source_name]),
  ];

  const renderToolbar = () => {
    const typeSelect = onChartTypeChange
      ? selectElement({
          id: `curve-type-${curve.curve_id}`, ariaLabel: "Type de tracé", className: "select compact",
          options: chartTypesFor(curve).map((type) => ({ value: type.id, label: type.label })), value: curve.chart_type,
          onChange: (value) => onChartTypeChange(value),
        })
      : null;
    tableButton = h("button", { type: "button", class: "button small ghost", "aria-expanded": String(isTableVisible) },
      icon("table", 14), isTableVisible ? " Masquer le tableau" : " Afficher le tableau");
    tableButton.addEventListener("click", () => { isTableVisible = !isTableVisible; void refresh(); });
    setChildren(toolbar, typeSelect ? h("label", { class: "inline-field" }, h("span", { class: "muted" }, "Tracé "), typeSelect) : null, h("span", { class: "spacer" }), tableButton);
  };

  async function refresh() {
    const token = ++refreshToken;
    renderToolbar();
    if (token === 1) messages.replaceChildren(loadingIndicator());
    const context = buildCurveContext(state.study);
    let valuesByKey;
    try {
      const runs = activeRuns();
      const wanted = [...new Map(requiredQuantities().flatMap(([kind, name]) =>
        (kind === "output" ? runs : [runs[0]]).map((run) => [cacheKey(run.run_id, kind, name), [run.run_id, kind, name]]))).values()]
        .filter(([, kind, name]) => (kind === "parameter" ? context.parametersByName : context.outputsByName).has(name));
      valuesByKey = new Map(await Promise.all(wanted.map(async ([forRunId, kind, name]) => [cacheKey(forRunId, kind, name), await fetchEntries(forRunId, kind, name)])));
    } catch (error) {
      if (token === refreshToken) setChildren(messages, errorBanner(error.message));
      return;
    }
    if (token !== refreshToken) return;
    const evaluation = evaluateCurveForRuns(curve, context, activeRuns(), (forRunId, kind, name) => valuesByKey.get(cacheKey(forRunId, kind, name)) ?? null, { deltaAgainstFirst });
    setChildren(messages,
      evaluation.errors.map((message) => errorBanner(message)),
      evaluation.warnings.length > 0 ? h("ul", { class: "muted", style: { margin: 0, paddingLeft: "1.2rem" } }, evaluation.warnings.map((message) => h("li", null, message))) : null,
    );
    chart.element.hidden = evaluation.series.length === 0;
    chart.update({
      evaluation, mode: curve.mode, chartType: curve.chart_type,
      ariaLabel: `${curve.label || "Courbe"} : ${evaluation.series.length} série(s) tracée(s)`,
    });
    setChildren(tableHolder, isTableVisible && evaluation.series.length > 0 ? createPagedTable(buildCurveTable(evaluation, formatCoordinate)).element : null);
  }
  void refresh();

  return {
    element: root,
    /** Remplace la définition affichée (type changé, aperçu en direct, modification enregistrée). */
    update(nextCurve) {
      curve = nextCurve;
      void refresh();
    },
  };
}
