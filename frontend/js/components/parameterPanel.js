// Édition des valeurs d'un paramètre, adaptée à sa forme : scalaire, grille (1D/2D), ou série temporelle (graphique + import).

import { api } from "../api.js";
import { h, setChildren } from "../dom.js";
import { icon } from "../icons.js";
import { findTimeDimensionPosition } from "../chartModel.js";
import { state } from "../state.js";
import { cartesianProduct, parseLooseNumber } from "../text.js";
import { createErrorBox, emptyState, errorBanner, loadingIndicator, openDialog, runWithBusyButton } from "./ui.js";
import { createValuesChart } from "./valuesChart.js";

const MAX_EDITABLE_CELLS = 1500;
const KEY_SEPARATOR = "\u0000";

// ------------------------------------------------------------------ import CSV

/** Ouvre le dialogue d'import CSV d'un paramètre. `onImported` est appelé après un import réussi. */
function openCsvImportDialog(parameter, onImported) {
  const dims = parameter.dimension_set_names;
  const errorBox = createErrorBox();
  const textarea = h("textarea", {
    id: "csv-text", class: "textarea mono",
    placeholder: dims.length === 1 ? "valeur\n12.5\n13.1\n…" : `${[...dims, "value"].join(",")}\n…`,
  });
  const fileInput = h("input", {
    id: "csv-file", type: "file", accept: ".csv,.txt,.tsv", class: "input", style: { paddingTop: "7px" },
    onChange: async (event) => {
      const file = event.target.files?.[0];
      if (file) textarea.value = await file.text();
    },
  });
  const cancelButton = h("button", { type: "button", class: "button" }, "Annuler");
  const importButton = h("button", { type: "button", class: "button primary" }, "Importer et remplacer");
  const { close } = openDialog({
    title: `Importer des valeurs : ${parameter.name}`,
    body: [
      h("div", { class: "field" }, h("label", { for: "csv-file" }, "Fichier CSV"), fileInput),
      h("div", { class: "field" }, h("label", { for: "csv-text" }, "… ou coller le contenu (depuis un tableur)"), textarea),
      h(
        "div", { class: "banner info", style: { flexDirection: "column", gap: "4px" } },
        h("strong", null, "Formats acceptés"),
        h("span", null, "• Une colonne de valeurs, dans l'ordre des éléments de l'ensemble (1 dimension)."),
        h("span", null, "• Colonnes ", h("code", null, [...dims, "value"].join(", ")), ", une ligne par valeur."),
        dims.length === 2 ? h("span", null, "• Tableau croisé : première cellule = ", h("code", null, dims[0]), ", en-têtes = éléments de ", h("code", null, dims[1]), ".") : null,
        h("span", null, "Séparateur virgule, point-virgule ou tabulation ; virgule décimale acceptée avec « ; ». Les valeurs actuelles sont remplacées."),
      ),
      errorBox.element,
    ],
    footer: [cancelButton, importButton],
  });
  cancelButton.addEventListener("click", close);
  importButton.addEventListener("click", async () => {
    if (!textarea.value.trim()) return errorBox.show(new Error("Collez ou choisissez d'abord un contenu CSV."));
    const succeeded = await runWithBusyButton(importButton, errorBox, () => api.importParameterValuesCsv(parameter.name, textarea.value));
    if (succeeded) {
      close();
      onImported();
    }
  });
}

// ------------------------------------------------------------------ transformation

