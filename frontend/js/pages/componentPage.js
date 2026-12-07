// Page d'un composant : ses paramètres (saisie et courbes) et ses sorties (résultats d'un calcul).

import { api } from "../api.js";
import { Scope, h } from "../dom.js";
import { icon } from "../icons.js";
import { createOutputCard, createParameterCard } from "../components/cards.js";
import { openComponentDialog } from "../components/componentDialog.js";
import { openExportDialog } from "../components/componentExchangeDialogs.js";
import { openDefinitionDialog } from "../components/definitionDialog.js";
import { pageHeader } from "../components/layout.js";
import { runSelect } from "../components/runWidgets.js";
import { confirmDialog, emptyState } from "../components/ui.js";
import { navigate } from "../router.js";
import { reloadStudyAndRefreshViews, state } from "../state.js";

const UNASSIGNED_ROUTE_NAME = "_unassigned";

export async function mountComponentPage(outlet, { params, query }) {
  const scope = new Scope();
  const componentName = params.componentName;
  const study = state.study;
  const isUnassigned = componentName === UNASSIGNED_ROUTE_NAME;
  const component = state.componentsByName.get(componentName);

  if (!isUnassigned && !component) {
    outlet.append(emptyState({ title: "Composant introuvable", action: h("a", { class: "button", href: "/" }, "Retour à la vue d'ensemble") }));
    return;
  }

  const belongsHere = (owner) => (isUnassigned ? owner === null : owner === componentName);
  const parameters = study.parameters.filter((p) => belongsHere(p.component_name));
  const outputs = study.outputs.filter((o) => belongsHere(o.component_name));
  const activeTab = query.get("tab") === "outputs" ? "outputs" : "parameters";
  const title = isUnassigned ? "Non rattachés" : component.label;

  let runs = [];
  try { runs = await api.listRuns(); } catch { /* sans historique, l'onglet Sorties reste affichable */ }
  const latestSucceededRun = runs.find((run) => run.status === "succeeded");
  const selectedRunId = query.get("run") ?? latestSucceededRun?.run_id;

  /** Change l'onglet ou le calcul sélectionné en gardant l'autre paramètre d'URL. */
  const updateUrl = (changes) => {
    const next = new URLSearchParams(query);
    Object.entries(changes).forEach(([key, value]) => next.set(key, value));
    void navigate(`${window.location.pathname}?${next}`, { replace: true });
  };

  const tab = (id, label, count) =>
    h("button", { type: "button", role: "tab", id: `tab-${id}`, "aria-selected": String(activeTab === id), "aria-controls": `panel-${id}`, class: "tab", onClick: () => updateUrl({ tab: id }) }, `${label} (${count})`);

  const parametersPanel = h("section", { id: "panel-parameters", role: "tabpanel", "aria-labelledby": "tab-parameters", class: "stack-lg" },
    h("div", { class: "page-actions" }, h("button", { type: "button", class: "button primary", onClick: () => openDefinitionDialog({ kind: "parameter", defaultComponentName: isUnassigned ? null : componentName }) }, icon("plus", 16), " Ajouter un paramètre")),
    parameters.length === 0
      ? emptyState({ title: "Aucun paramètre", description: "Ajoutez les paramètres d'entrée du modèle qui concernent ce composant." })
      : parameters.map((parameter) => createParameterCard(parameter, scope)));

  const outputsPanel = h("section", { id: "panel-outputs", role: "tabpanel", "aria-labelledby": "tab-outputs", class: "stack-lg" },
    h("div", { class: "page-actions between" },
      runSelect(runs, selectedRunId, (runId) => updateUrl({ run: runId, tab: "outputs" })),
      h("button", { type: "button", class: "button primary", onClick: () => openDefinitionDialog({ kind: "output", defaultComponentName: isUnassigned ? null : componentName }) }, icon("plus", 16), " Déclarer une sortie")),
    outputs.length === 0
      ? emptyState({ title: "Aucune sortie déclarée", description: "Déclarez les variables ou paramètres GAMS à récupérer après le calcul." })
      : outputs.map((output) => createOutputCard(output, selectedRunId, true, scope)));

  const actions = isUnassigned ? null : [
    h("button", { type: "button", class: "button", onClick: () => openExportDialog(component) }, icon("download", 16), " Exporter (XML)"),
    h("button", { type: "button", class: "button", onClick: () => openComponentDialog({ existing: component }) }, icon("pencil", 16), " Modifier"),
    h("button", { type: "button", class: "button danger", onClick: () => confirmDialog({
      title: "Supprimer le composant", confirmLabel: "Supprimer",
      message: ["Supprimer ", h("b", null, title), ` ? Ses ${parameters.length} paramètre(s) et ${outputs.length} sortie(s) sont conservés mais deviennent « non rattachés ».`],
      onConfirm: async () => { await api.deleteComponent(componentName); await reloadStudyAndRefreshViews(); await navigate("/"); },
    }) }, icon("trash", 16), " Supprimer"),
  ];

  outlet.append(h("div", { class: "page" },
    pageHeader({
      breadcrumb: h("div", { class: "breadcrumb" }, h("a", { href: "/" }, "Vue d'ensemble"), " / Composants"),
      title: [component ? h("span", { class: "color-dot", style: { background: component.color, width: "14px", height: "14px", display: "inline-block", marginRight: "12px" }, "aria-hidden": "true" }) : null, title],
      subtitle: isUnassigned ? "Paramètres et sorties qui ne sont rattachés à aucun composant." : component.description || "Aucune description.",
      actions,
    }),
    h("div", { class: "tabs", role: "tablist", "aria-label": "Contenu du composant" }, tab("parameters", "Paramètres", parameters.length), tab("outputs", "Sorties", outputs.length)),
    activeTab === "parameters" ? parametersPanel : outputsPanel,
  ));
  return () => scope.disposeAll();
}
