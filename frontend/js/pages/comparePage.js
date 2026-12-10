// Comparaison de calculs : indicateurs côte à côte avec écarts, sorties superposées (ou en écart), valeurs d'entrée qui diffèrent.

import { api, ApiError } from "../api.js";
import { formatNumber } from "../chartModel.js";
import { buildCurveContext, buildOutputComparisonCurve, defaultComparisonChoices, comparisonAxisPosition, isComparableAsCurve } from "../curveModel.js";
import { Scope, h, setChildren } from "../dom.js";
import { icon } from "../icons.js";
import { createCurveView } from "../components/curveView.js";
import { pageHeader } from "../components/layout.js";
import { openRunPickerDialog } from "../components/runPicker.js";
import { buildDifferencesTable } from "../components/scenarioWidgets.js";
import { formatDateTime } from "../components/runWidgets.js";
import { emptyState, errorBanner, infoBanner, loadingIndicator, selectElement } from "../components/ui.js";
import { navigate } from "../router.js";
import { state } from "../state.js";

const INITIALLY_OPEN_CURVES = 3;
const MAX_COMPARED_RUNS = 6;

/** Valeur unique d'une sortie sans dimension pour un calcul (null si absente). */
async function fetchScalarOutput(runId, outputName) {
  try {
    const data = await api.getRunOutputValues(runId, outputName);
    return data.entries[0]?.value ?? null;
  } catch (error) {
    if (error instanceof ApiError && error.statusCode === 404) return null;
    throw error;
  }
}

/** Écart d'une valeur avec la référence : « +12,5 (+8,3 %) » ; vide pour la référence elle-même ou si une valeur manque. */
function describeDelta(value, reference) {
  if (value === null || reference === null) return "";
  const difference = value - reference;
  if (difference === 0) return "identique";
  const sign = difference > 0 ? "+" : "−";
  const percent = reference !== 0 ? ` (${sign}${formatNumber(Math.abs(difference / reference) * 100)} %)` : "";
  return `${sign}${formatNumber(Math.abs(difference))}${percent}`;
}

/** Tableau des indicateurs (sorties sans dimension) : une colonne par calcul, écart avec le premier sous chaque valeur. */
async function buildIndicatorsTable(outputs, runs) {
  const rows = await Promise.all(outputs.map(async (output) => ({
    output, values: await Promise.all(runs.map((run) => fetchScalarOutput(run.run_id, output.name))),
  })));
  const present = rows.filter((row) => row.values.some((value) => value !== null));
  if (present.length === 0) return null;
  return h("div", { class: "table-wrap unbounded" }, h("table", { class: "data-table" },
    h("thead", null, h("tr", null, h("th", { scope: "col" }, "Indicateur"), runs.map((run, position) => h("th", { scope: "col", class: "number" }, run.label, position === 0 ? h("span", { class: "muted" }, " (référence)") : null)))),
    h("tbody", null, present.map(({ output, values }) => h("tr", null,
      h("th", { scope: "row" }, output.label, output.unit && output.unit !== "-" ? h("span", { class: "muted" }, ` (${output.unit})`) : null),
      values.map((value, position) => h("td", { class: "number" },
        h("div", null, value === null ? "—" : formatNumber(value)),
        position > 0 ? h("div", { class: "muted", style: { fontSize: "0.8rem" } }, describeDelta(value, values[0])) : null)))))));
}

/** Valeur d'un sélecteur de traitement d'une dimension → choix de dimension (somme, moyenne ou élément fixé). */
const choiceFromControl = (value) => (value.startsWith("el:") ? { mode: "element", element: value.slice(3) } : { mode: value, element: null });

