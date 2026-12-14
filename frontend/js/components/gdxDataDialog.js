// Import de DONNÉES depuis un GDX : remplit les éléments des ensembles et les valeurs des paramètres / sorties
// que le modèle déclare déjà. Rien n'est créé ni modifié dans la structure (voir gdxDialogs.js pour l'import de modèle).

import { api, encodeFileToBase64 } from "../api.js";
import { h } from "../dom.js";
import { icon } from "../icons.js";
import { reloadStudyAndRefreshViews } from "../state.js";
import { buildItemsTable } from "./componentExchangeDialogs.js";
import { createErrorBox, errorBanner, field, infoBanner, openDialog, runWithBusyButton, selectElement } from "./ui.js";

const PREVIEW_DELAY_MILLISECONDS = 350;
const DATA_STATUS_LABELS = { new: "À charger", different: "Sera mis à jour", identical: "Déjà à jour", conflict: "Refusé" };
const ELEMENT_POLICY_OPTIONS = [
  { value: "merge", label: "Ajouter aux éléments existants" },
  { value: "replace", label: "Remplacer les éléments existants" },
];
const VALUE_POLICY_OPTIONS = [
  { value: "replace", label: "Remplacer les valeurs existantes" },
  { value: "merge", label: "Compléter (le fichier écrase seulement les cases communes)" },
];
const KIND_LABELS = { parameter: "Paramètre", variable: "Variable" };
const STUDY_KIND_LABELS = { parameter: "paramètre", output: "sortie" };

