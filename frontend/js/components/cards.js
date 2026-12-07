// Cartes d'un paramètre (saisie) et d'une sortie (résultats d'un calcul).

import { api, ApiError } from "../api.js";
import { h } from "../dom.js";
import { icon } from "../icons.js";
import { formatNumber } from "../chartModel.js";
import { reloadStudyAndRefreshViews } from "../state.js";
import { openDefinitionDialog } from "./definitionDialog.js";
import { createParameterPanel } from "./parameterPanel.js";
import { confirmDialog, dimensionBadge, errorBanner, loadingIndicator } from "./ui.js";
import { createValuesChart } from "./valuesChart.js";

/** Rangée de badges : nom GAMS, unité (si utile), dimensions. */
function definitionBadges(definition, extraBadges = []) {
  return h(
    "div", { class: "badge-row" },
    h("span", { class: "badge mono" }, definition.name),
    definition.unit && definition.unit !== "-" ? h("span", { class: "badge mono" }, definition.unit) : null,
    dimensionBadge(definition.dimension_set_names),
    extraBadges,
  );
}

/** Boutons modifier / supprimer d'une carte. */
function cardActions(definition, onEdit, onDelete) {
  return h(
    "div", { class: "card-actions" },
    h("button", { type: "button", class: "icon-button small", "aria-label": `Modifier ${definition.label}`, onClick: onEdit }, icon("pencil", 16)),
    h("button", { type: "button", class: "icon-button small", "aria-label": `Supprimer ${definition.label}`, onClick: onDelete }, icon("trash", 16)),
  );
}

/** Carte d'un paramètre : en-tête (nom, unité, dimensions) + panneau de valeurs. */
export function createParameterCard(parameter, scope) {
  const titleId = `parameter-${parameter.name}`;
  const header = h(
    "div", { class: "card-header" },
    h(
      "div", { class: "title-block" },
      h("h3", { id: titleId }, parameter.label),
      definitionBadges(parameter, parameter.default_value !== null
        ? [h("span", { class: "badge info", title: "Valeur par défaut appliquée aux combinaisons non saisies" }, `défaut ${parameter.default_value}`)]
        : []),
      parameter.description ? h("p", { class: "muted", style: { fontSize: "0.85rem" } }, parameter.description) : null,
    ),
    cardActions(
      parameter,
      () => openDefinitionDialog({ kind: "parameter", existing: parameter }),
      () => confirmDialog({
        title: "Supprimer le paramètre", confirmLabel: "Supprimer",
        message: ["Supprimer ", h("b", null, parameter.label), " (", h("code", null, parameter.name), ") et toutes ses valeurs ? Cette action est définitive."],
        onConfirm: async () => { await api.deleteParameter(parameter.name); await reloadStudyAndRefreshViews(); },
      }),
    ),
  );
  return h("article", { class: "card", "aria-labelledby": titleId }, header, createParameterPanel(parameter, scope));
}

/** Carte d'une sortie : définition + valeurs obtenues pour le calcul `runId`. `canEdit` affiche modifier/supprimer. */
export function createOutputCard(output, runId, canEdit, scope) {
  const titleId = `output-${output.name}`;
  const body = h("div", { class: "stack" });

  async function loadValues() {
    if (!runId) return body.replaceChildren(h("p", { class: "muted" }, "Lancez un calcul pour obtenir des valeurs."));
    body.replaceChildren(loadingIndicator());
    try {
      const data = await api.getRunOutputValues(runId, output.name);
      if (output.dimension_set_names.length === 0) {
        const unitText = output.unit && output.unit !== "-" ? output.unit : "";
        return body.replaceChildren(h("p", null, h("span", { class: "mono", style: { fontSize: "1.8rem" } }, formatNumber(data.entries[0]?.value)), " ", h("span", { class: "muted mono" }, unitText)));
      }
      body.replaceChildren(createValuesChart({ title: output.label, unit: output.unit, dimensionSetNames: output.dimension_set_names, entries: data.entries }, scope).element);
    } catch (error) {
      body.replaceChildren(
        error instanceof ApiError && error.statusCode === 404
          ? h("p", { class: "muted" }, "Cette sortie n'est pas présente dans le calcul sélectionné.")
          : errorBanner(error.message),
      );
    }
  }
  void loadValues();

  const actions = canEdit
    ? cardActions(
        output,
        () => openDefinitionDialog({ kind: "output", existing: output }),
        () => confirmDialog({
          title: "Supprimer la sortie", confirmLabel: "Supprimer",
          message: ["Retirer ", h("b", null, output.label), " (", h("code", null, output.name), ") des sorties à récupérer ? Les anciens calculs conservent leurs valeurs."],
          onConfirm: async () => { await api.deleteOutput(output.name); await reloadStudyAndRefreshViews(); },
        }),
      )
    : null;
  return h(
    "article", { class: "card", "aria-labelledby": titleId },
    h(
      "div", { class: "card-header" },
      h("div", { class: "title-block" }, h("h3", { id: titleId }, output.label), definitionBadges(output), output.description ? h("p", { class: "muted", style: { fontSize: "0.85rem" } }, output.description) : null),
      actions,
    ),
    body,
  );
}
