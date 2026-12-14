// Fichiers GDX : produire un GDX avec les données de l'étude, ou lire un GDX pour en déclarer le modèle (structure, sans valeurs).
// L'import de données (valeurs) est dans gdxDataDialog.js.

import { api, encodeFileToBase64 } from "../api.js";
import { componentTreeOptions } from "../componentTree.js";
import { h } from "../dom.js";
import { icon } from "../icons.js";
import { reloadStudyAndRefreshViews, state } from "../state.js";
import { slugifyToIdentifier } from "../text.js";
import { buildItemsTable, buildPolicyFieldset } from "./componentExchangeDialogs.js";
import { formatDateTime } from "./runWidgets.js";
import { createErrorBox, errorBanner, field, infoBanner, openDialog, runWithBusyButton, selectElement } from "./ui.js";

const PREVIEW_DELAY_MILLISECONDS = 350;
const ROLE_OPTIONS = [{ value: "parameter", label: "Paramètre d'entrée" }, { value: "output", label: "Sortie (résultat)" }];

// ---------------------------------------------------------------------- export

/** Dialogue d'export : le GDX contient tous les ensembles et paramètres ; on peut y ajouter les sorties d'un calcul. */
export async function openGdxExportDialog() {
  let runs = [];
  try { runs = (await api.listRuns()).filter((run) => run.status === "succeeded"); } catch { /* export possible sans les calculs */ }
  const runSelectElement = selectElement({
    id: "gdx-export-run",
    options: [{ value: "", label: "Sans résultats (ensembles et paramètres seulement)" },
      ...runs.map((run) => ({ value: run.run_id, label: `${run.label} · ${formatDateTime(run.created_at)}` }))],
    value: runs[0]?.run_id ?? "",
  });
  const downloadLink = h("a", { class: "button primary", download: "etude.gdx", href: api.gdxExportUrl(runSelectElement.value) },
    icon("download", 16), " Télécharger le fichier GDX");
  runSelectElement.addEventListener("change", () => downloadLink.setAttribute("href", api.gdxExportUrl(runSelectElement.value)));
  const closeButton = h("button", { type: "button", class: "button" }, "Fermer");
  const { close } = openDialog({
    title: "Exporter l'étude en GDX",
    body: [
      h("p", { class: "muted" }, "Le fichier contient tous les ensembles (sous-ensembles compris) et tous les paramètres avec leurs valeurs saisies. Les sorties d'un calcul peuvent être ajoutées sous forme de variables."),
      field({ id: "gdx-export-run", label: "Résultats à inclure", control: runSelectElement }),
      infoBanner("Nécessite la bibliothèque GAMS Transfer : py -m pip install gamsapi[transfer]"),
    ],
    footer: [closeButton, downloadLink],
  });
  closeButton.addEventListener("click", close);
  downloadLink.addEventListener("click", () => setTimeout(close, 400));
}

// ---------------------------------------------------------------------- import

/**
 * Dialogue d'import de MODÈLE : choisir les ensembles, paramètres et variables à déclarer, leur rôle et leur composant.
 * Aucune valeur n'est lue ; les ensembles sont créés vides (sauf option) : le remplissage se fait avec l'import de données.
 */
