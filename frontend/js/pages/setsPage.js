// Gestion des ensembles globaux et sous-ensembles (temps, unités, etc.).

import { api } from "../api.js";
import { h } from "../dom.js";
import { icon } from "../icons.js";
import { pageHeader } from "../components/layout.js";
import { openSetDialog } from "../components/setDialog.js";
import { confirmDialog, emptyState } from "../components/ui.js";
import { reloadStudyAndRefreshViews, state } from "../state.js";

export async function mountSetsPage(outlet) {
  const study = state.study;
  /** Un ensemble multidimensionnel (relation) liste des n-uplets d'éléments de plusieurs ensembles. */
  const isRelation = (set) => (set.dimension_set_names ?? []).length > 0;
  /** Nombre de paramètres et de sorties définis sur un ensemble. */
  const usageCount = (setName) =>
    study.parameters.filter((p) => p.dimension_set_names.includes(setName)).length + study.outputs.filter((o) => o.dimension_set_names.includes(setName)).length;

  const rows = study.sets.map((set) => {
    const members = isRelation(set) ? set.tuples.map((tuple) => tuple.join(".")) : set.elements;
    return h("tr", null,
      h("th", { scope: "row", class: "mono" }, set.name, " ",
        isRelation(set) ? h("span", { class: "badge info", title: "Ensemble multidimensionnel" }, `${set.dimension_set_names.length}D`) : null,
        set.is_time_axis ? h("span", { class: "badge info", title: "Axe de temps" }, icon("clock", 12), " temps") : null),
      h("td", null, set.label),
      h("td", { class: "mono" }, isRelation(set) ? set.dimension_set_names.join(" × ") : set.parent_set_name ?? h("span", { class: "muted", title: "Défini sur l'ensemble universel" }, "universel")),
      h("td", { class: "number" }, String(members.length)),
      h("td", null, h("div", { class: "element-chips" },
        members.slice(0, 5).map((element) => h("span", { class: "badge" }, element)),
        members.length > 5 ? h("span", { class: "muted" }, `+${members.length - 5}`) : null)),
      h("td", { class: "number" }, String(usageCount(set.name))),
      h("td", null, h("div", { class: "card-actions" },
        h("button", { type: "button", class: "icon-button small", "aria-label": `Modifier ${set.name}`, onClick: () => openSetDialog({ existing: set }) }, icon("pencil", 16)),
        h("button", { type: "button", class: "icon-button small", "aria-label": `Supprimer ${set.name}`, onClick: () => confirmDialog({
          title: "Supprimer l'ensemble", confirmLabel: "Supprimer",
          message: ["Supprimer l'ensemble ", h("b", null, set.name), " ? Impossible s'il est encore utilisé par un paramètre ou une sortie."],
          onConfirm: async () => { await api.deleteSet(set.name); await reloadStudyAndRefreshViews(); },
        }) }, icon("trash", 16)))),
    );
  });

  outlet.append(h("div", { class: "page" },
    pageHeader({
      title: "Ensembles",
      subtitle: "Les indices du modèle : pas de temps, unités, nœuds… Les paramètres sont définis sur un ou plusieurs ensembles.",
      actions: h("button", { type: "button", class: "button primary", onClick: () => openSetDialog() }, icon("plus", 16), " Nouvel ensemble"),
    }),
    study.sets.length === 0
      ? emptyState({ title: "Aucun ensemble", description: "Créez par exemple l'ensemble « t » des pas de temps, marqué comme axe de temps." })
      : h("div", { class: "table-wrap unbounded" }, h("table", { class: "data-table" },
          h("thead", null, h("tr", null,
            ["Nom", "Libellé", "Parent / dimensions"].map((t) => h("th", { scope: "col" }, t)),
            h("th", { scope: "col", class: "number" }, "Éléments / n-uplets"), h("th", { scope: "col" }, "Aperçu"), h("th", { scope: "col", class: "number" }, "Utilisé par"),
            h("th", { scope: "col" }, h("span", { class: "visually-hidden" }, "Actions")))),
          h("tbody", null, rows))),
  ));
}
