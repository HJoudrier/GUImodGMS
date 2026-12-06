// Création / modification d'un ensemble (liste d'éléments, sous-ensemble, axe de temps).

import { api } from "../api.js";
import { h } from "../dom.js";
import { reloadStudyAndRefreshViews, state } from "../state.js";
import { generateSequence, parseElementList } from "../text.js";
import { createErrorBox, field, openDialog, runWithBusyButton, selectElement } from "./ui.js";

/** Ouvre le dialogue d'ensemble ; `existing` absent = création. */
export function openSetDialog({ existing } = {}) {
  const isEdit = existing !== undefined;
  const allSets = state.study.sets;
  const errorBox = createErrorBox();

  const nameInput = h("input", { id: "set-name", class: "input mono", value: existing?.name ?? "", disabled: isEdit, placeholder: "t", autocomplete: "off" });
  const labelInput = h("input", { id: "set-label", class: "input", value: existing?.label ?? "", placeholder: "Pas de temps horaires" });
  const descriptionInput = h("input", { id: "set-description", class: "input", value: existing?.description ?? "" });
  const timeAxisCheckbox = h("input", { type: "checkbox", checked: existing?.is_time_axis ?? false });
  const parentSelect = selectElement({
    id: "set-parent",
    options: [{ value: "", label: "— ensemble indépendant —" }, ...allSets.filter((s) => s.name !== existing?.name).map((s) => ({ value: s.name, label: `${s.name} · ${s.label}` }))],
    value: existing?.parent_set_name ?? "",
  });
  const elementsTextarea = h("textarea", { id: "set-elements", class: "textarea mono", placeholder: "BESS_1\nBESS_2" });
  elementsTextarea.value = existing?.elements.join("\n") ?? "";
  const elementsLabel = h("label", { for: "set-elements" });
  const parentWarning = h("span", { class: "hint numeric-warning", role: "alert" });

  /** Met à jour le compteur d'éléments et l'avertissement « absents du parent ». */
  const refreshElementsInfo = () => {
    const elements = parseElementList(elementsTextarea.value);
    elementsLabel.textContent = `Éléments (${elements.length})`;
    const parent = allSets.find((s) => s.name === parentSelect.value);
    const missing = parent ? elements.filter((e) => !parent.elements.includes(e)) : [];
    parentWarning.textContent = missing.length > 0 ? `Absents du parent « ${parent.name} » : ${missing.slice(0, 5).join(", ")}` : "";
  };
  elementsTextarea.addEventListener("input", refreshElementsInfo);
  parentSelect.addEventListener("change", refreshElementsInfo);
  refreshElementsInfo();

  const sequencePrefix = h("input", { id: "seq-prefix", class: "input mono", value: "t" });
  const sequenceCount = h("input", { id: "seq-count", type: "number", min: "1", max: "100000", class: "input mono", value: "24" });
  const sequenceButton = h("button", { type: "button", class: "button", style: { alignSelf: "flex-end" } }, "Remplacer les éléments");
  sequenceButton.addEventListener("click", () => {
    const count = Math.max(1, Number(sequenceCount.value) || 1);
    elementsTextarea.value = generateSequence(sequencePrefix.value, 1, count, String(count).length).join("\n");
    refreshElementsInfo();
  });

  const cancelButton = h("button", { type: "button", class: "button" }, "Annuler");
  const saveButton = h("button", { type: "button", class: "button primary" }, isEdit ? "Enregistrer" : "Créer l'ensemble");
  const { close } = openDialog({
    title: isEdit ? `Modifier l'ensemble « ${existing.name} »` : "Nouvel ensemble",
    body: [
      h("div", { class: "form-grid" },
        field({ id: "set-name", label: "Nom GAMS", control: nameInput, hint: "Doit correspondre au nom de l'ensemble dans le modèle." }),
        field({ id: "set-label", label: "Libellé", control: labelInput }),
        field({ id: "set-parent", label: "Sous-ensemble de", control: parentSelect }),
        h("div", { class: "field" }, h("span", { class: "field-label" }, "Rôle dans les graphiques"),
          h("label", { class: "checkbox-row" }, timeAxisCheckbox, "Axe de temps (abscisse des séries temporelles)")),
        field({ id: "set-description", label: "Description", control: descriptionInput, className: "full" }),
        h("div", { class: "field full" }, elementsLabel, elementsTextarea,
          h("span", { class: "hint" }, "Un élément par ligne (ou séparés par des virgules). Sans espace en début/fin, sans apostrophe ni point."), parentWarning),
        h("fieldset", { class: "field full fieldset-box" }, h("legend", null, "Générer une séquence"),
          h("div", { class: "inline-actions" },
            h("div", { class: "field", style: { width: "120px" } }, h("label", { for: "seq-prefix" }, "Préfixe"), sequencePrefix),
            h("div", { class: "field", style: { width: "140px" } }, h("label", { for: "seq-count" }, "Nombre"), sequenceCount),
            sequenceButton)),
      ),
      isEdit ? h("p", { class: "muted", style: { fontSize: "0.85rem" } }, "Retirer un élément supprime aussi les valeurs de paramètres qui lui sont associées.") : null,
      errorBox.element,
    ],
    footer: [cancelButton, saveButton],
  });
  cancelButton.addEventListener("click", close);
  saveButton.addEventListener("click", async () => {
    const payload = {
      name: nameInput.value, label: labelInput.value || nameInput.value, description: descriptionInput.value,
      elements: parseElementList(elementsTextarea.value), is_time_axis: timeAxisCheckbox.checked, parent_set_name: parentSelect.value || null,
    };
    const succeeded = await runWithBusyButton(saveButton, errorBox, async () => {
      await (isEdit ? api.updateSet(payload) : api.createSet(payload));
      await reloadStudyAndRefreshViews();
    });
    if (succeeded) close();
  });
}
