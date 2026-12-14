// Enregistrer un composant dans un fichier XML (export) et charger un tel fichier (import avec aperçu).

import { api } from "../api.js";
import { h } from "../dom.js";
import { icon } from "../icons.js";
import { navigate } from "../router.js";
import { reloadStudyAndRefreshViews } from "../state.js";
import { createErrorBox, errorBanner, infoBanner, openDialog, runWithBusyButton } from "./ui.js";

const KIND_LABELS = { set: "Ensemble", component: "Composant", parameter: "Paramètre", output: "Sortie" };
const STATUS_BADGES = {
  new: { label: "Nouveau", tone: "success" },
  identical: { label: "Identique", tone: "info" },
  different: { label: "Différent", tone: "warning" },
  conflict: { label: "Conflit", tone: "danger" },
};

/** Tableau d'aperçu d'import : une ligne par élément avec son statut (nouveau / identique / différent / conflit). */
export function buildItemsTable(items, statusLabels = {}) {
  const rows = items.map((item) => {
    const badge = { ...STATUS_BADGES[item.status], label: statusLabels[item.status] ?? STATUS_BADGES[item.status].label };
    return h("tr", null,
      h("td", null, KIND_LABELS[item.kind]),
      h("td", null, h("code", null, item.name)),
      h("td", null, h("span", { class: `badge ${badge.tone}` }, badge.label)),
      h("td", { class: "wrap muted" }, item.detail));
  });
  return h("div", { class: "table-wrap" }, h("table", { class: "data-table" },
    h("thead", null, h("tr", null, h("th", null, "Type"), h("th", null, "Nom"), h("th", null, "Statut"), h("th", null, "Détail"))),
    h("tbody", null, rows)));
}

/**
 * Choix « conserver l'existant / remplacer » à afficher quand des éléments existent déjà avec un contenu différent.
 * `onChange` est appelé à chaque changement ; `overwriteIsBlocked()` indique si « remplacer » est impossible.
 */
export function buildPolicyFieldset({ overwriteBlockers, onChange }) {
  const blockersBox = h("div", { hidden: true, class: "stack" }, overwriteBlockers.map((message) => errorBanner(message)));
  const choice = (value, title, description, checked) =>
    h("label", { class: "policy-choice" },
      h("input", { type: "radio", name: "conflict-policy", value, checked }),
      h("span", null, h("b", null, title), h("br"), h("span", { class: "muted" }, description)));
  const element = h("fieldset", { class: "stack", style: { border: "none", padding: 0, margin: 0 } },
    h("legend", { style: { fontWeight: "600", marginBottom: "8px" } }, "Des éléments existent déjà avec un contenu différent"),
    choice("keep_existing", "Conserver l'existant", "Les éléments déjà présents ne sont pas modifiés ; seuls les nouveaux sont ajoutés.", true),
    choice("overwrite", "Remplacer par le fichier", "Les éléments différents sont mis à jour avec le contenu du fichier (les valeurs ne sont remplacées que si le fichier en contient).", false),
    blockersBox);
  const currentPolicy = () => element.querySelector('input[name="conflict-policy"]:checked')?.value ?? "keep_existing";
  const overwriteIsBlocked = () => currentPolicy() === "overwrite" && overwriteBlockers.length > 0;
  element.addEventListener("change", () => {
    blockersBox.toggleAttribute("hidden", !overwriteIsBlocked());
    onChange?.();
  });
  return { element, currentPolicy, overwriteIsBlocked };
}

/** Dialogue d'export : choix d'inclure les valeurs saisies, puis téléchargement du fichier XML. */
export function openExportDialog(component) {
  const includeValuesCheckbox = h("input", { type: "checkbox", id: "export-values", checked: true });
  const downloadLink = h("a", { class: "button primary", download: `${component.name}.xml`, href: api.componentExportUrl(component.name, true) },
    icon("download", 16), " Télécharger le fichier XML");
  const cancelButton = h("button", { type: "button", class: "button" }, "Fermer");
  includeValuesCheckbox.addEventListener("change", () => {
    downloadLink.setAttribute("href", api.componentExportUrl(component.name, includeValuesCheckbox.checked));
  });
  const { close } = openDialog({
    title: `Exporter « ${component.label} »`,
    body: [
      h("p", { class: "muted" }, "Le fichier contient le composant, ses paramètres et ses sorties, ainsi que les ensembles (et leurs parents) dont ils dépendent."),
      h("label", { class: "checkbox-row", for: "export-values" }, includeValuesCheckbox, "Inclure les valeurs saisies des paramètres"),
    ],
    footer: [cancelButton, downloadLink],
  });
  cancelButton.addEventListener("click", close);
  // Le téléchargement est lancé par le navigateur : on referme le dialogue juste après le clic.
  downloadLink.addEventListener("click", () => setTimeout(close, 300));
}

