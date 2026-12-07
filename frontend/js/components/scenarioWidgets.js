// Éléments partagés des scénarios : tableau des différences de valeurs et dialogue de comparaison entre scénarios.

import { api } from "../api.js";
import { formatNumber } from "../chartModel.js";
import { h, setChildren } from "../dom.js";
import { createErrorBox, errorBanner, field, infoBanner, loadingIndicator, openDialog, selectElement } from "./ui.js";

export const CURRENT_VALUES = "current";

/** Valeur d'un exemple de différence (— si absente de ce côté). */
const formatExampleValue = (value) => (value === null || value === undefined ? "—" : formatNumber(value));

/** Tableau « paramètre · modifiées · ajoutées · retirées · exemples » ; message si rien ne diffère. */
export function buildDifferencesTable(differences, { leftLabel = "gauche", rightLabel = "droite" } = {}) {
  if (differences.length === 0) return infoBanner("Aucune différence : les valeurs des paramètres sont identiques.", "info");
  return h("div", { class: "table-wrap unbounded" }, h("table", { class: "data-table" },
    h("thead", null, h("tr", null,
      h("th", { scope: "col" }, "Paramètre"), h("th", { scope: "col", class: "number" }, "Modifiées"),
      h("th", { scope: "col", class: "number", title: `Présentes seulement dans « ${rightLabel} »` }, "Ajoutées"),
      h("th", { scope: "col", class: "number", title: `Présentes seulement dans « ${leftLabel} »` }, "Retirées"),
      h("th", { scope: "col" }, `Exemples (${leftLabel} → ${rightLabel})`))),
    h("tbody", null, differences.map((difference) => h("tr", null,
      h("th", { scope: "row" }, difference.parameter_label, " ", h("code", { class: "muted" }, difference.parameter_name)),
      h("td", { class: "number" }, String(difference.changed_count)),
      h("td", { class: "number" }, String(difference.added_count)),
      h("td", { class: "number" }, String(difference.removed_count)),
      h("td", { class: "mono" }, difference.examples.map((example) =>
        h("div", null, `${example.index.length > 0 ? example.index.join(" · ") : "valeur"} : ${formatExampleValue(example.left_value)} → ${formatExampleValue(example.right_value)}`))))))));
}

/** Nom lisible d'une référence de comparaison (« current » ou identifiant de scénario). */
export function referenceLabel(reference, scenarios) {
  return reference === CURRENT_VALUES ? "Valeurs actuelles" : scenarios.find((scenario) => scenario.scenario_id === reference)?.label ?? reference;
}

/** Dialogue : compare un scénario avec les valeurs actuelles ou avec un autre scénario. */
export function openScenarioComparisonDialog({ scenarios, leftId }) {
  const result = h("div", { class: "stack" });
  const errorBox = createErrorBox();
  const options = [{ value: CURRENT_VALUES, label: "Valeurs actuelles" },
    ...scenarios.filter((scenario) => scenario.scenario_id !== leftId).map((scenario) => ({ value: scenario.scenario_id, label: scenario.label }))];
  const rightSelect = selectElement({ id: "compare-right", options, value: CURRENT_VALUES, onChange: () => void load() });
  const leftLabel = referenceLabel(leftId, scenarios);

  async function load() {
    errorBox.clear();
    setChildren(result, loadingIndicator());
    try {
      const differences = await api.compareScenarios(leftId, rightSelect.value);
      setChildren(result, buildDifferencesTable(differences, { leftLabel, rightLabel: referenceLabel(rightSelect.value, scenarios) }));
    } catch (error) {
      setChildren(result, errorBanner(error.message));
    }
  }
  const closeButton = h("button", { type: "button", class: "button" }, "Fermer");
  const { close } = openDialog({
    title: `Comparer « ${leftLabel} »`, wide: true,
    body: [field({ id: "compare-right", label: "avec", control: rightSelect }), result, errorBox.element],
    footer: [closeButton],
  });
  closeButton.addEventListener("click", close);
  void load();
}