/** Ouvre le dialogue « Transformer » : multiplier par un facteur ou remplir avec une constante. */
function openTransformDialog(parameter, entries, onDone) {
  const errorBox = createErrorBox();
  let mode = entries.length > 0 ? "multiply" : "constant";
  const numberInput = h("input", { id: "transform-number", class: "input mono", inputmode: "decimal", value: "1" });
  const numberLabel = h("label", { for: "transform-number" }, mode === "multiply" ? "Facteur" : "Valeur");
  const radio = (value, text, disabled) =>
    h(
      "label", { class: "checkbox-row" },
      h("input", { type: "radio", name: "transform-mode", checked: mode === value, disabled, onChange: () => { mode = value; numberLabel.textContent = value === "multiply" ? "Facteur" : "Valeur"; } }),
      text,
    );
  const cancelButton = h("button", { type: "button", class: "button" }, "Annuler");
  const applyButton = h("button", { type: "button", class: "button primary" }, "Appliquer");
  const { close } = openDialog({
    title: `Transformer : ${parameter.name}`,
    body: [
      h("fieldset", { class: "field", style: { border: "none", padding: "0", margin: "0" } },
        h("legend", { class: "field-label" }, "Opération"),
        radio("multiply", "Multiplier toutes les valeurs par un facteur", entries.length === 0),
        radio("constant", "Remplacer par une valeur constante (toutes les combinaisons)", false)),
      h("div", { class: "field" }, numberLabel, numberInput),
      errorBox.element,
    ],
    footer: [cancelButton, applyButton],
  });
  cancelButton.addEventListener("click", close);
  applyButton.addEventListener("click", async () => {
    const parsed = parseLooseNumber(numberInput.value);
    if (parsed === null || Number.isNaN(parsed)) return errorBox.show(new Error("Saisissez un nombre valide."));
    const succeeded = await runWithBusyButton(applyButton, errorBox, () => {
      if (mode === "multiply") return api.replaceParameterValues(parameter.name, entries.map((e) => ({ index: e.index, value: e.value * parsed })));
      const combinations = cartesianProduct(parameter.dimension_set_names.map((name) => state.setsByName.get(name)?.elements ?? []));
      return api.replaceParameterValues(parameter.name, combinations.map((index) => ({ index, value: parsed })));
    });
    if (succeeded) {
      close();
      onDone();
    }
  });
}

// ------------------------------------------------------------------ grille éditable

/** Grille d'édition pour scalaires (1 cellule), vecteurs (1 dimension) et matrices (2 dimensions ou plus). */
function createEditableGrid(parameter, entries, onSaved, scope) {
  const dims = parameter.dimension_set_names;
  const sets = state.setsByName;
  const rowLabels = dims.length === 0 ? ["valeur"] : sets.get(dims[0])?.elements ?? [];
  const columnCombinations = dims.length <= 1 ? [[]] : cartesianProduct(dims.slice(1).map((name) => sets.get(name)?.elements ?? []));
  const cellCount = rowLabels.length * columnCombinations.length;

  if (cellCount > MAX_EDITABLE_CELLS) {
    return createValuesChart({ title: parameter.label, unit: parameter.unit, dimensionSetNames: dims, entries }, scope).element;
  }

  const cellKey = (row, combination) => (dims.length === 0 ? "" : [row, ...combination].join(KEY_SEPARATOR));
  const initialDraft = new Map(entries.map((entry) => [entry.index.join(KEY_SEPARATOR), String(entry.value)]));
  const draft = new Map(initialDraft);
  const inputsByKey = new Map();
  const errorBox = createErrorBox();
  const statusMessage = h("span", { class: "muted" });
  const invalidMessage = h("span", { class: "numeric-warning", role: "alert" });

  const saveButton = h("button", { type: "button", class: "button primary small", disabled: true }, icon("check", 14), " Enregistrer");
  const resetButton = h("button", { type: "button", class: "button small ghost", disabled: true }, dims.length === 0 ? "Annuler" : "Annuler les modifications");

  /** Entrées valides déduites du brouillon (cellules vides ou invalides ignorées). */
  const draftEntries = () =>
    [...draft.entries()].flatMap(([key, text]) => {
      const number = parseLooseNumber(text);
      return number === null || Number.isNaN(number) ? [] : [{ index: key === "" ? [] : key.split(KEY_SEPARATOR), value: number }];
    });

  const preview =
    dims.length === 1
      ? createValuesChart({ title: parameter.label, unit: parameter.unit, dimensionSetNames: dims, entries, hideTableToggle: true }, scope)
      : null;

  /** Met à jour l'état des boutons, les messages d'erreur et l'aperçu après chaque saisie. */
  const refreshState = () => {
    const allKeys = new Set([...initialDraft.keys(), ...draft.keys()]);
    const isDirty = [...allKeys].some((key) => (draft.get(key) ?? "").trim() !== (initialDraft.get(key) ?? "").trim());
    let hasInvalid = false;
    for (const [key, input] of inputsByKey) {
      const number = parseLooseNumber(draft.get(key) ?? "");
      const isInvalid = number !== null && Number.isNaN(number);
      hasInvalid ||= isInvalid;
      if (isInvalid) input.setAttribute("aria-invalid", "true");
      else input.removeAttribute("aria-invalid");
    }
    saveButton.disabled = !isDirty || hasInvalid;
    resetButton.disabled = !isDirty;
    invalidMessage.textContent = hasInvalid ? "Valeur non numérique." : "";
    statusMessage.textContent = "";
    preview?.update(draftEntries());
  };

  const makeInput = (key, ariaLabel) => {
    const input = h("input", {
      class: "input mono", inputmode: "decimal", style: { minWidth: dims.length === 0 ? "0" : "96px", maxWidth: dims.length === 0 ? "200px" : "" },
      "aria-label": ariaLabel, value: draft.get(key) ?? "", placeholder: dims.length === 0 ? "non saisi" : "",
    });
    input.addEventListener("input", () => {
      draft.set(key, input.value);
      refreshState();
    });
    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && dims.length === 0 && !saveButton.disabled) saveButton.click();
    });
    inputsByKey.set(key, input);
    return input;
  };

  saveButton.addEventListener("click", async () => {
    const succeeded = await runWithBusyButton(saveButton, errorBox, () => api.replaceParameterValues(parameter.name, draftEntries()));
    if (succeeded) onSaved();
  });
  resetButton.addEventListener("click", () => {
    draft.clear();
    initialDraft.forEach((value, key) => draft.set(key, value));
    inputsByKey.forEach((input, key) => (input.value = draft.get(key) ?? ""));
    refreshState();
  });

  const actions = h("div", { class: "sticky-save" }, saveButton, resetButton, invalidMessage, statusMessage);

  if (dims.length === 0) {
    const unitText = parameter.unit && parameter.unit !== "-" ? parameter.unit : "";
    return h("div", { class: "stack" }, h("div", { class: "number-with-unit" }, makeInput("", parameter.label), h("span", { class: "unit" }, unitText), saveButton, resetButton, invalidMessage, statusMessage), errorBox.element);
  }

  const columnLabels = dims.length <= 1 ? [parameter.unit && parameter.unit !== "-" ? parameter.unit : "valeur"] : columnCombinations.map((combination) => combination.join(" · "));
  const table = h(
    "table", { class: "data-table" },
    h("thead", null, h("tr", null, h("th", { scope: "col" }, dims[0]), columnLabels.map((label) => h("th", { scope: "col", class: "number" }, label)))),
    h("tbody", null, rowLabels.map((row) =>
      h("tr", null, h("th", { scope: "row", class: "mono" }, row),
        columnCombinations.map((combination) => h("td", null, makeInput(cellKey(row, combination), `${parameter.label} ${[row, ...combination].join(" ")}`)))),
    )),
  );
  return h(
    "div", { class: "stack" },
    preview?.element,
    rowLabels.length === 0 ? h("p", { class: "muted" }, `L'ensemble « ${dims[0]} » n'a pas encore d'éléments.`) : h("div", { class: "table-wrap" }, table),
    actions,
    errorBox.element,
  );
}

