// Visualisation complète d'un jeu de valeurs indexées : graphique adapté + statistiques + tableau accessible.

import { h, setChildren } from "../dom.js";
import { icon } from "../icons.js";
import { buildChartModel, computeStatistics, formatNumber } from "../chartModel.js";
import { state } from "../state.js";
import { createSeriesChart } from "./chart.js";

const PAGE_SIZE = 50;

/** Tableau de lignes/colonnes numériques paginé (alternative textuelle au graphique). Renvoie { element, update }. */
export function createPagedTable(initialData) {
  const element = h("div", { class: "stack" });
  let data = initialData;
  let page = 0;

  const render = () => {
    const pageCount = Math.max(1, Math.ceil(data.rowLabels.length / PAGE_SIZE));
    page = Math.min(page, pageCount - 1);
    const firstRow = page * PAGE_SIZE;
    const visibleRows = data.rowLabels.slice(firstRow, firstRow + PAGE_SIZE);
    const table = h(
      "table",
      { class: "data-table" },
      h("thead", null, h("tr", null, h("th", { scope: "col" }, data.rowHeader), data.columnLabels.map((label) => h("th", { scope: "col", class: "number" }, label)))),
      h(
        "tbody",
        null,
        visibleRows.map((rowLabel, offset) =>
          h("tr", null, h("th", { scope: "row", class: "mono" }, rowLabel), data.cells[firstRow + offset].map((value) => h("td", { class: "number" }, formatNumber(value)))),
        ),
      ),
    );
    const pagination =
      pageCount > 1
        ? h(
            "div",
            { class: "pagination" },
            h("span", null, `Lignes ${firstRow + 1}–${Math.min(firstRow + PAGE_SIZE, data.rowLabels.length)} sur ${data.rowLabels.length}`),
            h("button", { type: "button", class: "button small", disabled: page === 0, onClick: () => { page -= 1; render(); } }, "Précédent"),
            h("button", { type: "button", class: "button small", disabled: page >= pageCount - 1, onClick: () => { page += 1; render(); } }, "Suivant"),
          )
        : null;
    setChildren(element, h("div", { class: "table-wrap" }, table), pagination);
  };
  render();
  return {
    element,
    update(newData) {
      data = newData;
      render();
    },
  };
}

/** Données du tableau de lecture correspondant à un modèle de graphique. */
function tableDataFromModel(model, dimensionSetNames, setsByName) {
  if (model.kind === "line") {
    const timeSetName = dimensionSetNames.find((name) => setsByName.get(name)?.is_time_axis) ?? "t";
    return { rowHeader: timeSetName, rowLabels: model.xLabels, columnLabels: model.series.map((s) => s.name), cells: model.xLabels.map((_, row) => model.series.map((s) => s.values[row])) };
  }
  if (model.kind === "bar") {
    return { rowHeader: dimensionSetNames[0], rowLabels: model.categories, columnLabels: ["valeur"], cells: model.values.map((v) => [v]) };
  }
  return { rowHeader: dimensionSetNames[0], rowLabels: model.rowLabels, columnLabels: model.columnLabels, cells: model.cells };
}

/** Texte de synthèse (min/max/moyenne) lu par les lecteurs d'écran à la place du graphique. */
function describeChart(title, unit, statistics) {
  const unitText = unit && unit !== "-" ? ` ${unit}` : "";
  if (!statistics) return `${title} : aucune valeur`;
  return `${title} : de ${formatNumber(statistics.minimum)} à ${formatNumber(statistics.maximum)}${unitText}, moyenne ${formatNumber(statistics.mean)}`;
}

/**
 * Crée la visualisation d'un jeu de valeurs. Options :
 * { title, unit, dimensionSetNames, entries, toolbarExtras (nœuds), hideTableToggle }.
 * Renvoie { element, update(entries) } ; `update` sert à l'aperçu en direct pendant une saisie.
 */
