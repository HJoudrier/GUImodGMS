// Création / modification d'une courbe personnalisée : axes, grandeurs tracées, traitement des dimensions,
// type de tracé, avec aperçu en direct.

import { api } from "../api.js";
import { DIMENSION_MODE_LABELS, buildCurveContext, emptyCurve, normalizeCurve, quantityOf } from "../curveModel.js";
import { Scope, h } from "../dom.js";
import { icon } from "../icons.js";
import { reloadStudyAndRefreshViews, state } from "../state.js";
import { chartTypesFor, createCurveView } from "./curveView.js";
import { createErrorBox, field, openDialog, runWithBusyButton, selectElement } from "./ui.js";

const PREVIEW_DELAY_MILLISECONDS = 250;
const AXIS_KIND_OPTIONS = [
  { value: "set", label: "Une dimension (ensemble)" },
  { value: "parameter", label: "Les valeurs d'un paramètre" },
  { value: "output", label: "Les valeurs d'une sortie" },
];

/** Ensembles simples (les relations multidimensionnelles ne peuvent pas servir d'axe). */
const simpleSets = () => state.study.sets.filter((set) => !(set.dimension_set_names?.length > 0));

/** Courbe de départ : axe X = axe de temps (sinon premier ensemble), première grandeur qui possède cette dimension. */
function createInitialCurve(mode, componentName) {
  const curve = emptyCurve(mode, componentName);
  const sets = simpleSets();
  const timeSet = sets.find((set) => set.is_time_axis) ?? sets[0];
  curve.x_axis.source_name = timeSet?.name ?? "";
  if (mode === "surface") curve.y_axis.source_name = (sets.find((set) => set.name !== timeSet?.name))?.name ?? "";
  const quantities = [
    ...state.study.parameters.map((p) => ({ kind: "parameter", definition: p })),
    ...state.study.outputs.map((o) => ({ kind: "output", definition: o })),
  ];
  const wantedDimensions = [curve.x_axis.source_name, curve.y_axis?.source_name].filter(Boolean);
  const best = quantities.find(({ definition }) => wantedDimensions.every((name) => definition.dimension_set_names.includes(name))) ?? quantities[0];
  if (best) curve.series.push({ quantity_kind: best.kind, quantity_name: best.definition.name, dimension_choices: [], label: "", chart_type: null, value_axis: "left" });
  return curve;
}

