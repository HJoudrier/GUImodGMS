// Choix de plusieurs calculs terminés (cases à cocher) : pour la comparaison et pour la superposition dans les courbes.

import { h } from "../dom.js";
import { formatDateTime } from "./runWidgets.js";
import { openDialog } from "./ui.js";

/**
 * Ouvre le dialogue. `runs` : tous les calculs ; `selectedIds` : cochés au départ ; `fixedId` : calcul toujours présent
 * (affiché coché et verrouillé) ; `onApply(ids)` reçoit les identifiants cochés (sans `fixedId`).
 */
export function openRunPickerDialog({ title, description, runs, selectedIds, fixedId = null, onApply }) {
  const succeededRuns = runs.filter((run) => run.status === "succeeded");
  const checked = new Set(selectedIds);
  const boxes = succeededRuns.map((run) => {
    const isFixed = run.run_id === fixedId;
    const input = h("input", { type: "checkbox", id: `pick-${run.run_id}`, checked: isFixed || checked.has(run.run_id), disabled: isFixed });
    input.addEventListener("change", () => { if (input.checked) checked.add(run.run_id); else checked.delete(run.run_id); });
    return h("label", { class: "checkbox-row", for: `pick-${run.run_id}` }, input,
      h("span", null, run.label, " ", h("span", { class: "muted" }, `· ${formatDateTime(run.created_at)}${run.scenario_label ? ` · scénario ${run.scenario_label}` : ""}${isFixed ? " · référence" : ""}`)));
  });
  const cancelButton = h("button", { type: "button", class: "button" }, "Annuler");
  const applyButton = h("button", { type: "button", class: "button primary" }, "Appliquer");
  const { close } = openDialog({
    title,
    body: [
      description ? h("p", { class: "muted" }, description) : null,
      succeededRuns.length === 0 ? h("p", { class: "muted" }, "Aucun calcul terminé pour l'instant.") : h("div", { class: "stack", role: "group", "aria-label": "Calculs" }, boxes),
    ].filter(Boolean),
    footer: [cancelButton, applyButton],
  });
  cancelButton.addEventListener("click", close);
  applyButton.addEventListener("click", () => {
    // L'ordre de la liste (du plus récent au plus ancien) est conservé.
    onApply(succeededRuns.filter((run) => run.run_id !== fixedId && checked.has(run.run_id)).map((run) => run.run_id));
    close();
  });
}
