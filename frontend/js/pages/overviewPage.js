// Vue d'ensemble : une carte par composant, avec le nombre de paramètres et de sorties qu'il regroupe.

import { api } from "../api.js";
import { descendantNames } from "../componentTree.js";
import { Scope, h } from "../dom.js";
import { icon } from "../icons.js";
import { openComponentDialog } from "../components/componentDialog.js";
import { openImportDialog } from "../components/componentExchangeDialogs.js";
import { openGdxDataImportDialog } from "../components/gdxDataDialog.js";
import { openGdxExportDialog, openGdxModelImportDialog } from "../components/gdxDialogs.js";
import { pageHeader } from "../components/layout.js";
import { openProjectExportDialog, openProjectImportDialog } from "../components/projectDialogs.js";
import { formatDateTime, runStatusBadge } from "../components/runWidgets.js";
import { emptyState } from "../components/ui.js";
import { state } from "../state.js";

export async function mountOverviewPage(outlet) {
  const scope = new Scope();
  const study = state.study;
  let runs = [];
  try { runs = await api.listRuns(); } catch { /* le tableau de bord reste utilisable sans historique */ }
  const latestRun = runs[0];

  const newComponentButton = h("button", { type: "button", class: "button primary", onClick: () => openComponentDialog() }, icon("plus", 16), " Nouveau composant");
  const createImportButton = () => h("button", { type: "button", class: "button", onClick: () => openImportDialog() }, icon("upload", 16), " Importer un composant (XML)");
  const unassignedParameterCount = study.parameters.filter((p) => p.component_name === null).length;
  const unassignedOutputCount = study.outputs.filter((o) => o.component_name === null).length;
  const stat = (value, label) => h("div", { class: "stat" }, h("span", { class: "stat-value" }, String(value)), h("span", { class: "stat-label" }, label));

  const counts = (parameters, outputs, subComponentCount = 0) =>
    h("div", { class: "counts" }, h("span", null, h("b", null, String(parameters)), " paramètres"), h("span", null, h("b", null, String(outputs)), " sorties"),
      subComponentCount > 0 ? h("span", null, h("b", null, String(subComponentCount)), subComponentCount > 1 ? " sous-composants" : " sous-composant") : null);

  const cards = [
    ...study.components.filter((component) => !component.parent_component_name).map((component) =>
      h("a", { href: `/components/${component.name}`, class: "card component-card", style: { "--component-color": component.color } },
        h("div", { class: "title-block" }, h("h3", null, component.label), component.description ? h("p", { class: "muted", style: { fontSize: "0.85rem" } }, component.description) : null),
        counts(study.parameters.filter((p) => p.component_name === component.name).length, study.outputs.filter((o) => o.component_name === component.name).length,
          descendantNames(study.components, component.name).size - 1))),
    unassignedParameterCount > 0 || unassignedOutputCount > 0
      ? h("a", { href: "/components/_unassigned", class: "card component-card" },
          h("div", { class: "title-block" }, h("h3", null, "Non rattachés"), h("p", { class: "muted", style: { fontSize: "0.85rem" } }, "Paramètres et sorties sans composant.")),
          counts(unassignedParameterCount, unassignedOutputCount))
      : null,
    h("button", { type: "button", class: "card add-card", onClick: () => openComponentDialog() }, icon("plus", 20), " Nouveau composant"),
  ];

  outlet.append(h("div", { class: "page" },
    pageHeader({ title: "Vue d'ensemble", subtitle: "Regroupez les paramètres qui agissent sur un même périmètre dans un composant.", actions: [
      h("button", { type: "button", class: "button", onClick: () => openGdxModelImportDialog() }, icon("upload", 16), " Importer un modèle (GDX)"),
      h("button", { type: "button", class: "button", onClick: () => openGdxDataImportDialog() }, icon("upload", 16), " Importer des données (GDX)"),
      h("button", { type: "button", class: "button", onClick: () => void openGdxExportDialog() }, icon("download", 16), " Exporter en GDX"),
      h("button", { type: "button", class: "button", onClick: () => openProjectImportDialog() }, icon("upload", 16), " Charger un projet"),
      h("button", { type: "button", class: "button", onClick: () => openProjectExportDialog() }, icon("download", 16), " Enregistrer le projet"),
      createImportButton(), newComponentButton] }),
    h("section", { "aria-label": "Chiffres clés", class: "stat-row" },
      stat(study.sets.length, "ensembles"), stat(study.parameters.length, "paramètres d'entrée"), stat(study.outputs.length, "sorties déclarées"),
      h("div", { class: "stat" }, h("span", { class: "stat-value", style: { fontSize: "1rem", paddingTop: "8px" } }, latestRun ? runStatusBadge(latestRun.status) : "—"),
        h("span", { class: "stat-label" }, latestRun ? `dernier calcul · ${formatDateTime(latestRun.created_at)}` : "aucun calcul"))),
    h("section", { "aria-labelledby": "components-title", class: "stack-lg" },
      h("h2", { id: "components-title" }, "Composants"),
      study.components.length === 0 && unassignedParameterCount === 0
        ? emptyState({ title: "Aucun composant pour l'instant", description: "Commencez par créer vos ensembles (temps, unités…), puis un composant, puis ses paramètres.", action: h("div", { class: "page-actions", style: { justifyContent: "center" } }, h("button", { type: "button", class: "button primary", onClick: () => openComponentDialog() }, icon("plus", 16), " Créer un composant"), createImportButton()) })
        : h("div", { class: "component-grid" }, cards)),
  ));
  return () => scope.disposeAll();
}