/** Carte d'une sortie à dimensions : réglage des dimensions, mode « écart », graphique des calculs superposés. */
function createOutputComparisonCard(output, runs, context, scope, openAtStart) {
  const choices = defaultComparisonChoices(output, context);
  const axisPosition = comparisonAxisPosition(output, context);
  let chartType = "line";
  let showDelta = false;
  let expanded = openAtStart;
  let viewScope = null;
  let view = null;
  const buildCurve = () => buildOutputComparisonCurve(output, context, choices, chartType);
  const chartHolder = h("div", null);
  const body = h("div", { class: "stack" });

  const mountView = () => {
    viewScope?.disposeAll();
    viewScope = scope.child();
    view = createCurveView({
      curve: buildCurve(), runs, deltaAgainstFirst: showDelta, height: 320,
      onChartTypeChange: (type) => { chartType = type; view.update(buildCurve()); },
    }, viewScope);
    chartHolder.replaceChildren(view.element);
  };
  scope.add(() => viewScope?.disposeAll());

  const dimensionControls = output.dimension_set_names.map((setName, position) => {
    if (position === axisPosition) return null;
    const set = context.setsByName.get(setName);
    const select = selectElement({
      id: `cmp-${output.name}-${position}`, ariaLabel: `Dimension ${setName} de ${output.label}`,
      options: [{ value: "sum", label: "Somme" }, { value: "mean", label: "Moyenne" }, ...(set?.elements ?? []).map((element) => ({ value: `el:${element}`, label: element }))],
      value: "sum", onChange: (value) => { choices[position] = choiceFromControl(value); view?.update(buildCurve()); },
    });
    return h("label", { class: "inline-field" }, h("span", { class: "muted" }, `${set?.label ?? setName} `), select);
  }).filter(Boolean);
  const deltaBox = h("input", { type: "checkbox", id: `delta-${output.name}` });
  deltaBox.addEventListener("change", () => { showDelta = deltaBox.checked; mountView(); });
  const controls = h("div", { class: "chart-toolbar" }, ...dimensionControls,
    h("span", { class: "spacer" }),
    h("label", { class: "checkbox-row", for: `delta-${output.name}`, style: { margin: 0 } }, deltaBox, `Écart avec « ${runs[0].label} »`));

  const toggle = h("button", { type: "button", class: "button small ghost", "aria-expanded": String(expanded) });
  const render = () => {
    toggle.setAttribute("aria-expanded", String(expanded));
    toggle.textContent = expanded ? "Masquer" : "Afficher le graphique";
    if (expanded && !view) mountView();
    setChildren(body, expanded ? [controls, chartHolder] : []);
  };
  toggle.addEventListener("click", () => { expanded = !expanded; render(); });
  render();
  return h("article", { class: "card", "aria-labelledby": `cmp-title-${output.name}` },
    h("div", { class: "card-header" },
      h("div", { class: "title-block" }, h("h3", { id: `cmp-title-${output.name}` }, output.label),
        h("div", { class: "badge-row" }, output.dimension_set_names.map((name) => h("span", { class: "badge mono" }, name)),
          output.unit && output.unit !== "-" ? h("span", { class: "badge" }, output.unit) : null)),
      toggle),
    body);
}

/** Valeurs d'entrée qui diffèrent entre le scénario du premier calcul et ceux des autres. */
async function buildInputDifferences(runs) {
  const reference = runs[0];
  const sections = await Promise.all(runs.slice(1).map(async (run) => {
    const heading = h("h3", null, `${reference.label} ↔ ${run.label}`);
    if (!reference.scenario_id || !run.scenario_id) {
      return h("div", { class: "stack" }, heading, infoBanner("Un des deux calculs n'a pas été lancé avec un scénario : ses valeurs d'entrée n'ont pas été conservées. Lancez vos calculs depuis la page Scénarios pour pouvoir comparer les entrées."));
    }
    if (reference.scenario_id === run.scenario_id) return h("div", { class: "stack" }, heading, infoBanner("Même scénario : les valeurs d'entrée sont identiques."));
    try {
      const differences = await api.compareScenarios(reference.scenario_id, run.scenario_id);
      return h("div", { class: "stack" }, heading, buildDifferencesTable(differences, { leftLabel: reference.scenario_label, rightLabel: run.scenario_label }));
    } catch (error) {
      return h("div", { class: "stack" }, heading, errorBanner(error instanceof ApiError && error.statusCode === 404 ? "Un des scénarios a été supprimé : la comparaison des entrées n'est plus possible." : error.message));
    }
  }));
  return sections;
}