/** Dialogue d'import de données : choisir les ensembles et symboles du fichier à charger dans le modèle existant. */
export function openGdxDataImportDialog() {
  const errorBox = createErrorBox();
  const content = h("div", { class: "stack-lg" });
  const fileInput = h("input", { id: "gdx-data-file", type: "file", accept: ".gdx", class: "input", style: { paddingTop: "7px" } });
  const closeButton = h("button", { type: "button", class: "button" }, "Fermer");
  const importButton = h("button", { type: "button", class: "button primary", disabled: true }, icon("upload", 16), " Charger les données");
  const previewArea = h("div", { class: "stack-lg", "aria-live": "polite" });

  let gdxBase64 = "";
  let fileName = "";
  let inspection = null;
  let preview = null;
  let previewTimer = null;
  let previewToken = 0;
  const selectedSets = new Set();
  const selectedSymbols = new Set();
  const setCheckboxes = new Map(); // nom -> case à cocher
  const elementsPolicySelect = selectElement({ id: "gdx-data-elements-policy", options: ELEMENT_POLICY_OPTIONS, value: "merge", onChange: () => schedulePreview() });
  const valuesPolicySelect = selectElement({ id: "gdx-data-values-policy", options: VALUE_POLICY_OPTIONS, value: "replace", onChange: () => schedulePreview() });

  const buildSelection = () => ({
    set_names: [...selectedSets], symbol_names: [...selectedSymbols],
    elements_policy: elementsPolicySelect.value, values_policy: valuesPolicySelect.value,
  });

  const renderPreview = () => {
    if (selectedSets.size + selectedSymbols.size === 0) {
      previewArea.replaceChildren(h("p", { class: "muted" }, "Cochez au moins un ensemble, paramètre ou variable pour voir ce qui sera chargé."));
      importButton.disabled = true;
      return;
    }
    previewArea.replaceChildren(
      h("h3", null, "Ce qui sera chargé"),
      buildItemsTable(preview.items, DATA_STATUS_LABELS),
      preview.blocking_errors.length > 0 ? h("div", { class: "stack" }, preview.blocking_errors.map((message) => errorBanner(message))) : null);
    importButton.disabled = preview.blocking_errors.length > 0;
  };

  const schedulePreview = () => {
    preview = null;
    importButton.disabled = true;
    clearTimeout(previewTimer);
    if (selectedSets.size + selectedSymbols.size === 0) return renderPreview();
    previewTimer = setTimeout(async () => {
      const token = ++previewToken;
      try {
        const result = await api.previewGdxDataImport(gdxBase64, buildSelection());
        if (token !== previewToken) return; // une sélection plus récente a pris le relais
        preview = result;
        errorBox.clear();
        renderPreview();
      } catch (error) {
        if (token === previewToken) errorBox.show(error);
      }
    }, PREVIEW_DELAY_MILLISECONDS);
  };

  /** Coche ou décoche un ensemble (sans lancer d'aperçu : l'appelant s'en charge). */
  const setSetChecked = (setName, checked) => {
    const checkbox = setCheckboxes.get(setName);
    if (!checkbox || checkbox.disabled) return;
    checkbox.checked = checked;
    if (checked) selectedSets.add(setName); else selectedSets.delete(setName);
  };

  // ------------------------------------------------------------ ensembles

  const buildSetsSection = () => {
    const rows = inspection.sets.map((setInfo) => {
      const checkbox = h("input", { type: "checkbox", disabled: !setInfo.exists_in_study, "aria-label": `Charger les éléments de ${setInfo.name}`,
        onChange: (event) => { setSetChecked(setInfo.name, event.target.checked); schedulePreview(); } });
      setCheckboxes.set(setInfo.name, checkbox);
      return h("tr", null,
        h("td", null, checkbox),
        h("td", null, h("code", null, setInfo.name), setInfo.dimension > 1 ? [" ", h("span", { class: "badge info", title: "Ensemble multidimensionnel" }, `${setInfo.dimension}D`)] : null),
        h("td", { class: "number" }, String(setInfo.element_count)),
        h("td", null, setInfo.exists_in_study ? h("span", { class: "badge success" }, "dans le modèle") : h("span", { class: "muted" }, "absent du modèle : importez d'abord le modèle")));
    });
    return h("section", { class: "gdx-section" },
      h("h3", null, `Ensembles (${inspection.sets.length})`),
      inspection.sets.length === 0 ? h("p", { class: "muted" }, "Aucun ensemble dans ce fichier.")
        : h("div", { class: "table-wrap" }, h("table", { class: "data-table gdx-table" },
          h("thead", null, h("tr", null, h("th", null, "Charger"), h("th", null, "Nom"), h("th", { class: "number" }, "Éléments / n-uplets"), h("th", null, "Modèle"))),
          h("tbody", null, rows))));
  };

  // ------------------------------------------------------------ paramètres, séries et variables

  const buildSymbolsSection = () => {
    const rows = [];
    const symbolCheckboxes = [];
    inspection.symbols.forEach((symbolInfo) => {
      const available = Boolean(symbolInfo.exists_in_study_as);
      const checkbox = h("input", { type: "checkbox", disabled: !available, "aria-label": `Charger les valeurs de ${symbolInfo.name}`, onChange: (event) => {
        if (event.target.checked) {
          selectedSymbols.add(symbolInfo.name);
          // Les valeurs ne se chargent que sur des éléments connus : on ajoute les ensembles dont dépend le symbole.
          symbolInfo.domain_names.filter((name) => name !== "*").forEach((name) => setSetChecked(name, true));
        } else selectedSymbols.delete(symbolInfo.name);
        schedulePreview();
      } });
      symbolCheckboxes.push({ checkbox, available });
      rows.push(h("tr", null,
        h("td", null, checkbox),
        h("td", { class: "wrap" }, h("code", null, symbolInfo.name), symbolInfo.description ? h("div", { class: "muted tab-note" }, symbolInfo.description) : null),
        h("td", null, h("span", { class: "badge" }, KIND_LABELS[symbolInfo.kind] ?? symbolInfo.kind)),
        h("td", null, symbolInfo.domain_names.length === 0 ? h("span", { class: "muted" }, "scalaire") : symbolInfo.domain_names.map((name, position) => [position > 0 ? ", " : "", h("code", null, name)])),
        h("td", { class: "number" }, String(symbolInfo.record_count)),
        h("td", null, available
          ? h("span", { class: "badge success" }, `${STUDY_KIND_LABELS[symbolInfo.exists_in_study_as] ?? symbolInfo.exists_in_study_as} du modèle`)
          : h("span", { class: "muted" }, "absent du modèle : importez d'abord le modèle"))));
    });
    /** Coche (ou décoche) tout ce que le modèle sait recevoir : ensembles et symboles déclarés. */
    const setAllChecked = (checked) => {
      inspection.sets.forEach((setInfo) => setSetChecked(setInfo.name, checked));
      inspection.symbols.forEach((symbolInfo, position) => {
        const { checkbox, available } = symbolCheckboxes[position];
        if (!available) return;
        checkbox.checked = checked;
        if (checked) selectedSymbols.add(symbolInfo.name); else selectedSymbols.delete(symbolInfo.name);
      });
      schedulePreview();
    };
    return h("section", { class: "gdx-section" },
      h("h3", null, `Paramètres, séries temporelles et variables (${inspection.symbols.length})`),
      h("div", { class: "gdx-toolbar" },
        h("button", { type: "button", class: "button", id: "gdx-data-check-all", onClick: () => setAllChecked(true) }, "Tout cocher (ce que le modèle déclare)"),
        h("button", { type: "button", class: "button", onClick: () => setAllChecked(false) }, "Tout décocher")),
      inspection.symbols.length === 0 ? h("p", { class: "muted" }, "Aucun paramètre ni variable dans ce fichier.")
        : h("div", { class: "table-wrap" }, h("table", { class: "data-table gdx-table" },
          h("thead", null, h("tr", null, h("th", null, "Charger"), h("th", null, "Nom"), h("th", null, "Type"), h("th", null, "Ensembles"), h("th", { class: "number" }, "Valeurs"), h("th", null, "Modèle"))),
          h("tbody", null, rows))),
      h("p", { class: "muted tab-note" }, "Une variable du modèle déclarée comme sortie reçoit ses valeurs dans un calcul « Import GDX » consultable dans la page Calculs."));
  };

  const buildPoliciesSection = () => h("section", { class: "gdx-section" },
    h("h3", null, "Si des données existent déjà"),
    h("div", { class: "gdx-toolbar" },
      field({ id: "gdx-data-elements-policy", label: "Éléments des ensembles", control: elementsPolicySelect }),
      field({ id: "gdx-data-values-policy", label: "Valeurs des paramètres", control: valuesPolicySelect })));

  // ------------------------------------------------------------ chargement du fichier

  fileInput.addEventListener("change", async () => {
    errorBox.clear();
    content.replaceChildren();
    previewArea.replaceChildren();
    selectedSets.clear(); selectedSymbols.clear(); setCheckboxes.clear();
    preview = null; inspection = null; importButton.disabled = true; importButton.hidden = false;
    const file = fileInput.files?.[0];
    if (!file) return;
    try {
      fileName = file.name;
      gdxBase64 = await encodeFileToBase64(file);
      inspection = await api.inspectGdx(gdxBase64);
      content.replaceChildren(buildSetsSection(), buildSymbolsSection(), buildPoliciesSection(), previewArea);
      renderPreview();
    } catch (error) {
      errorBox.show(error);
    }
  });

  const { close } = openDialog({
    title: "Importer des données depuis un GDX",
    wide: "xl",
    body: [
      h("div", { class: "field" }, h("label", { for: "gdx-data-file" }, "Fichier GDX"), fileInput,
        h("span", { class: "hint" }, "Remplit les éléments des ensembles et les valeurs des paramètres, séries temporelles et sorties déjà déclarés dans le modèle. "
          + "La structure n'est jamais modifiée ; pour déclarer de nouveaux éléments, utilisez « Importer un modèle (GDX) ».")),
      content,
      errorBox.element,
    ],
    footer: [closeButton, importButton],
    onClose: () => clearTimeout(previewTimer),
  });
  closeButton.addEventListener("click", close);
  importButton.addEventListener("click", async () => {
    await runWithBusyButton(importButton, errorBox, async () => {
      const result = await api.importGdxData(gdxBase64, buildSelection(), fileName);
      await reloadStudyAndRefreshViews();
      content.replaceChildren(
        infoBanner([h("b", null, "Données chargées. "), `${result.updated.length + result.created.length} élément(s) mis à jour, ${result.unchanged.length} déjà à jour.`]),
        h("div", { class: "page-actions" },
          h("a", { class: "button primary", href: "/", onClick: () => close() }, "Voir les composants"),
          result.run_id ? h("a", { class: "button", href: `/runs/${result.run_id}`, onClick: () => close() }, "Voir les valeurs de sortie importées") : null));
      importButton.hidden = true;
      fileInput.disabled = true;
    });
  });
}
