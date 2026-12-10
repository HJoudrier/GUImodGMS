// Projet complet : enregistrer toute l'étude dans un fichier JSON, ou charger un tel fichier (il REMPLACE le projet courant).

import { api } from "../api.js";
import { h } from "../dom.js";
import { icon } from "../icons.js";
import { navigate } from "../router.js";
import { reloadStudyAndRefreshViews } from "../state.js";
import { formatDateTime } from "./runWidgets.js";
import { createErrorBox, errorBanner, infoBanner, openDialog, runWithBusyButton } from "./ui.js";

const COUNT_LABELS = [
  ["sets", "ensemble(s)"], ["components", "composant(s)"], ["parameters", "paramètre(s)"], ["parameters_with_values", "paramètre(s) avec valeurs"],
  ["outputs", "sortie(s)"], ["curves", "courbe(s)"], ["runs", "calcul(s) dans l'historique"],
];

/** Dialogue d'export : choix des valeurs saisies et de l'historique des calculs, puis téléchargement du fichier JSON. */
export function openProjectExportDialog() {
  const valuesCheckbox = h("input", { type: "checkbox", id: "project-values", checked: true });
  const runsCheckbox = h("input", { type: "checkbox", id: "project-runs" });
  const downloadLink = h("a", { class: "button primary", download: "projet.guimodgms.json" }, icon("download", 16), " Télécharger le projet");
  const closeButton = h("button", { type: "button", class: "button" }, "Fermer");
  const refreshLink = () => downloadLink.setAttribute("href", api.projectExportUrl(valuesCheckbox.checked, runsCheckbox.checked));
  valuesCheckbox.addEventListener("change", refreshLink);
  runsCheckbox.addEventListener("change", refreshLink);
  refreshLink();
  const { close } = openDialog({
    title: "Enregistrer le projet",
    body: [
      h("p", { class: "muted" }, "Un seul fichier contient les ensembles, composants, paramètres, sorties et courbes. Il se recharge plus tard, ici ou sur un autre poste."),
      h("label", { class: "checkbox-row", for: "project-values" }, valuesCheckbox, "Inclure les valeurs saisies des paramètres"),
      h("label", { class: "checkbox-row", for: "project-runs" }, runsCheckbox, "Inclure l'historique des calculs terminés et leurs résultats (le fichier peut devenir volumineux)"),
      infoBanner("Les réglages de calcul (chemins de GAMS et du modèle) restent propres à ce poste et ne sont pas enregistrés."),
    ],
    footer: [closeButton, downloadLink],
  });
  closeButton.addEventListener("click", close);
  downloadLink.addEventListener("click", () => setTimeout(close, 400));
}

/** Résumé « n ensembles · m composants… » d'un dénombrement de projet. */
function summarizeCounts(counts) {
  return COUNT_LABELS.map(([key, label]) => `${counts[key]} ${label}`).join(" · ");
}

/** Dialogue de chargement : choix du fichier → aperçu (contenu du fichier, ce qui sera remplacé) → confirmation. */
export function openProjectImportDialog() {
  const errorBox = createErrorBox();
  const previewArea = h("div", { class: "stack-lg" });
  const fileInput = h("input", { id: "project-file", type: "file", accept: ".json,application/json", class: "input", style: { paddingTop: "7px" } });
  const closeButton = h("button", { type: "button", class: "button" }, "Fermer");
  const importButton = h("button", { type: "button", class: "button danger", disabled: true }, icon("upload", 16), " Remplacer le projet");
  let projectText = "";
  let preview = null;

  /** Affiche l'aperçu : contenu du fichier, contenu actuel qui sera perdu, erreurs bloquantes. */
  const renderPreview = () => {
    const blocked = preview.blocking_errors.length > 0;
    previewArea.replaceChildren(...[
      preview.file_counts ? h("div", { class: "project-summary" },
        h("b", null, "Contenu du fichier"),
        h("span", null, summarizeCounts(preview.file_counts)),
        preview.exported_at ? h("span", { class: "muted" }, `Enregistré le ${formatDateTime(preview.exported_at)}`) : null) : null,
      h("div", { class: "project-summary" }, h("b", null, "Projet actuel (sera remplacé)"), h("span", null, summarizeCounts(preview.current_counts))),
      blocked ? h("div", { class: "stack" }, preview.blocking_errors.map((message) => errorBanner(message)))
        : infoBanner("Le projet actuel sera entièrement remplacé par celui du fichier. Pensez à l'enregistrer avant si besoin.", "warning"),
    ].filter(Boolean));
    importButton.disabled = blocked;
  };

  fileInput.addEventListener("change", async () => {
    preview = null;
    importButton.disabled = true;
    previewArea.replaceChildren();
    errorBox.clear();
    const file = fileInput.files?.[0];
    if (!file) return;
    try {
      projectText = await file.text();
      preview = await api.previewProjectImport(projectText);
      renderPreview();
    } catch (error) {
      errorBox.show(error);
    }
  });

  const { close } = openDialog({
    title: "Charger un projet",
    wide: true,
    body: [
      h("div", { class: "field" }, h("label", { for: "project-file" }, "Fichier de projet (.json)"), fileInput,
        h("span", { class: "hint" }, "Rien n'est modifié tant que vous n'avez pas confirmé après l'aperçu.")),
      previewArea,
      errorBox.element,
    ],
    footer: [closeButton, importButton],
  });
  closeButton.addEventListener("click", close);
  importButton.addEventListener("click", async () => {
    const succeeded = await runWithBusyButton(importButton, errorBox, async () => {
      await api.importProject(projectText);
      void navigate("/", { replace: true }); // la page courante (composant, paramètre…) peut ne plus exister
      await reloadStudyAndRefreshViews();
    });
    if (succeeded) close();
  });
}
