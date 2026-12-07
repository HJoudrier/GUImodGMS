// Création / modification d'un composant (regroupement de paramètres et de sorties).

import { api } from "../api.js";
import { descendantNames, componentTreeOptions } from "../componentTree.js";
import { h } from "../dom.js";
import { navigate } from "../router.js";
import { reloadStudyAndRefreshViews, state } from "../state.js";
import { slugifyToIdentifier } from "../text.js";
import { createErrorBox, field, openDialog, runWithBusyButton, selectElement } from "./ui.js";

const COLOR_CHOICES = ["#F59E0B", "#22C55E", "#38BDF8", "#A78BFA", "#F472B6", "#2DD4BF", "#FB923C", "#94A3B8"];

/**
 * Ouvre le dialogue de composant ; `existing` absent = création (puis ouverture de la page du composant).
 * `parentName` pré-remplit le composant parent d'un nouveau sous-composant.
 */
export function openComponentDialog({ existing, parentName = null } = {}) {
  const isEdit = existing !== undefined;
  const errorBox = createErrorBox();
  let color = existing?.color ?? COLOR_CHOICES[0];

  const labelInput = h("input", { id: "component-label", class: "input", value: existing?.label ?? "", placeholder: "Stockage batteries", autocomplete: "off" });
  const descriptionInput = h("input", { id: "component-description", class: "input", value: existing?.description ?? "", placeholder: "Batteries stationnaires du site" });
  const identifierHint = h("span", { class: "hint" });
  // Un composant ne peut pas devenir enfant de lui-même ni de l'un de ses descendants.
  const forbiddenParents = existing ? descendantNames(state.study.components, existing.name) : new Set();
  const parentSelect = selectElement({
    id: "component-parent",
    options: [{ value: "", label: "— aucun (composant de premier niveau) —" }, ...componentTreeOptions(state.study.components, forbiddenParents)],
    value: existing?.parent_component_name ?? parentName ?? "",
  });
  const currentName = () => existing?.name ?? slugifyToIdentifier(labelInput.value);
  const saveButton = h("button", { type: "button", class: "button primary", disabled: true }, isEdit ? "Enregistrer" : "Créer le composant");

  const refreshIdentifier = () => {
    const name = currentName();
    identifierHint.replaceChildren(...(name ? ["Identifiant interne : ", h("code", null, name)] : []));
    saveButton.disabled = !labelInput.value.trim() || !name;
  };
  labelInput.addEventListener("input", refreshIdentifier);
  refreshIdentifier();

  const swatches = COLOR_CHOICES.map((choice) => {
    const swatch = h("button", {
      type: "button", role: "radio", "aria-label": `Couleur ${choice}`, "aria-checked": String(choice === color),
      style: { width: "40px", height: "40px", borderRadius: "8px", background: choice, cursor: "pointer", border: choice === color ? "3px solid var(--color-focus)" : "2px solid transparent" },
    });
    swatch.addEventListener("click", () => {
      color = choice;
      swatches.forEach((other, i) => {
        other.setAttribute("aria-checked", String(COLOR_CHOICES[i] === color));
        other.style.border = COLOR_CHOICES[i] === color ? "3px solid var(--color-focus)" : "2px solid transparent";
      });
    });
    return swatch;
  });

  const cancelButton = h("button", { type: "button", class: "button" }, "Annuler");
  const { close } = openDialog({
    title: isEdit ? "Modifier le composant" : parentName ? "Nouveau sous-composant" : "Nouveau composant",
    body: [
      h("div", { class: "field" }, h("label", { for: "component-label" }, "Nom du composant"), labelInput, identifierHint),
      h("div", { class: "field" }, h("label", { for: "component-description" }, "Description (périmètre couvert)"), descriptionInput),
      field({ id: "component-parent", label: "Composant parent (facultatif)", control: parentSelect, hint: "Renseignez-le pour faire de celui-ci un sous-composant." }),
      h("div", { class: "field" }, h("span", { class: "field-label", id: "component-color-label" }, "Couleur"),
        h("div", { class: "inline-actions", role: "radiogroup", "aria-labelledby": "component-color-label" }, swatches)),
      errorBox.element,
    ],
    footer: [cancelButton, saveButton],
  });
  cancelButton.addEventListener("click", close);
  saveButton.addEventListener("click", async () => {
    const payload = { name: currentName(), label: labelInput.value.trim(), description: descriptionInput.value, color, parent_component_name: parentSelect.value || null };
    const succeeded = await runWithBusyButton(saveButton, errorBox, async () => {
      await (isEdit ? api.updateComponent(payload) : api.createComponent(payload));
      await reloadStudyAndRefreshViews();
    });
    if (succeeded) {
      close();
      if (!isEdit) void navigate(`/components/${payload.name}`);
    }
  });
}