/** Dialogue d'import : choix du fichier → aperçu de ce qui sera créé/ignoré/remplacé → confirmation. */
export function openImportDialog() {
  const errorBox = createErrorBox();
  const previewArea = h("div", { class: "stack-lg" });
  const fileInput = h("input", { id: "component-file", type: "file", accept: ".xml,application/xml,text/xml", class: "input", style: { paddingTop: "7px" } });
  const cancelButton = h("button", { type: "button", class: "button" }, "Fermer");
  const importButton = h("button", { type: "button", class: "button primary", disabled: true }, icon("upload", 16), " Importer");
  let xmlText = "";
  let preview = null;

  let policyControl = null;
  const selectedPolicy = () => policyControl?.currentPolicy() ?? "keep_existing";

  /** Active le bouton d'import seulement si le fichier est importable avec la politique choisie. */
  const refreshImportButton = () => {
    importButton.disabled = !preview || preview.blocking_errors.length > 0 || (policyControl?.overwriteIsBlocked() ?? false);
  };

  /** Affiche l'aperçu : résumé, tableau des éléments, erreurs bloquantes et choix de politique. */
  const renderPreview = () => {
    const statusCount = (status) => preview.items.filter((item) => item.status === status).length;
    policyControl = preview.blocking_errors.length === 0 && preview.has_differences
      ? buildPolicyFieldset({ overwriteBlockers: preview.overwrite_blockers, onChange: refreshImportButton })
      : null;
    previewArea.replaceChildren(...[
      h("div", { class: "exchange-summary" },
        h("b", null, preview.component_label), h("code", null, preview.component_name),
        h("span", { class: "badge" }, preview.includes_values ? "avec valeurs" : "sans valeurs"),
        h("span", { class: "muted" }, `${statusCount("new")} nouveau(x) · ${statusCount("identical")} identique(s) · ${statusCount("different")} différent(s)`)),
      buildItemsTable(preview.items),
      preview.blocking_errors.length > 0 ? h("div", { class: "stack" }, preview.blocking_errors.map((message) => errorBanner(message))) : null,
      policyControl?.element,
    ].filter(Boolean));
    refreshImportButton();
  };

  fileInput.addEventListener("change", async () => {
    preview = null;
    importButton.disabled = true;
    previewArea.replaceChildren();
    errorBox.clear();
    const file = fileInput.files?.[0];
    if (!file) return;
    try {
      xmlText = await file.text();
      preview = await api.previewComponentImport(xmlText);
      renderPreview();
    } catch (error) {
      errorBox.show(error);
    }
  });

  /** Affiche le bilan après un import réussi, avec un lien vers le composant. */
  const renderResult = (result) => {
    const countOf = (list) => list.length;
    previewArea.replaceChildren(
      infoBanner([h("b", null, "Import terminé. "), `${countOf(result.created)} créé(s), ${countOf(result.updated)} mis à jour, ${countOf(result.unchanged)} inchangé(s).`], "info"),
      h("a", { class: "button primary", href: `/components/${encodeURIComponent(result.component_name)}`, onClick: () => close() }, "Ouvrir le composant"));
    importButton.hidden = true;
    fileInput.disabled = true;
  };

  const { close } = openDialog({
    title: "Importer un composant (XML)",
    wide: true,
    body: [
      h("div", { class: "field" }, h("label", { for: "component-file" }, "Fichier de composant (.xml)"), fileInput,
        h("span", { class: "hint" }, "Rien n'est modifié tant que vous n'avez pas confirmé après l'aperçu.")),
      previewArea,
      errorBox.element,
    ],
    footer: [cancelButton, importButton],
  });
  cancelButton.addEventListener("click", close);
  importButton.addEventListener("click", async () => {
    await runWithBusyButton(importButton, errorBox, async () => {
      const result = await api.importComponent(xmlText, selectedPolicy());
      await reloadStudyAndRefreshViews();
      renderResult(result);
    });
  });
}