export async function mountComparePage(outlet, { query }) {
  const scope = new Scope();
  let isDisposed = false;
  scope.add(() => { isDisposed = true; });
  const content = h("div", { class: "page" }, loadingIndicator());
  outlet.append(content);

  let allRuns;
  try { allRuns = await api.listRuns(); } catch (error) { setChildren(content, errorBanner(error.message)); return () => scope.disposeAll(); }
  if (isDisposed) return () => scope.disposeAll();

  const requestedIds = (query.get("runs") ?? "").split(",").filter(Boolean);
  const runs = requestedIds.map((id) => allRuns.find((run) => run.run_id === id && run.status === "succeeded")).filter(Boolean).slice(0, MAX_COMPARED_RUNS);
  const pickRuns = () => openRunPickerDialog({
    title: "Choisir les calculs à comparer",
    description: `Le premier calcul sert de référence pour les écarts (jusqu'à ${MAX_COMPARED_RUNS} calculs).`,
    runs: allRuns, selectedIds: runs.map((run) => run.run_id),
    onApply: (ids) => void navigate(`/compare?runs=${ids.slice(0, MAX_COMPARED_RUNS).join(",")}`),
  });
  const header = pageHeader({
    title: "Comparaison de calculs",
    subtitle: "Mettez des calculs côte à côte : le premier est la référence des écarts.",
    actions: [h("button", { type: "button", class: "button primary", onClick: pickRuns }, icon("gitCompare", 16), " Choisir les calculs")],
  });

  if (runs.length < 2) {
    setChildren(content, header, emptyState({
      title: runs.length === 0 ? "Aucun calcul choisi" : "Choisissez au moins un second calcul",
      description: "Lancez un calcul par scénario (page Scénarios), puis sélectionnez ici les calculs à comparer.",
      action: h("button", { type: "button", class: "button primary", onClick: pickRuns }, icon("gitCompare", 16), " Choisir les calculs"),
    }));
    return () => scope.disposeAll();
  }

  const study = state.study;
  const context = buildCurveContext(study);
  let outputNamesByRun;
  try { outputNamesByRun = await Promise.all(runs.map((run) => api.listRunOutputs(run.run_id))); } catch (error) { setChildren(content, header, errorBanner(error.message)); return () => scope.disposeAll(); }
  if (isDisposed) return () => scope.disposeAll();
  const comparedOutputs = study.outputs.filter((output) => outputNamesByRun.some((names) => names.includes(output.name)));
  const scalarOutputs = comparedOutputs.filter((output) => !isComparableAsCurve(output));
  const curveOutputs = comparedOutputs.filter(isComparableAsCurve);

  const runsTable = h("div", { class: "table-wrap unbounded" }, h("table", { class: "data-table" },
    h("thead", null, h("tr", null, ["", "Calcul", "Valeurs utilisées", "Mode", "Lancé le"].map((text) => h("th", { scope: "col" }, text)))),
    h("tbody", null, runs.map((run, position) => h("tr", null,
      h("td", null, position === 0 ? h("span", { class: "badge info" }, "référence") : ""),
      h("th", { scope: "row" }, h("a", { href: `/runs/${run.run_id}` }, run.label)),
      h("td", null, run.scenario_label ? h("span", { class: "badge" }, icon("bookmark", 12), " ", run.scenario_label) : h("span", { class: "muted" }, "valeurs actuelles")),
      h("td", { class: "mono" }, run.runner_kind), h("td", null, formatDateTime(run.created_at)))))));

  const indicatorsHolder = h("div", null, loadingIndicator());
  const inputsHolder = h("div", { class: "stack-lg" }, loadingIndicator());
  setChildren(content, header,
    h("section", { class: "stack", "aria-labelledby": "cmp-runs" }, h("h2", { id: "cmp-runs" }, "Calculs comparés"), runsTable),
    h("section", { class: "stack", "aria-labelledby": "cmp-inputs" }, h("h2", { id: "cmp-inputs" }, "Valeurs d'entrée qui diffèrent"), inputsHolder),
    scalarOutputs.length > 0 ? h("section", { class: "stack", "aria-labelledby": "cmp-indicators" }, h("h2", { id: "cmp-indicators" }, "Indicateurs"), indicatorsHolder) : null,
    h("section", { class: "stack-lg", "aria-labelledby": "cmp-curves" }, h("h2", { id: "cmp-curves" }, "Sorties dans le temps ou par ensemble"),
      curveOutputs.length === 0
        ? h("p", { class: "muted" }, "Aucune sortie à dimension dans ces calculs.")
        : curveOutputs.map((output, position) => createOutputComparisonCard(output, runs.map((run) => ({ run_id: run.run_id, label: run.label })), context, scope, position < INITIALLY_OPEN_CURVES))),
  );
  buildInputDifferences(runs).then((sections) => !isDisposed && setChildren(inputsHolder, sections), (error) => !isDisposed && setChildren(inputsHolder, errorBanner(error.message)));
  if (scalarOutputs.length > 0) {
    buildIndicatorsTable(scalarOutputs, runs).then((table) => !isDisposed && setChildren(indicatorsHolder, table ?? h("p", { class: "muted" }, "Aucun indicateur disponible.")), (error) => !isDisposed && setChildren(indicatorsHolder, errorBanner(error.message)));
  }
  return () => scope.disposeAll();
}
