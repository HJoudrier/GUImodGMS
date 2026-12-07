// Création / modification de la définition d'un paramètre d'entrée ou d'une sortie (même formulaire, champs voisins).

import { componentTreeOptions } from "../componentTree.js";
import { api } from "../api.js";
import { h, setChildren } from "../dom.js";
import { icon } from "../icons.js";
import { reloadStudyAndRefreshViews, state } from "../state.js";
import { parseLooseNumber } from "../text.js";
import { createErrorBox, field, openDialog, runWithBusyButton, selectElement } from "./ui.js";

/**
 * Ouvre le dialogue de définition. `kind` : "parameter" | "output".
 * `existing` absent = création ; `defaultComponentName` présélectionne le composant à la création.
 */
export function openDefinitionDialog({ kind, existing, defaultComponentName = null }) {
  const isEdit = existing !== undefined;
  const isParameter = kind === "parameter";
  const noun = isParameter ? "paramètre" : "sortie";
  const { components } = state.study;
  /** Seuls les ensembles simples peuvent servir de dimension (pas les relations multidimensionnelles). */
  const sets = state.study.sets.filter((s) => !(s.dimension_set_names?.length > 0));
  const errorBox = createErrorBox();
  let dimensionSetNames = [...(existing?.dimension_set_names ?? [])];

  const nameInput = h("input", { id: "definition-name", class: "input mono", value: existing?.name ?? "", disabled: isEdit, placeholder: isParameter ? "bess_power_max" : "bess_state_of_charge", autocomplete: "off" });
  const labelInput = h("input", { id: "definition-label", class: "input", value: existing?.label ?? "", placeholder: "Puissance maximale" });
  const unitInput = h("input", { id: "definition-unit", class: "input mono", value: existing?.unit ?? "", placeholder: "kW" });
  const descriptionInput = h("input", { id: "definition-description", class: "input", value: existing?.description ?? "" });
  const defaultValueInput = h("input", { id: "definition-default", class: "input mono", inputmode: "decimal", value: existing?.default_value ?? "", placeholder: "ex. 0.95" });
  const componentSelect = selectElement({
    id: "definition-component",
    options: [{ value: "", label: "— non rattaché —" }, ...componentTreeOptions(components)],
    value: existing?.component_name ?? defaultComponentName ?? "",
  });

  const saveButton = h("button", { type: "button", class: "button primary" }, isEdit ? "Enregistrer" : "Créer");
  const dimensionsHolder = h("div", null);
  const defaultValueError = h("span", { class: "hint numeric-warning", role: "alert" });

  /** Redessine la liste des dimensions (un <select> par dimension + bouton d'ajout). */
  const renderDimensions = () => {
    const rows = dimensionSetNames.map((setName, position) => {
      const select = selectElement({
        ariaLabel: `Dimension ${position + 1}`, value: setName, disabled: isEdit,
        options: sets.map((s) => ({ value: s.name, label: `${s.name} · ${s.label} (${s.elements.length})` })),
        onChange: (value) => { dimensionSetNames[position] = value; },
      });
      const removeButton = isEdit ? null : h("button", { type: "button", class: "icon-button", "aria-label": `Retirer la dimension ${position + 1}`, onClick: () => { dimensionSetNames.splice(position, 1); renderDimensions(); } }, icon("trash", 16));
      return h("div", { class: "dimension-row", style: { marginBottom: "8px" } }, select, removeButton);
    });
    setChildren(
      dimensionsHolder,
      dimensionSetNames.length === 0 ? h("p", { class: "muted" }, `Aucune dimension : valeur unique${isParameter ? " (scalaire)" : ""}.`) : null,
      rows,
      isEdit ? h("span", { class: "hint" }, "Les dimensions ne sont pas modifiables : supprimez puis recréez.")
        : h("button", { type: "button", class: "button small", disabled: sets.length === 0, onClick: () => { dimensionSetNames.push(sets[0].name); renderDimensions(); } }, icon("plus", 14), " Ajouter une dimension"),
      !isEdit && sets.length === 0 ? h("span", { class: "hint" }, "Créez d'abord un ensemble dans l'onglet « Ensembles ».") : null,
    );
  };
  renderDimensions();

  const refreshValidity = () => {
    const parsed = parseLooseNumber(defaultValueInput.value);
    const isInvalid = isParameter && parsed !== null && Number.isNaN(parsed);
    defaultValueError.textContent = isInvalid ? "Valeur par défaut non numérique." : "";
    saveButton.disabled = !nameInput.value || isInvalid;
  };
  nameInput.addEventListener("input", refreshValidity);
  defaultValueInput.addEventListener("input", refreshValidity);
  refreshValidity();

  const cancelButton = h("button", { type: "button", class: "button" }, "Annuler");
  const { close } = openDialog({
    title: isEdit ? `Modifier ${isParameter ? "le" : "la"} ${noun} « ${existing.name} »` : `Nouveau ${noun}`,
    body: [
      h("div", { class: "form-grid" },
        field({ id: "definition-name", label: "Nom GAMS", control: nameInput, hint: "Identique au symbole du modèle GAMS (lettres, chiffres, « _»)." }),
        field({ id: "definition-label", label: "Libellé", control: labelInput }),
        field({ id: "definition-unit", label: "Unité", control: unitInput }),
        field({ id: "definition-component", label: "Composant", control: componentSelect }),
        h("fieldset", { class: "field full fieldset-box" },
          h("legend", null, `Dimensions (ensembles sur lesquels ${isParameter ? "il" : "elle"} est défini${isParameter ? "" : "e"})`), dimensionsHolder),
        isParameter ? field({ id: "definition-default", label: "Valeur par défaut (optionnel)", control: defaultValueInput, hint: "Appliquée aux combinaisons non saisies lors de l'écriture du fichier GAMS." }) : null,
        field({ id: "definition-description", label: "Description", control: descriptionInput, className: isParameter ? "" : "full" }),
      ),
      defaultValueError,
      errorBox.element,
    ],
    footer: [cancelButton, saveButton],
  });
  cancelButton.addEventListener("click", close);
  saveButton.addEventListener("click", async () => {
    const common = {
      name: nameInput.value, label: labelInput.value || nameInput.value, unit: unitInput.value, description: descriptionInput.value,
      dimension_set_names: dimensionSetNames, component_name: componentSelect.value || null,
    };
    const succeeded = await runWithBusyButton(saveButton, errorBox, async () => {
      if (isParameter) {
        const payload = { ...common, default_value: parseLooseNumber(defaultValueInput.value) };
        await (isEdit ? api.updateParameter(payload) : api.createParameter(payload));
      } else {
        await (isEdit ? api.updateOutput(common) : api.createOutput(common));
      }
      await reloadStudyAndRefreshViews();
    });
    if (succeeded) close();
  });
}