export function createValuesChart(options, scope) {
  const { title, unit, dimensionSetNames, toolbarExtras = [], hideTableToggle = false } = options;
  const setsByName = state.setsByName;
  let model = buildChartModel(dimensionSetNames, options.entries, setsByName);
  const root = h("div", { class: "stack" });
  if (model.kind === "scalar") return { element: root, update() {} };

  const isChartKind = model.kind === "line" || model.kind === "bar";
  const valuesOf = (m) => (m.kind === "line" ? m.series.flatMap((s) => s.values) : m.kind === "bar" ? m.values : []);
  const statsElement = h("div", { class: "mini-stats" });
  const refreshStats = () => {
    const statistics = computeStatistics(valuesOf(model));
    if (!statistics) return setChildren(statsElement);
    setChildren(
      statsElement,
      h("span", null, "min ", h("b", null, formatNumber(statistics.minimum))),
      h("span", null, "max ", h("b", null, formatNumber(statistics.maximum))),
      h("span", null, "moyenne ", h("b", null, formatNumber(statistics.mean))),
      h("span", null, "somme ", h("b", null, formatNumber(statistics.sum))),
      h("span", null, `${statistics.count} valeurs`),
    );
  };
  refreshStats();

  const pagedTable = createPagedTable(tableDataFromModel(model, dimensionSetNames, setsByName));
  let isTableVisible = !isChartKind; // une matrice n'a pas de graphique : le tableau est toujours affiché
  const tableHolder = h("div", null);
  const refreshTableVisibility = () => setChildren(tableHolder, isTableVisible ? pagedTable.element : null);
  refreshTableVisibility();

  let chart = null;
  let isStacked = false;
  if (isChartKind) {
    chart = createSeriesChart(
      { model, unit, stacked: false, ariaLabel: describeChart(title, unit, computeStatistics(valuesOf(model))), height: model.kind === "bar" ? 200 : 300 },
      scope,
    );
    const zoomButton = (name, label, action) =>
      h("button", { type: "button", class: "icon-button small", "aria-label": label, onClick: action }, icon(name, 16));
    const stackToggle =
      model.kind === "line" && model.series.length > 1
        ? h(
            "label",
            { class: "checkbox-row", style: { minHeight: "32px" } },
            h("input", { type: "checkbox", onChange: (event) => { isStacked = event.target.checked; chart.update({ stacked: isStacked }); } }),
            "Empiler",
          )
        : null;
    const toolbar = h(
      "div",
      { class: "chart-toolbar" },
      model.kind === "line"
        ? [zoomButton("zoomIn", "Zoom avant", () => chart.zoomIn()), zoomButton("zoomOut", "Zoom arrière", () => chart.zoomOut()), zoomButton("maximize", "Réinitialiser le zoom", () => chart.resetZoom()), stackToggle]
        : null,
      h("span", { class: "spacer" }),
      toolbarExtras,
    );
    const tableButton = hideTableToggle
      ? null
      : h("button", { type: "button", class: "button small ghost", "aria-expanded": "false" }, icon("table", 14), " Afficher le tableau");
    tableButton?.addEventListener("click", () => {
      isTableVisible = !isTableVisible;
      tableButton.setAttribute("aria-expanded", String(isTableVisible));
      setChildren(tableButton, icon("table", 14), isTableVisible ? " Masquer le tableau" : " Afficher le tableau");
      refreshTableVisibility();
    });
    setChildren(root, toolbar, chart.element, statsElement, tableButton ? h("div", { class: "inline-actions" }, tableButton) : null, tableHolder);
  } else {
    setChildren(root, tableHolder);
  }

  return {
    element: root,
    update(newEntries) {
      model = buildChartModel(dimensionSetNames, newEntries, setsByName);
      refreshStats();
      chart?.update({ model, ariaLabel: describeChart(title, unit, computeStatistics(valuesOf(model))) });
      pagedTable.update(tableDataFromModel(model, dimensionSetNames, setsByName));
    },
  };
}
