// Page d'un composant : ses paramètres (saisie et courbes) et ses sorties (résultats d'un calcul).

import { api } from "../api.js";
import { childComponents, componentPath } from "../componentTree.js";
import { Scope, h } from "../dom.js";
import { icon } from "../icons.js";
import { createOutputCard, createParameterCard } from "../components/cards.js";
import { openComponentDialog } from "../components/componentDialog.js";
import { openCurveDialog } from "../components/curveDialog.js";
import { openRunPickerDialog } from "../components/runPicker.js";
import { createCurveView } from "../components/curveView.js";
import { openExportDialog } from "../components/componentExchangeDialogs.js";
import { openDefinitionDialog } from "../components/definitionDialog.js";
import { pageHeader } from "../components/layout.js";
import { runSelect } from "../components/runWidgets.js";
import { confirmDialog, createErrorBox, emptyState } from "../components/ui.js";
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
  const curves = (study.curves ?? []).filter((c) => belongsHere(c.component_name));
  const activeTab = ["outputs", "curves"].includes(query.get("tab")) ? query.get("tab") : "parameters";
  const title = isUnassigned ? "Non rattachés" : component.label;

  let runs = [];
  try { runs = await api.listRuns(); } catch { /* sans historique, l'onglet Sorties reste affichable */ }
  const latestSucceededRun = runs.find((run) => run.status === "succeeded");
  const selectedRunId = query.get("run") ?? latestSucceededRun?.run_id;

  // Calculs superposés dans les courbes : le calcul choisi + ceux de « compare » (identifiants séparés par des virgules).
  const compareIds = (query.get("compare") ?? "").split(",").filter((id) => id && id !== selectedRunId && runs.some((run) => run.run_id === id && run.status === "succeeded"));
  const showDelta = query.get("delta") === "1" && compareIds.length > 0;
  const curveRuns = [selectedRunId, ...compareIds].map((id) => runs.find((run) => run.run_id === id)).filter(Boolean).map((run) => ({ run_id: run.run_id, label: run.label }));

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

  const defaultComponentForCurves = isUnassigned ? null : componentName;
  const curvesPanel = h("section", { id: "panel-curves", role: "tabpanel", "aria-labelledby": "tab-curves", class: "stack-lg" },
    h("div", { class: "page-actions between" },
      h("div", { class: "inline-actions", style: { alignItems: "flex-end" } },
        runSelect(runs, selectedRunId, (runId) => updateUrl({ run: runId, tab: "curves", compare: "" })),
        h("button", { type: "button", class: "button", disabled: !selectedRunId, onClick: () => openRunPickerDialog({
          title: "Comparer des calculs sur les courbes", fixedId: selectedRunId, selectedIds: compareIds, runs,
          description: "Les grandeurs « sortie » de chaque courbe sont tracées une fois par calcul coché ; les paramètres une seule fois.",
          onApply: (ids) => updateUrl({ compare: ids.join(","), tab: "curves", ...(ids.length === 0 ? { delta: "" } : {}) }),
        }) }, icon("gitCompare", 16), compareIds.length > 0 ? ` Comparaison (${compareIds.length + 1} calculs)` : " Comparer des calculs")),
      h("div", { class: "inline-actions" },
        h("button", { type: "button", class: "button primary", onClick: () => openCurveDialog({ mode: "xy", componentName: defaultComponentForCurves, runId: selectedRunId ?? null }) }, icon("plus", 16), " Nouvelle courbe"),
        h("button", { type: "button", class: "button", onClick: () => openCurveDialog({ mode: "surface", componentName: defaultComponentForCurves, runId: selectedRunId ?? null }) }, icon("plus", 16), " Nouvelle surface"))),
    compareIds.length > 0 ? h("label", { class: "checkbox-row", for: "curve-delta" },
      h("input", { type: "checkbox", id: "curve-delta", checked: showDelta, onChange: (event) => updateUrl({ delta: event.target.checked ? "1" : "", tab: "curves" }) }),
      `Tracer l'écart des sorties avec « ${curveRuns[0]?.label} » (le calcul choisi ci-dessus sert de référence)`) : null,
    curves.length === 0
      ? emptyState({ title: "Aucune courbe personnalisée", description: "Tracez une ou plusieurs grandeurs (paramètres ou sorties) en fonction d'un ensemble ou d'une autre grandeur, ou une surface en fonction de deux axes." })
      : curves.map((curve) => createCurveCard(curve, selectedRunId, scope, curveRuns, showDelta)));

  const subComponents = isUnassigned ? [] : childComponents(study.components, componentName);
  const countOwn = (items, name) => items.filter((item) => item.component_name === name).length;
  const subComponentsSection = isUnassigned ? null : h("section", { "aria-labelledby": "sub-components-title", class: "stack" },
    h("div", { class: "page-actions between", style: { alignItems: "center" } },
      h("h2", { id: "sub-components-title" }, subComponents.length > 0 ? `Sous-composants (${subComponents.length})` : "Sous-composants"),
      h("button", { type: "button", class: "button", onClick: () => openComponentDialog({ parentName: componentName }) }, icon("plus", 16), " Ajouter un sous-composant")),
    subComponents.length === 0
      ? h("p", { class: "muted" }, "Facultatif : un sous-composant détaille une partie de ce composant (par exemple « Batteries » dans « Stockage »).")
      : h("div", { class: "component-grid" }, subComponents.map((sub) =>
          h("a", { href: `/components/${sub.name}`, class: "card component-card", style: { "--component-color": sub.color } },
            h("div", { class: "title-block" }, h("h3", null, sub.label), sub.description ? h("p", { class: "muted", style: { fontSize: "0.85rem" } }, sub.description) : null),
            h("div", { class: "counts" }, h("span", null, h("b", null, String(countOwn(study.parameters, sub.name))), " paramètres"), h("span", null, h("b", null, String(countOwn(study.outputs, sub.name))), " sorties"))))));

  const actions = isUnassigned ? null : [
    h("button", { type: "button", class: "button", onClick: () => openExportDialog(component) }, icon("download", 16), " Exporter (XML)"),
    h("button", { type: "button", class: "button", onClick: () => openComponentDialog({ existing: component }) }, icon("pencil", 16), " Modifier"),
    h("button", { type: "button", class: "button danger", onClick: () => confirmDialog({
      title: "Supprimer le composant", confirmLabel: "Supprimer",
      message: ["Supprimer ", h("b", null, title), ` ? Ses ${parameters.length} paramètre(s) et ${outputs.length} sortie(s) sont conservés mais deviennent « non rattachés ».`, subComponents.length > 0 ? ` Ses ${subComponents.length} sous-composant(s) remontent d'un niveau.` : ""],
      onConfirm: async () => { await api.deleteComponent(componentName); await reloadStudyAndRefreshViews(); await navigate("/"); },
    }) }, icon("trash", 16), " Supprimer"),
  ];

  outlet.append(h("div", { class: "page" },
    pageHeader({
      breadcrumb: h("div", { class: "breadcrumb" }, h("a", { href: "/" }, "Vue d'ensemble"), " / ",
        isUnassigned ? "Composants" : componentPath(study.components, componentName).slice(0, -1).map((ancestor) => [h("a", { href: `/components/${ancestor.name}` }, ancestor.label), " / "]),
        isUnassigned ? null : "Composant"),
      title: [component ? h("span", { class: "color-dot", style: { background: component.color, width: "14px", height: "14px", display: "inline-block", marginRight: "12px" }, "aria-hidden": "true" }) : null, title],
      subtitle: isUnassigned ? "Paramètres et sorties qui ne sont rattachés à aucun composant." : component.description || "Aucune description.",
      actions,
    }),
    subComponentsSection,
    h("div", { class: "tabs", role: "tablist", "aria-label": "Contenu du composant" }, tab("parameters", "Paramètres", parameters.length), tab("outputs", "Sorties", outputs.length), tab("curves", "Courbes", curves.length)),
    activeTab === "parameters" ? parametersPanel : activeTab === "outputs" ? outputsPanel : curvesPanel,
  ));
  return () => scope.disposeAll();
}