// ------------------------------------------------------------------ panneau principal

/** Crée le panneau de valeurs d'un paramètre ; il se recharge seul après une sauvegarde ou un import. */
export function createParameterPanel(parameter, scope) {
  const root = h("div", { class: "stack" });
  const panelScope = scope.child();

  async function render() {
    panelScope.disposeAll();
    setChildren(root, loadingIndicator());
    let data;
    try {
      data = await api.getParameterValues(parameter.name);
    } catch (error) {
      return setChildren(root, errorBanner(error.message));
    }
    const isTimeSeries = findTimeDimensionPosition(parameter.dimension_set_names, state.setsByName) >= 0;
    const importButton = h("button", { type: "button", class: "button small", onClick: () => openCsvImportDialog(parameter, render) }, icon("fileUp", 14), " Importer CSV");
    const transformButton = h("button", { type: "button", class: "button small", onClick: () => openTransformDialog(parameter, data.entries, render) }, icon("wand", 14), " Transformer");

    if (isTimeSeries) {
      if (data.entries.length === 0) {
        return setChildren(root, emptyState({
          title: "Aucune valeur saisie pour cette série temporelle.",
          action: h("div", { class: "inline-actions" }, importButton, transformButton),
        }));
      }
      return setChildren(root, createValuesChart(
        { title: parameter.label, unit: parameter.unit, dimensionSetNames: parameter.dimension_set_names, entries: data.entries, toolbarExtras: [importButton, transformButton] },
        panelScope,
      ).element);
    }
    setChildren(
      root,
      createEditableGrid(parameter, data.entries, render, panelScope),
      parameter.dimension_set_names.length > 0 ? h("div", { class: "inline-actions" }, importButton, transformButton) : null,
    );
  }

  void render();
  return root;
}