export function openGdxModelImportDialog() {
  const errorBox = createErrorBox();
  const content = h("div", { class: "stack-lg" });
  const fileInput = h("input", { id: "gdx-file", type: "file", accept: ".gdx", class: "input", style: { paddingTop: "7px" } });
  const closeButton = h("button", { type: "button", class: "button" }, "Fermer");
  const importButton = h("button", { type: "button", class: "button primary", disabled: true }, icon("upload", 16), " Déclarer la sélection dans le modèle");
  const includeElementsCheckbox = h("input", { id: "gdx-include-elements", type: "checkbox", onChange: () => schedulePreview() });

  let gdxBase64 = "";
  let inspection = null;
  const selectedSets = new Map(); // nom -> { isTimeAxis, useUniverse, dimensionNames (ensemble multidimensionnel) }
  const selectedSymbols = new Map(); // nom -> { role, componentName, dimensionNames }
  const newComponents = []; // composants créés pour l'occasion : { name, label, parent_component_name }
  let defaultComponentName = "";
  let policyControl = null;
  let preview = null;
  let previewTimer = null;
  let previewToken = 0;
  const componentSelects = []; // sélecteurs à rafraîchir quand on ajoute un composant
  const previewArea = h("div", { class: "stack-lg", "aria-live": "polite" });

  /** Composants proposés comme destination : ceux de l'étude et ceux créés dans ce dialogue. */
  const allComponents = () => [...state.study.components, ...newComponents];
  const componentOptions = () => [{ value: "", label: "— non rattaché —" }, ...componentTreeOptions(allComponents())];

  /** Remplace les options d'un sélecteur de composant en gardant sa valeur. */
  const refreshComponentSelect = (select) => {
    const current = select.value;
    select.replaceChildren(...componentOptions().map((option) => h("option", { value: option.value }, option.label)));
    select.value = allComponents().some((c) => c.name === current) ? current : "";
  };

  const buildSelection = () => ({
    sets: [...selectedSets].map(([name, choice]) => ({
      name, is_time_axis: choice.isTimeAxis, use_universe: choice.useUniverse, dimension_set_names: choice.dimensionNames ?? null,
    })),
    symbols: [...selectedSymbols].map(([name, choice]) => ({
      name, role: choice.role, component_name: choice.componentName || null, dimension_set_names: choice.dimensionNames,
    })),
    new_components: newComponents,
    conflict_policy: policyControl?.currentPolicy() ?? "keep_existing",
    include_set_elements: includeElementsCheckbox.checked,
  });

  // ------------------------------------------------------------ aperçu (déclenché à chaque changement, avec délai)

  const refreshImportButton = () => {
    importButton.disabled = !preview || preview.blocking_errors.length > 0 || (policyControl?.overwriteIsBlocked() ?? false);
  };

  const renderPreview = () => {
    const hasSelection = selectedSets.size + selectedSymbols.size > 0;
    if (!hasSelection) {
      policyControl = null;
      previewArea.replaceChildren(h("p", { class: "muted" }, "Cochez au moins un ensemble, paramètre ou variable pour voir ce qui sera déclaré dans le modèle."));
      return refreshImportButton();
    }
    policyControl = preview.blocking_errors.length === 0 && preview.has_differences
      ? buildPolicyFieldset({ overwriteBlockers: preview.overwrite_blockers, onChange: refreshImportButton })
      : null;
    previewArea.replaceChildren(...[
      h("h3", null, "Ce qui sera déclaré dans le modèle"),
      buildItemsTable(preview.items),
      preview.blocking_errors.length > 0 ? h("div", { class: "stack" }, preview.blocking_errors.map((message) => errorBanner(message))) : null,
      policyControl?.element,
    ].filter(Boolean));
    refreshImportButton();
  };

  const schedulePreview = () => {
    preview = null;
    importButton.disabled = true;
    clearTimeout(previewTimer);
    if (selectedSets.size + selectedSymbols.size === 0) return renderPreview();
    previewTimer = setTimeout(async () => {
      const token = ++previewToken;
      try {
        const result = await api.previewGdxModelImport(gdxBase64, buildSelection());
        if (token !== previewToken) return; // une sélection plus récente a pris le relais
        preview = result;
        errorBox.clear();
        renderPreview();
      } catch (error) {
        if (token === previewToken) errorBox.show(error);
      }
    }, PREVIEW_DELAY_MILLISECONDS);
  };

  // ------------------------------------------------------------ ensembles

  const buildSetsSection = () => {
    const rows = inspection.sets.map((setInfo) => {
      const isRelation = setInfo.dimension > 1;
      const currentChoice = () => selectedSets.get(setInfo.name);
      const timeAxisCheckbox = isRelation ? null : h("input", { type: "checkbox", disabled: true, "aria-label": `${setInfo.name} est un axe de temps`,
        onChange: (event) => { currentChoice().isTimeAxis = event.target.checked; schedulePreview(); } });
      const universeCheckbox = isRelation ? null : h("input", { type: "checkbox", disabled: true, "aria-label": `Définir ${setInfo.name} sur l'ensemble universel`,
        onChange: (event) => { currentChoice().useUniverse = event.target.checked; schedulePreview(); } });
      // Pour une relation : une case par dimension ; une saisie d'ensemble est proposée quand le domaine n'est pas typé (« * »).
      const dimensionInputs = isRelation ? setInfo.domain_names.map((domainName, position) =>
        domainName === "*"
          ? h("input", { class: "input", list: "gdx-set-names", value: `${setInfo.name}_dim${position + 1}`, "aria-label": `Ensemble pour la dimension ${position + 1} de ${setInfo.name}`,
              title: "Nom d'un ensemble existant, ou d'un nouvel ensemble créé à partir des éléments du fichier",
              onInput: () => { if (currentChoice()) { currentChoice().dimensionNames[position] = dimensionInputs[position].value.trim(); schedulePreview(); } } })
          : h("code", null, domainName)) : [];
      const checkbox = h("input", { type: "checkbox", "aria-label": `Importer l'ensemble ${setInfo.name}`, onChange: (event) => {
        if (event.target.checked) {
          selectedSets.set(setInfo.name, {
            isTimeAxis: timeAxisCheckbox?.checked ?? false, useUniverse: universeCheckbox?.checked ?? false,
            dimensionNames: isRelation ? dimensionInputs.map((input, position) => (input.tagName === "INPUT" ? input.value.trim() : setInfo.domain_names[position])) : null,
          });
        } else selectedSets.delete(setInfo.name);
        if (timeAxisCheckbox) timeAxisCheckbox.disabled = !event.target.checked;
        if (universeCheckbox) universeCheckbox.disabled = !event.target.checked;
        schedulePreview();
      } });
      const domainCell = isRelation
        ? h("div", { class: "gdx-dim-inputs" }, dimensionInputs)
        : [setInfo.parent_name === "*" ? h("span", { class: "muted" }, "universel") : h("code", null, setInfo.parent_name),
           setInfo.parent_problem ? h("div", { class: "numeric-warning tab-note", role: "note" }, `Repli sur l'ensemble universel : ${setInfo.parent_problem}.`) : null];
      return h("tr", null,
        h("td", null, checkbox),
        h("td", null, h("code", null, setInfo.name), isRelation ? [" ", h("span", { class: "badge info", title: "Ensemble multidimensionnel" }, `${setInfo.dimension}D`)] : null),
        h("td", { class: "wrap muted" }, setInfo.description),
        h("td", { class: "wrap" }, domainCell),
        h("td", { class: "number" }, String(setInfo.element_count)),
        h("td", null, setInfo.exists_in_study ? h("span", { class: "badge warning" }, "existe déjà") : null),
        h("td", null, timeAxisCheckbox), h("td", null, universeCheckbox));
    });
    return h("section", { class: "gdx-section" },
      h("h3", null, `Ensembles (${inspection.sets.length})`),
      h("p", { class: "muted tab-note" }, "Les ensembles dont dépendent les paramètres choisis sont ajoutés automatiquement ; cochez-les ici pour les importer seuls ou marquer un axe de temps. "
        + "Un ensemble dont le domaine est introuvable, cyclique ou égal à lui-même est défini sur l'ensemble universel ; « Univers » force ce choix pour n'importe quel ensemble."),
      inspection.sets.length === 0 ? h("p", { class: "muted" }, "Aucun ensemble dans ce fichier.")
        : h("div", { class: "table-wrap" }, h("table", { class: "data-table gdx-table" },
          h("thead", null, h("tr", null, h("th", null, "Importer"), h("th", null, "Nom"), h("th", null, "Description"), h("th", null, "Parent / dimensions"),
            h("th", { class: "number" }, "Éléments / n-uplets"), h("th", null, ""), h("th", null, "Axe de temps"), h("th", null, "Univers"))),
          h("tbody", null, rows))));
  };

  // ------------------------------------------------------------ paramètres et variables

  const buildSymbolRow = (symbolInfo) => {
    const dimensionInputs = symbolInfo.domain_names.map((domainName, position) =>
      domainName === "*"
        ? h("input", { class: "input", list: "gdx-set-names", value: `${symbolInfo.name}_dim${position + 1}`, "aria-label": `Ensemble pour la dimension ${position + 1} de ${symbolInfo.name}`,
            title: "Nom d'un ensemble existant, ou d'un nouvel ensemble créé à partir des éléments du fichier",
            onInput: () => { const choice = selectedSymbols.get(symbolInfo.name); if (choice) { choice.dimensionNames[position] = dimensionInputs[position].value.trim(); schedulePreview(); } } })
        : h("code", null, domainName));
    const roleSelect = selectElement({ id: `role-${symbolInfo.name}`, options: ROLE_OPTIONS, value: symbolInfo.suggested_role, ariaLabel: `Rôle de ${symbolInfo.name}`,
      onChange: (value) => { const choice = selectedSymbols.get(symbolInfo.name); if (choice) { choice.role = value; schedulePreview(); } } });
    const componentSelect = selectElement({ id: `component-${symbolInfo.name}`, options: componentOptions(), value: "", ariaLabel: `Composant de ${symbolInfo.name}`,
      onChange: (value) => { const choice = selectedSymbols.get(symbolInfo.name); if (choice) { choice.componentName = value; schedulePreview(); } } });
    componentSelects.push(componentSelect);
    const checkbox = h("input", { type: "checkbox", "aria-label": `Importer ${symbolInfo.name}`, onChange: (event) => {
      if (event.target.checked) {
        componentSelect.value = defaultComponentName;
        selectedSymbols.set(symbolInfo.name, { role: roleSelect.value, componentName: componentSelect.value,
          dimensionNames: dimensionInputs.map((input, position) => (input.tagName === "INPUT" ? input.value.trim() : symbolInfo.domain_names[position])) });
      } else selectedSymbols.delete(symbolInfo.name);
      schedulePreview();
    } });
    const row = h("tr", null,
      h("td", null, checkbox),
      h("td", { class: "wrap" }, h("code", null, symbolInfo.name), symbolInfo.description ? h("div", { class: "muted tab-note" }, symbolInfo.description) : null),
      h("td", null, h("span", { class: "badge" }, symbolInfo.kind === "variable" ? "Variable" : "Paramètre"),
        symbolInfo.exists_in_study_as ? [" ", h("span", { class: "badge warning" }, "existe déjà")] : null),
      h("td", null, h("div", { class: "gdx-dim-inputs" }, dimensionInputs.length === 0 ? h("span", { class: "muted" }, "scalaire") : dimensionInputs)),
      h("td", { class: "number" }, String(symbolInfo.record_count)),
      h("td", null, roleSelect), h("td", null, componentSelect));
    return { row, checkbox, componentSelect, checkboxChange: () => checkbox.dispatchEvent(new Event("change")) };
  };

  const buildSymbolsSection = () => {
    const symbolRows = inspection.symbols.map(buildSymbolRow);
    const defaultSelect = selectElement({ id: "gdx-default-component", options: componentOptions(), value: "", ariaLabel: "Composant de destination par défaut",
      onChange: (value) => { defaultComponentName = value; } });
    componentSelects.push(defaultSelect);

    // --- Filtres : texte, ensemble sur lequel le symbole est défini, nature (paramètre / variable).
    const SCALAR_FILTER = "\u0000scalar";
    const filter = { text: "", setName: "", kind: "" };
    const symbolCountBySet = new Map();
    inspection.symbols.forEach((symbolInfo) => new Set(symbolInfo.domain_names.filter((name) => name !== "*"))
      .forEach((name) => symbolCountBySet.set(name, (symbolCountBySet.get(name) ?? 0) + 1)));
    const scalarCount = inspection.symbols.filter((symbolInfo) => symbolInfo.domain_names.length === 0).length;
    const setFilterOptions = [
      { value: "", label: "Tous les ensembles" },
      ...(scalarCount > 0 ? [{ value: SCALAR_FILTER, label: `Sans dimension (scalaires) · ${scalarCount}` }] : []),
      ...[...symbolCountBySet].sort(([a], [b]) => a.localeCompare(b)).map(([name, count]) => ({ value: name, label: `${name} · ${count}` })),
    ];
    const visibleCountLabel = h("span", { class: "muted", role: "status", "aria-live": "polite" });
    const isVisible = (symbolInfo) => {
      const textMatches = !filter.text || `${symbolInfo.name} ${symbolInfo.description}`.toLowerCase().includes(filter.text);
      const setMatches = !filter.setName || (filter.setName === SCALAR_FILTER ? symbolInfo.domain_names.length === 0 : symbolInfo.domain_names.includes(filter.setName));
      return textMatches && setMatches && (!filter.kind || symbolInfo.kind === filter.kind);
    };
    const applyFilter = () => {
      let visibleCount = 0;
      symbolRows.forEach(({ row }, position) => {
        const visible = isVisible(inspection.symbols[position]);
        row.hidden = !visible;
        if (visible) visibleCount += 1;
      });
      visibleCountLabel.textContent = `${visibleCount} affiché(s) sur ${inspection.symbols.length}`;
    };
    const searchInput = h("input", { id: "gdx-filter-text", class: "input", type: "search", placeholder: "Nom ou description", autocomplete: "off",
      onInput: (event) => { filter.text = event.target.value.trim().toLowerCase(); applyFilter(); } });
    const setFilterSelect = selectElement({ id: "gdx-filter-set", options: setFilterOptions, value: "", ariaLabel: "Filtrer par ensemble",
      onChange: (value) => { filter.setName = value; applyFilter(); } });
    const kindFilterSelect = selectElement({ id: "gdx-filter-kind", ariaLabel: "Filtrer par nature", value: "",
      options: [{ value: "", label: "Paramètres et variables" }, { value: "parameter", label: "Paramètres" }, { value: "variable", label: "Variables" }],
      onChange: (value) => { filter.kind = value; applyFilter(); } });

    const applyButton = h("button", { type: "button", class: "button", onClick: () => {
      symbolRows.forEach(({ checkbox, componentSelect, row }, position) => {
        if (!checkbox.checked || row.hidden) return;
        componentSelect.value = defaultSelect.value;
        selectedSymbols.get(inspection.symbols[position].name).componentName = defaultSelect.value;
      });
      schedulePreview();
    } }, "Appliquer aux symboles cochés affichés");
    /** Coche ou décoche les symboles actuellement affichés (ceux que le filtre masque ne changent pas). */
    const setVisibleChecked = (checked) => symbolRows.forEach(({ row, checkbox, checkboxChange }) => {
      if (!row.hidden && checkbox.checked !== checked) { checkbox.checked = checked; checkboxChange(); }
    });
    const unsupportedList = inspection.unsupported.length === 0 ? null
      : h("details", null, h("summary", { class: "muted" }, `${inspection.unsupported.length} symbole(s) non importable(s)`),
          h("ul", null, inspection.unsupported.map((symbol) => h("li", null, h("code", null, symbol.name), ` — ${symbol.reason}`))));
    const section = h("section", { class: "gdx-section" },
      h("h3", null, `Paramètres et variables (${inspection.symbols.length})`),
      h("div", { class: "gdx-toolbar", role: "search", "aria-label": "Filtrer les symboles" },
        field({ id: "gdx-filter-text", label: "Rechercher", control: searchInput }),
        field({ id: "gdx-filter-set", label: "Défini sur l'ensemble", control: setFilterSelect }),
        field({ id: "gdx-filter-kind", label: "Nature", control: kindFilterSelect }),
        visibleCountLabel),
      h("div", { class: "gdx-toolbar" },
        h("button", { type: "button", class: "button", onClick: () => setVisibleChecked(true) }, "Cocher les symboles affichés"),
        h("button", { type: "button", class: "button", onClick: () => setVisibleChecked(false) }, "Décocher les symboles affichés"),
        field({ id: "gdx-default-component", label: "Composant de destination", control: defaultSelect }), applyButton),
      inspection.symbols.length === 0 ? h("p", { class: "muted" }, "Aucun paramètre ni variable dans ce fichier.")
        : h("div", { class: "table-wrap" }, h("table", { class: "data-table gdx-table" },
          h("thead", null, h("tr", null, h("th", null, "Importer"), h("th", null, "Nom"), h("th", null, "Type"), h("th", null, "Ensembles"), h("th", { class: "number" }, "Enregistrements"), h("th", null, "Rôle"), h("th", null, "Composant"))),
          h("tbody", null, symbolRows.map(({ row }) => row)))),
      h("p", { class: "muted tab-note" }, "Astuce : filtrez par ensemble (ex. toutes les grandeurs définies sur les batteries), cochez les symboles affichés, choisissez leur composant puis « Appliquer »."),
      h("p", { class: "muted tab-note" }, "Une variable déclarée comme « sortie » recevra ses valeurs avec l'import de données (rangées dans un calcul « Import GDX »)."),
      unsupportedList);
    applyFilter();
    return section;
  };

  // ------------------------------------------------------------ composants créés à la volée

  const buildNewComponentSection = () => {
    const labelInput = h("input", { id: "gdx-new-component", class: "input", placeholder: "Stockage", autocomplete: "off" });
    const parentSelect = selectElement({ id: "gdx-new-component-parent", options: [{ value: "", label: "— premier niveau —" }, ...componentTreeOptions(allComponents())], value: "" });
    const createdList = h("ul", { class: "badge-row", style: { listStyle: "none", padding: 0, margin: 0 } });
    const message = h("div", { "aria-live": "polite" });
    const addButton = h("button", { type: "button", class: "button", onClick: () => {
      const label = labelInput.value.trim();
      const name = slugifyToIdentifier(label);
      message.replaceChildren();
      if (!name) return message.append(errorBanner("Donnez un nom au composant."));
      if (allComponents().some((component) => component.name === name)) return message.append(errorBanner(`Le composant « ${name} » existe déjà : choisissez-le dans les listes.`));
      newComponents.push({ name, label, parent_component_name: parentSelect.value || null });
      createdList.append(h("li", { class: "badge info" }, `${label} (à créer)`));
      labelInput.value = "";
      componentSelects.forEach(refreshComponentSelect);
      parentSelect.replaceChildren(...[{ value: "", label: "— premier niveau —" }, ...componentTreeOptions(allComponents())].map((option) => h("option", { value: option.value }, option.label)));
      schedulePreview();
    } }, icon("plus", 16), " Ajouter ce composant");
    return h("section", { class: "gdx-section" },
      h("h3", null, "Créer un composant de destination"),
      h("div", { class: "gdx-toolbar" },
        field({ id: "gdx-new-component", label: "Nom du composant", control: labelInput }),
        field({ id: "gdx-new-component-parent", label: "Composant parent (facultatif)", control: parentSelect }), addButton),
      message, createdList);
  };

  // ------------------------------------------------------------ chargement du fichier

  fileInput.addEventListener("change", async () => {
    errorBox.clear();
    content.replaceChildren();
    previewArea.replaceChildren();
    selectedSets.clear(); selectedSymbols.clear(); newComponents.length = 0; componentSelects.length = 0;
    preview = null; inspection = null; importButton.disabled = true; importButton.hidden = false;
    const file = fileInput.files?.[0];
    if (!file) return;
    try {

      gdxBase64 = await encodeFileToBase64(file);
      inspection = await api.inspectGdx(gdxBase64);
      const knownSets = h("datalist", { id: "gdx-set-names" }, state.study.sets.filter((setDefinition) => !(setDefinition.dimension_set_names?.length > 0)).map((setDefinition) => h("option", { value: setDefinition.name })));
      const elementsOption = h("label", { class: "policy-choice", for: "gdx-include-elements" }, includeElementsCheckbox,
        h("span", null, h("b", null, "Reprendre aussi les éléments des ensembles"),
          h("br"), h("span", { class: "muted" }, "Par défaut les ensembles sont créés sans éléments (les ensembles déjà déclarés gardent les leurs) ; l'import de données les remplit.")));
      content.replaceChildren(knownSets, buildSetsSection(), buildSymbolsSection(), buildNewComponentSection(), elementsOption, previewArea);
      renderPreview();
    } catch (error) {
      errorBox.show(error);
    }
  });

  const { close } = openDialog({
    title: "Importer un modèle depuis un GDX",
    wide: "xl",
    body: [
      h("div", { class: "field" }, h("label", { for: "gdx-file" }, "Fichier GDX"), fileInput,
        h("span", { class: "hint" }, "Le fichier est d'abord lu pour lister son contenu ; rien n'est modifié avant votre confirmation. Seule la structure est déclarée : pour charger les valeurs, utilisez « Importer des données (GDX) ».")),
      content,
      errorBox.element,
    ],
    footer: [closeButton, importButton],
    onClose: () => clearTimeout(previewTimer),
  });
  closeButton.addEventListener("click", close);
  importButton.addEventListener("click", async () => {
    await runWithBusyButton(importButton, errorBox, async () => {
      const result = await api.importGdxModel(gdxBase64, buildSelection());
      await reloadStudyAndRefreshViews();
      const count = (list) => list.length;
      content.replaceChildren(
        infoBanner([h("b", null, "Modèle importé. "), `${count(result.created)} créé(s), ${count(result.updated)} mis à jour, ${count(result.unchanged)} inchangé(s). Aucune valeur n'a été chargée.`]),
        h("div", { class: "page-actions" },
          h("a", { class: "button primary", href: "/", onClick: () => close() }, "Voir les composants")));
      importButton.hidden = true;
      fileInput.disabled = true;
    });
  });
}