/** Ouvre le dialogue ; `existing` absent = création (`mode` : "xy" ou "surface"). */
export function openCurveDialog({ existing, mode = "xy", componentName = null, runId = null } = {}) {
  const isEdit = existing !== undefined;
  const context = buildCurveContext(state.study);
  const scope = new Scope();
  const errorBox = createErrorBox();
  let draft = normalizeCurve(isEdit ? structuredClone(existing) : createInitialCurve(mode, componentName), context);

  const formBox = h("div", { class: "stack-lg" });
  const preview = createCurveView({ curve: draft, runId, height: 340 }, scope);
  let previewTimer = null;

  /** Met à jour l'aperçu (avec un léger délai pendant la saisie) ; le brouillon n'est pas remplacé, les champs restent liés. */
  const syncPreview = () => {
    clearTimeout(previewTimer);
    previewTimer = setTimeout(() => preview.update(draft), PREVIEW_DELAY_MILLISECONDS);
  };
  /** Changement de structure : on répare le brouillon (nouvel objet), on redessine le formulaire puis l'aperçu. */
  const structureChanged = () => { draft = normalizeCurve(draft, context); renderForm(); syncPreview(); };

  // ------------------------------------------------------------ éléments de formulaire

  const quantityOptions = () => [
    h("optgroup", { label: "Paramètres" }, state.study.parameters.map((p) => h("option", { value: `parameter:${p.name}` }, `${p.label} (${p.name})`))),
    h("optgroup", { label: "Sorties" }, state.study.outputs.map((o) => h("option", { value: `output:${o.name}` }, `${o.label} (${o.name})`))),
  ];
  const quantitySelect = (value, onChange, ariaLabel) => {
    const select = h("select", { class: "select", "aria-label": ariaLabel }, quantityOptions());
    select.value = value;
    select.addEventListener("change", () => onChange(select.value));
    return select;
  };

  /** Une ligne par dimension d'une grandeur : traitement (parcourue, une courbe par élément, somme…) et élément fixe. */
  const dimensionRows = (owner, quantity, choices, { allowAll, allowPoint, onChange }) => {
    if (!quantity || quantity.dimension_set_names.length === 0) return h("p", { class: "muted tab-note" }, "Grandeur sans dimension (scalaire).");
    return h("div", { class: "stack" }, quantity.dimension_set_names.map((setName, position) => {
      const choice = choices[position] ?? { mode: "sum" };
      const set = state.setsByName.get(setName);
      const isForcedPoint = choice.mode === "point" && !allowPoint;
      const modes = ["point", "all", "sum", "mean", "element"].filter((mode) => (mode !== "all" || allowAll) && (mode !== "point" || allowPoint));
      const modeSelect = selectElement({
        id: `${owner}-dim-${position}`, ariaLabel: `Traitement de ${setName} pour ${owner}`, value: isForcedPoint ? "point" : choice.mode, disabled: isForcedPoint,
        options: isForcedPoint ? [{ value: "point", label: "Parcourue (axe de la courbe)" }] : modes.map((mode) => ({ value: mode, label: DIMENSION_MODE_LABELS[mode] })),
        onChange: (value) => { choices[position] = { mode: value, element: value === "element" ? set?.elements[0] ?? null : null }; onChange(); },
      });
      const elementSelect = choice.mode === "element"
        ? selectElement({
            id: `${owner}-element-${position}`, ariaLabel: `Élément de ${setName} pour ${owner}`, value: choice.element ?? "",
            options: (set?.elements ?? []).map((element) => ({ value: element, label: element })),
            onChange: (value) => { choices[position] = { mode: "element", element: value }; onChange(); },
          })
        : null;
      return h("div", { class: "curve-dimension-row" }, h("code", { title: set?.label ?? setName }, setName), modeSelect, elementSelect);
    }));
  };

  /** Éditeur d'un axe : ensemble ou grandeur, et pour une grandeur le traitement de ses dimensions. */
  const axisEditor = (axis, title, prefix) => {
    const kindSelect = selectElement({
      id: `${prefix}-kind`, ariaLabel: `${title} : nature`, options: AXIS_KIND_OPTIONS, value: axis.source_kind,
      onChange: (value) => {
        axis.source_kind = value;
        axis.source_name = value === "set" ? simpleSets()[0]?.name ?? "" : (value === "parameter" ? state.study.parameters : state.study.outputs)[0]?.name ?? "";
        axis.dimension_choices = [];
        structureChanged();
      },
    });
    const sourceOptions = axis.source_kind === "set"
      ? simpleSets().map((set) => ({ value: set.name, label: `${set.name} · ${set.label}` }))
      : (axis.source_kind === "parameter" ? state.study.parameters : state.study.outputs).map((q) => ({ value: q.name, label: `${q.name} · ${q.label}` }));
    const sourceSelect = selectElement({
      id: `${prefix}-source`, ariaLabel: `${title} : source`, options: sourceOptions, value: axis.source_name,
      onChange: (value) => { axis.source_name = value; axis.dimension_choices = []; structureChanged(); },
    });
    const quantity = axis.source_kind === "set" ? null : quantityOf(axis.source_kind, axis.source_name, context);
    return h("fieldset", { class: "field full fieldset-box" }, h("legend", null, title),
      h("div", { class: "form-grid" },
        field({ id: `${prefix}-kind`, label: "Axe = ", control: kindSelect }),
        field({ id: `${prefix}-source`, label: axis.source_kind === "set" ? "Ensemble" : "Grandeur", control: sourceSelect }),
        axis.source_kind === "set" ? null : h("div", { class: "field full" },
          h("span", { class: "field-label" }, "Dimensions de cette grandeur (le point d'abscisse est lu là où la dimension correspond à celle de la série)"),
          dimensionRows(prefix, quantity, axis.dimension_choices, { allowAll: false, allowPoint: true, onChange: structureChanged }))));
  };

  /** Éditeur d'une grandeur tracée. */
  const seriesEditor = (series, position) => {
    const quantity = quantityOf(series.quantity_kind, series.quantity_name, context);
    const isSurface = draft.mode === "surface";
    const owner = `series${position}`;
    const typeOptions = [{ value: "", label: "— comme la courbe —" }, ...chartTypesFor(draft).map((type) => ({ value: type.id, label: type.label }))];
    const labelInput = h("input", { class: "input", value: series.label, placeholder: quantity?.label ?? "", "aria-label": `Légende de ${series.quantity_name}`, onInput: (event) => { series.label = event.target.value; syncPreview(); } });
    const removeButton = !isSurface && draft.series.length > 1
      ? h("button", { type: "button", class: "icon-button small", "aria-label": `Retirer ${series.quantity_name}`, onClick: () => { draft.series.splice(position, 1); structureChanged(); } }, icon("trash", 16))
      : null;
    return h("fieldset", { class: "field full fieldset-box" }, h("legend", null, isSurface ? "Valeur (hauteur / couleur)" : `Grandeur ${position + 1}`),
      h("div", { class: "form-grid" },
        field({ id: `${owner}-quantity`, label: "Grandeur", control: Object.assign(quantitySelect(`${series.quantity_kind}:${series.quantity_name}`, (value) => {
          const [kind, name] = value.split(":");
          Object.assign(series, { quantity_kind: kind, quantity_name: name, dimension_choices: [] });
          structureChanged();
        }, "Grandeur"), { id: `${owner}-quantity` }) }),
        field({ id: `${owner}-label`, label: "Légende (facultatif)", control: Object.assign(labelInput, { id: `${owner}-label` }) }),
        isSurface ? null : field({ id: `${owner}-type`, label: "Tracé de cette grandeur", control: selectElement({
          id: `${owner}-type`, options: typeOptions, value: series.chart_type ?? "", onChange: (value) => { series.chart_type = value || null; syncPreview(); },
        }) }),
        isSurface ? null : field({ id: `${owner}-side`, label: "Axe des ordonnées", control: selectElement({
          id: `${owner}-side`, options: [{ value: "left", label: "Gauche" }, { value: "right", label: "Droite (autre échelle)" }], value: series.value_axis,
          onChange: (value) => { series.value_axis = value; syncPreview(); },
        }) }),
        h("div", { class: "field full" }, h("span", { class: "field-label" }, "Dimensions de la grandeur"),
          dimensionRows(owner, quantity, series.dimension_choices, { allowAll: !isSurface, allowPoint: false, onChange: structureChanged })),
        removeButton ? h("div", { class: "field full" }, removeButton) : null));
  };

  // ------------------------------------------------------------ formulaire

  function renderForm() {
    const labelInput = h("input", { id: "curve-label", class: "input", value: draft.label, placeholder: "Charge et prix sur l'horizon", onInput: (event) => { draft.label = event.target.value; } });
    const descriptionInput = h("input", { id: "curve-description", class: "input", value: draft.description, onInput: (event) => { draft.description = event.target.value; } });
    const modeSelect = selectElement({
      id: "curve-mode", value: draft.mode,
      options: [{ value: "xy", label: "Courbe 2D : grandeurs en fonction d'un axe" }, { value: "surface", label: "Surface : une grandeur en fonction de deux axes" }],
      onChange: (value) => {
        if (value === draft.mode) return;
        draft.mode = value;
        draft.chart_type = value === "surface" ? "surface3d" : "line";
        draft.y_axis = value === "surface"
          ? { source_kind: "set", source_name: simpleSets().find((set) => set.name !== draft.x_axis.source_name)?.name ?? "", dimension_choices: [], label: "" }
          : null;
        draft.series = draft.series.slice(0, 1).map((series) => ({ ...series, dimension_choices: [], chart_type: null, value_axis: "left" }));
        structureChanged();
      },
    });
    const typeSelect = selectElement({
      id: "curve-type", value: draft.chart_type, options: chartTypesFor(draft).map((type) => ({ value: type.id, label: type.label })),
      onChange: (value) => { draft.chart_type = value; syncPreview(); },
    });
    const componentSelect = selectElement({
      id: "curve-component", value: draft.component_name ?? "",
      options: [{ value: "", label: "— non rattachée —" }, ...state.study.components.map((c) => ({ value: c.name, label: c.label }))],
      onChange: (value) => { draft.component_name = value || null; },
    });
    const addSeriesButton = draft.mode === "surface" ? null : h("button", { type: "button", class: "button", onClick: () => {
      const firstFree = [...state.study.parameters.map((p) => ["parameter", p]), ...state.study.outputs.map((o) => ["output", o])]
        .find(([kind, q]) => !draft.series.some((s) => s.quantity_kind === kind && s.quantity_name === q.name));
      const [kind, quantity] = firstFree ?? ["parameter", state.study.parameters[0]];
      if (!quantity) return;
      draft.series.push({ quantity_kind: kind, quantity_name: quantity.name, dimension_choices: [], label: "", chart_type: null, value_axis: "left" });
      structureChanged();
    } }, icon("plus", 16), " Ajouter une grandeur");

    formBox.replaceChildren(
      h("div", { class: "form-grid" },
        field({ id: "curve-label", label: "Titre de la courbe", control: labelInput }),
        field({ id: "curve-component", label: "Composant", control: componentSelect }),
        field({ id: "curve-mode", label: "Type de courbe", control: modeSelect }),
        field({ id: "curve-type", label: "Tracé", control: typeSelect, hint: "Modifiable à tout moment, aussi depuis la carte de la courbe." }),
        field({ id: "curve-description", label: "Description (facultatif)", control: descriptionInput, className: "full" }),
        axisEditor(draft.x_axis, draft.mode === "surface" ? "Axe X" : "Abscisse (axe X)", "axis-x"),
        draft.y_axis ? axisEditor(draft.y_axis, "Axe Y", "axis-y") : null,
        draft.series.map((series, position) => seriesEditor(series, position)),
        addSeriesButton ? h("div", { class: "field full" }, addSeriesButton) : null,
      ),
    );
  }
  renderForm();

  const cancelButton = h("button", { type: "button", class: "button" }, "Annuler");
  const saveButton = h("button", { type: "button", class: "button primary" }, isEdit ? "Enregistrer" : "Créer la courbe");
  const hasNothingToPlot = state.study.sets.length === 0 || state.study.parameters.length + state.study.outputs.length === 0;
  const { close } = openDialog({
    title: isEdit ? `Modifier la courbe « ${existing.label} »` : "Nouvelle courbe",
    wide: "xl",
    body: [
      hasNothingToPlot
        ? h("p", { class: "muted" }, "Créez d'abord au moins un ensemble et un paramètre (ou une sortie) à tracer.")
        : h("div", { class: "curve-editor" }, formBox, h("section", { class: "curve-preview", "aria-label": "Aperçu" }, h("h3", null, "Aperçu"), preview.element)),
      errorBox.element,
    ],
    footer: [cancelButton, saveButton],
    onClose: () => { clearTimeout(previewTimer); scope.disposeAll(); },
  });
  saveButton.disabled = hasNothingToPlot;
  cancelButton.addEventListener("click", close);
  saveButton.addEventListener("click", async () => {
    const payload = { ...normalizeCurve(draft, context), label: draft.label.trim() || "Courbe" };
    const succeeded = await runWithBusyButton(saveButton, errorBox, async () => {
      await (isEdit ? api.updateCurve(payload) : api.createCurve(payload));
      await reloadStudyAndRefreshViews();
    });
    if (succeeded) close();
  });
}
