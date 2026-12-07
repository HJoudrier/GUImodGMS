// Création / modification d'un ensemble (liste d'éléments, sous-ensemble, axe de temps).

import { api } from "../api.js";
import { h } from "../dom.js";
import { reloadStudyAndRefreshViews, state } from "../state.js";
import { generateSequence, parseElementList, parseTupleList } from "../text.js";
import { createErrorBox, field, openDialog, runWithBusyButton, selectElement } from "./ui.js";

/** Ouvre le dialogue d'ensemble ; `existing` absent = création. */
export function openSetDialog({ existing } = {}) {
  const isEdit = existing !== undefined;
  const allSets = state.study.sets;
  /** Seuls les ensembles simples peuvent être parent ou dimension d'une relation. */
  const simpleSets = allSets.filter((s) => !(s.dimension_set_names?.length > 0));
  const errorBox = createErrorBox();

  const nameInput = h("input", { id: "set-name", class: "input mono", value: existing?.name ?? "", disabled: isEdit, placeholder: "t", autocomplete: "off" });
  const labelInput = h("input", { id: "set-label", class: "input", value: existing?.label ?? "", placeholder: "Pas de temps horaires" });
  const descriptionInput = h("input", { id: "set-description", class: "input", value: existing?.description ?? "" });
  const timeAxisCheckbox = h("input", { type: "checkbox", checked: existing?.is_time_axis ?? false });
  const parentSelect = selectElement({
    id: "set-parent",
    options: [{ value: "", label: "— ensemble universel (aucun parent) —" }, ...simpleSets.filter((s) => s.name !== existing?.name).map((s) => ({ value: s.name, label: `${s.name} · ${s.label}` }))],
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

  // --- Ensemble multidimensionnel (relation) : une liste de dimensions et des n-uplets.
  const isRelation = () => kindSelect.value === "relation";
  const kindSelect = selectElement({
    id: "set-kind",
    options: [{ value: "simple", label: "Ensemble simple (une liste d'éléments)" }, { value: "relation", label: "Ensemble multidimensionnel (relation entre ensembles, ex. map(i,j))" }],
    value: existing?.dimension_set_names?.length > 0 ? "relation" : "simple", disabled: isEdit,
  });
  const dimensionSelects = [];
  const dimensionsBox = h("div", { class: "inline-actions" });
  const addDimensionButton = h("button", { type: "button", class: "button small" }, "+ Dimension");
  const removeDimensionButton = h("button", { type: "button", class: "button small" }, "− Dimension");
  const tuplesTextarea = h("textarea", { id: "set-tuples", class: "textarea mono", placeholder: "i1.j1\ni2.j2" });
  tuplesTextarea.value = (existing?.tuples ?? []).map((tuple) => tuple.join(".")).join("\n");
  const tuplesLabel = h("label", { for: "set-tuples" });
  const tuplesHint = h("span", { class: "hint" });
  /** Ajoute un sélecteur de dimension (valeur initiale facultative). */
  const addDimension = (value = "") => {
    const select = selectElement({
      id: `set-dimension-${dimensionSelects.length + 1}`, ariaLabel: `Dimension ${dimensionSelects.length + 1}`,
      options: [{ value: "", label: "— choisir —" }, ...simpleSets.map((s) => ({ value: s.name, label: s.name }))], value,
      onChange: refreshTuplesInfo,
    });
    select.style.width = "160px";
    dimensionSelects.push(select);
    dimensionsBox.append(select);
  };
  /** Compteur de n-uplets et rappel du nombre d'éléments attendus par ligne. */
  function refreshTuplesInfo() {
    const tuples = parseTupleList(tuplesTextarea.value);
    tuplesLabel.textContent = `N-uplets (${tuples.length})`;
    const names = dimensionSelects.map((select) => select.value || "?");
    const wrong = tuples.filter((tuple) => tuple.length !== dimensionSelects.length).length;
    tuplesHint.textContent = `Un n-uplet par ligne : ${names.join(".")} (éléments séparés par « . » ou une virgule).` + (wrong > 0 ? ` ${wrong} ligne(s) n'ont pas ${dimensionSelects.length} éléments.` : "");
    tuplesHint.className = wrong > 0 ? "hint numeric-warning" : "hint";
  }
  (existing?.dimension_set_names?.length > 0 ? existing.dimension_set_names : ["", ""]).forEach((name) => addDimension(name));
  addDimensionButton.addEventListener("click", () => { addDimension(); refreshTuplesInfo(); });
  removeDimensionButton.addEventListener("click", () => {
    if (dimensionSelects.length > 2) { dimensionSelects.pop().remove(); refreshTuplesInfo(); }
  });
  tuplesTextarea.addEventListener("input", refreshTuplesInfo);
  refreshTuplesInfo();

  const simpleSection = [];
  const relationSection = [];
  /** Affiche les champs du type d'ensemble choisi. */
  const refreshKind = () => {
    simpleSection.forEach((node) => { node.hidden = isRelation(); });
    relationSection.forEach((node) => { node.hidden = !isRelation(); });
  };
  kindSelect.addEventListener("change", refreshKind);

  const sequencePrefix = h("input", { id: "seq-prefix", class: "input mono", value: "t" });
  const sequenceCount = h("input", { id: "seq-count", type: "number", min: "1", max: "100000", class: "input mono", value: "24" });
  const sequenceButton = h("button", { type: "button", class: "button", style: { alignSelf: "flex-end" } }, "Remplacer les éléments");
  sequenceButton.addEventListener("click", () => {
    const count = Math.max(1, Number(sequenceCount.value) || 1);
    elementsTextarea.value = generateSequence(sequencePrefix.value, 1, count, String(count).length).join("\n");
    refreshElementsInfo();
  });

  /** Enregistre un nœud dans une section affichée selon le type d'ensemble, puis le renvoie. */
  function collect(section, node) { section.push(node); return node; }

  const cancelButton = h("button", { type: "button", class: "button" }, "Annuler");
  const saveButton = h("button", { type: "button", class: "button primary" }, isEdit ? "Enregistrer" : "Créer l'ensemble");
  const { close } = openDialog({
    title: isEdit ? `Modifier l'ensemble « ${existing.name} »` : "Nouvel ensemble",
    body: [
      h("div", { class: "form-grid" },
        field({ id: "set-name", label: "Nom GAMS", control: nameInput, hint: "Doit correspondre au nom de l'ensemble dans le modèle." }),
        field({ id: "set-label", label: "Libellé", control: labelInput }),
        field({ id: "set-kind", label: "Type d'ensemble", control: kindSelect, className: "full",
          hint: isEdit ? "Le type ne peut pas être changé : supprimez l'ensemble pour en créer un autre." : "Une relation lie plusieurs ensembles (ex. quelle unité est sur quel nœud)." }),
        collect(simpleSection, field({ id: "set-parent", label: "Sous-ensemble de", control: parentSelect,
          hint: "Laissez « ensemble universel » pour un ensemble sans parent (domaine « * » en GAMS)." })),
        collect(simpleSection, h("div", { class: "field" }, h("span", { class: "field-label" }, "Rôle dans les graphiques"),
          h("label", { class: "checkbox-row" }, timeAxisCheckbox, "Axe de temps (abscisse des séries temporelles)"))),
        field({ id: "set-description", label: "Description", control: descriptionInput, className: "full" }),
        collect(simpleSection, h("div", { class: "field full" }, elementsLabel, elementsTextarea,
          h("span", { class: "hint" }, "Un élément par ligne (ou séparés par des virgules). Sans espace en début/fin, sans apostrophe ni point."), parentWarning)),
        collect(simpleSection, h("fieldset", { class: "field full fieldset-box" }, h("legend", null, "Générer une séquence"),
          h("div", { class: "inline-actions" },
            h("div", { class: "field", style: { width: "120px" } }, h("label", { for: "seq-prefix" }, "Préfixe"), sequencePrefix),
            h("div", { class: "field", style: { width: "140px" } }, h("label", { for: "seq-count" }, "Nombre"), sequenceCount),
            sequenceButton))),
        collect(relationSection, h("div", { class: "field full" }, h("span", { class: "field-label" }, "Dimensions (ensembles simples, dans l'ordre)"),
          h("div", { class: "inline-actions" }, dimensionsBox, addDimensionButton, removeDimensionButton))),
        collect(relationSection, h("div", { class: "field full" }, tuplesLabel, tuplesTextarea, tuplesHint)),
      ),
      isEdit ? h("p", { class: "muted", style: { fontSize: "0.85rem" } }, "Retirer un élément supprime aussi les valeurs de paramètres qui lui sont associées.") : null,
      errorBox.element,
    ],
    footer: [cancelButton, saveButton],
  });
  refreshKind();
  cancelButton.addEventListener("click", close);
  saveButton.addEventListener("click", async () => {
    const payload = isRelation()
      ? {
          name: nameInput.value, label: labelInput.value || nameInput.value, description: descriptionInput.value,
          elements: [], is_time_axis: false, parent_set_name: null,
          dimension_set_names: dimensionSelects.map((select) => select.value), tuples: parseTupleList(tuplesTextarea.value),
        }
      : {
          name: nameInput.value, label: labelInput.value || nameInput.value, description: descriptionInput.value,
          elements: parseElementList(elementsTextarea.value), is_time_axis: timeAxisCheckbox.checked, parent_set_name: parentSelect.value || null,
          dimension_set_names: [], tuples: [],
        };
    const succeeded = await runWithBusyButton(saveButton, errorBox, async () => {
      await (isEdit ? api.updateSet(payload) : api.createSet(payload));
      await reloadStudyAndRefreshViews();
    });
    if (succeeded) close();
  });
}