/** Carte d'une courbe personnalisée : titre, actions, sélecteur de type de tracé (enregistré immédiatement) et graphique. */
function createCurveCard(curve, runId, scope, curveRuns, showDelta) {
  const titleId = `curve-${curve.curve_id}`;
  let current = curve;
  const errorBox = createErrorBox();
  const view = createCurveView({
    curve, runId, runs: curveRuns, deltaAgainstFirst: showDelta,
    onChartTypeChange: async (chartType) => {
      const previous = current;
      errorBox.clear();
      current = { ...current, chart_type: chartType };
      view.update(current);
      try {
        await api.updateCurve(current);
        // La structure en mémoire est mise à jour sans redessiner la page (le graphique reste affiché).
        const stored = state.study.curves.find((c) => c.curve_id === current.curve_id);
        if (stored) stored.chart_type = chartType;
      } catch (error) {
        current = previous;
        view.update(current);
        errorBox.show(error);
      }
    },
  }, scope);
  const kindText = curve.mode === "surface" ? "Surface" : "Courbe 2D";
  return h("article", { class: "card", "aria-labelledby": titleId },
    h("div", { class: "card-header" },
      h("div", { class: "title-block" },
        h("h3", { id: titleId }, curve.label),
        h("div", { class: "badge-row" }, h("span", { class: "badge" }, kindText), h("span", { class: "badge mono" }, `${curve.series.length} grandeur${curve.series.length > 1 ? "s" : ""}`)),
        curve.description ? h("p", { class: "muted", style: { fontSize: "0.85rem" } }, curve.description) : null),
      h("div", { class: "card-actions" },
        h("button", { type: "button", class: "icon-button small", "aria-label": `Modifier ${curve.label}`, onClick: () => openCurveDialog({ existing: state.study.curves.find((c) => c.curve_id === curve.curve_id) ?? current, runId }) }, icon("pencil", 16)),
        h("button", { type: "button", class: "icon-button small", "aria-label": `Supprimer ${curve.label}`, onClick: () => confirmDialog({
          title: "Supprimer la courbe", confirmLabel: "Supprimer",
          message: ["Supprimer la courbe ", h("b", null, curve.label), " ? Les paramètres et sorties tracés ne sont pas modifiés."],
          onConfirm: async () => { await api.deleteCurve(curve.curve_id); await reloadStudyAndRefreshViews(); },
        }) }, icon("trash", 16)))),
    view.element, errorBox.element);
}
