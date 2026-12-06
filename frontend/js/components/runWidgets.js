// Éléments liés aux calculs : badge de statut, sélecteur de calcul, formatage de dates.

import { h } from "../dom.js";
import { icon } from "../icons.js";
import { selectElement } from "./ui.js";

/** Date et heure à la française. */
export function formatDateTime(isoText) {
  if (!isoText) return "—";
  return new Intl.DateTimeFormat("fr-FR", { dateStyle: "short", timeStyle: "medium" }).format(new Date(isoText));
}

/** Statut d'un calcul : icône + texte (jamais la couleur seule). */
export function runStatusBadge(status) {
  if (status === "running") return h("span", { class: "badge info" }, icon("loader", 12), " En cours");
  if (status === "succeeded") return h("span", { class: "badge success" }, icon("checkCircle", 12), " Terminé");
  return h("span", { class: "badge danger" }, icon("xCircle", 12), " Échec");
}

/** Liste déroulante des calculs réussis, du plus récent au plus ancien. */
export function runSelect(runs, selectedRunId, onChange) {
  const succeededRuns = runs.filter((run) => run.status === "succeeded");
  const options = succeededRuns.length === 0
    ? [{ value: "", label: "Aucun calcul terminé" }]
    : succeededRuns.map((run) => ({ value: run.run_id, label: `${run.label} · ${formatDateTime(run.created_at)}` }));
  return h(
    "div", { class: "field run-select" },
    h("label", { for: "run-select" }, "Résultats du calcul"),
    selectElement({ id: "run-select", options, value: selectedRunId ?? "", disabled: succeededRuns.length === 0, onChange }),
  );
}
