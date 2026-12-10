// Modèle des courbes personnalisées : réparation d'un brouillon (traitement de chaque dimension) et évaluation
// des valeurs à tracer. Fonctions pures (aucun DOM), testées avec `node --test`.
//
// Vocabulaire (identique au backend) :
//  - une courbe a 1 axe (2D) ou 2 axes (surface) ; un axe est un ensemble (« set », catégories) ou une grandeur
//    (« parameter » / « output », valeurs numériques) ;
//  - chaque dimension d'une grandeur reçoit un traitement : point (parcourue), all (une courbe par élément),
//    sum / mean (agrégée) ou element (fixée à un élément).

export const XY_CHART_TYPES = [
  { id: "line", label: "Courbe" },
  { id: "smooth", label: "Courbe lissée" },
  { id: "step", label: "Escalier (valeur tenue après le point)" },
  { id: "step_start", label: "Escalier (valeur tenue avant le point)" },
  { id: "step_middle", label: "Escalier (centré)" },
  { id: "area", label: "Aire" },
  { id: "stacked_area", label: "Aire empilée" },
  { id: "bar", label: "Histogramme" },
  { id: "stacked_bar", label: "Histogramme empilé" },
  { id: "scatter", label: "Nuage de points" },
];
export const SURFACE_CHART_TYPES = [
  { id: "surface3d", label: "Surface 3D" },
  { id: "heatmap", label: "Carte de chaleur" },
  { id: "bar3d", label: "Barres 3D" },
  { id: "scatter3d", label: "Nuage 3D" },
];
/** Types de tracé qui exigent un axe en catégories. */
export const CATEGORY_ONLY_TYPES = ["bar", "stacked_bar"];

export const DIMENSION_MODE_LABELS = {
  point: "Parcourue (un point par élément)",
  all: "Une courbe par élément",
  sum: "Somme",
  mean: "Moyenne",
  element: "Un élément fixe",
};

const KEY_SEPARATOR = "\u0000";

/** Libellé d'un type de tracé. */
export function chartTypeLabel(chartType) {
  return [...XY_CHART_TYPES, ...SURFACE_CHART_TYPES].find((type) => type.id === chartType)?.label ?? chartType;
}

/** Contexte de calcul : ensembles et définitions indexés par nom. */
export function buildCurveContext(study) {
  return {
    setsByName: new Map(study.sets.map((set) => [set.name, set])),
    parametersByName: new Map(study.parameters.map((parameter) => [parameter.name, parameter])),
    outputsByName: new Map(study.outputs.map((output) => [output.name, output])),
  };
}

/** Définition (paramètre ou sortie) d'une grandeur, ou undefined si elle n'existe plus. */
export function quantityOf(kind, name, context) {
  return (kind === "parameter" ? context.parametersByName : context.outputsByName).get(name);
}

/** Ensembles de définition d'une grandeur (liste vide si inconnue). */
function dimensionsOf(kind, name, context) {
  return quantityOf(kind, name, context)?.dimension_set_names ?? [];
}

/** Axes d'une courbe sous forme de liste (1 pour une courbe 2D, 2 pour une surface). */
export function axesOf(curve) {
  return [curve.x_axis, curve.mode === "surface" ? curve.y_axis : null].filter(Boolean);
}

const isSetAxis = (axis) => axis.source_kind === "set";

/**
 * Positions « parcourues » d'une série : celles que les axes « ensemble » consomment (une par axe, la première dimension
 * de même ensemble) puis, pour chaque axe « grandeur », la correspondance entre ses dimensions parcourues et celles de la série.
 * Renvoie { setAxisPositions: Map(axeIndex -> position), quantityAxisMatches: Map(axeIndex -> [[positionAxe, positionSérie]]), errors }.
 */
export function planPointPositions(seriesDimensions, seriesChoices, axes, context, owner) {
  const errors = [];
  const free = seriesChoices.map((choice, position) => (choice.mode === "point" ? position : -1)).filter((position) => position >= 0);
  const setAxisPositions = new Map();
  axes.forEach((axis, axisIndex) => {
    if (!isSetAxis(axis)) return;
    const position = free.find((candidate) => seriesDimensions[candidate] === axis.source_name);
    if (position === undefined) {
      errors.push(`${owner} : aucune dimension « ${axis.source_name} » à parcourir pour l'axe « ${axis.source_name} ».`);
      return;
    }
    free.splice(free.indexOf(position), 1);
    setAxisPositions.set(axisIndex, position);
  });
  const quantityAxes = axes.map((axis, axisIndex) => ({ axis, axisIndex })).filter(({ axis }) => !isSetAxis(axis));
  if (quantityAxes.length === 0 && free.length > 0) {
    errors.push(`${owner} : dimension(s) à parcourir en trop (${free.map((p) => seriesDimensions[p]).join(", ")}) : agrégez-les, fixez-les ou déployez-les en courbes.`);
  }
  const quantityAxisMatches = new Map();
  for (const { axis, axisIndex } of quantityAxes) {
    const axisDimensions = dimensionsOf(axis.source_kind, axis.source_name, context);
    const available = [...free];
    const matches = [];
    (axis.dimension_choices ?? []).forEach((choice, axisPosition) => {
      if (choice.mode !== "point") return;
      const seriesPosition = available.find((candidate) => seriesDimensions[candidate] === axisDimensions[axisPosition]);
      if (seriesPosition === undefined) {
        errors.push(`${owner} : la dimension « ${axisDimensions[axisPosition]} » de l'axe « ${axis.source_name} » n'a pas de correspondance dans la série.`);
        return;
      }
      available.splice(available.indexOf(seriesPosition), 1);
      matches.push([axisPosition, seriesPosition]);
    });
    if (matches.length === 0) errors.push(`Axe « ${axis.source_name} » : au moins une dimension doit être parcourue pour relier ses valeurs à la série.`);
    quantityAxisMatches.set(axisIndex, matches);
  }
  return { setAxisPositions, quantityAxisMatches, errors };
}

/** Traitement par défaut d'une dimension qui n'est ni parcourue ni choisie : une courbe par élément (2D) ou le premier élément (surface). */
function defaultDimensionChoice(setName, curve, context) {
  if (curve.mode !== "surface") return { mode: "all", element: null };
  const firstElement = context.setsByName.get(setName)?.elements[0];
  return firstElement === undefined ? { mode: "sum", element: null } : { mode: "element", element: firstElement };
}

/** Un traitement existant reste valable s'il est connu et, pour « element », si l'élément existe encore. */
function isChoiceStillValid(choice, setName, curve, context) {
  if (!choice || choice.mode === "point") return false;
  if (choice.mode === "all") return curve.mode !== "surface";
  if (choice.mode === "element") return context.setsByName.get(setName)?.elements.includes(choice.element) ?? false;
  return choice.mode === "sum" || choice.mode === "mean";
}

/** Positions des dimensions d'une série que les axes « ensemble » consomment (la première dimension de même ensemble, par axe). */
function positionsConsumedBySetAxes(dimensions, axes) {
  const taken = new Set();
  for (const axis of axes) {
    if (!isSetAxis(axis)) continue;
    const position = dimensions.findIndex((name, index) => name === axis.source_name && !taken.has(index));
    if (position >= 0) taken.add(position);
  }
  return taken;
}

/** Positions des dimensions d'une série libres pour relier un axe « grandeur » : celles que les axes « ensemble » n'ont pas prises. */
function matchAxisToSeries(dimensions, taken, axisDimensions, axisChoices) {
  const available = dimensions.map((_, index) => index).filter((index) => !taken.has(index));
  const matches = [];
  axisChoices.forEach((choice, axisPosition) => {
    if (choice.mode !== "point") return;
    const position = available.find((index) => dimensions[index] === axisDimensions[axisPosition]);
    if (position === undefined) return;
    available.splice(available.indexOf(position), 1);
    matches.push([axisPosition, position]);
  });
  return matches;
}

/**
 * Répare un brouillon : aligne les traitements de dimensions sur les grandeurs choisies, impose « parcourue » aux
 * dimensions que les axes consomment et conserve les choix valides de l'utilisateur. Ne modifie pas son argument.
 */
export function normalizeCurve(curve, context) {
  const next = structuredClone(curve);
  const axes = axesOf(next);
  const firstSeries = next.series[0];
  const firstDimensions = firstSeries ? dimensionsOf(firstSeries.quantity_kind, firstSeries.quantity_name, context) : [];
  const takenInFirstSeries = positionsConsumedBySetAxes(firstDimensions, axes);

  // 1. Axes « grandeur » : un choix valide est conservé ; sinon la dimension est parcourue si la première série la possède, agrégée sinon.
  for (const axis of axes) {
    if (isSetAxis(axis)) { axis.dimension_choices = []; continue; }
    const axisDimensions = dimensionsOf(axis.source_kind, axis.source_name, context);
    const previous = axis.dimension_choices?.length === axisDimensions.length ? axis.dimension_choices : [];
    const available = firstDimensions.map((_, index) => index).filter((index) => !takenInFirstSeries.has(index));
    axis.dimension_choices = axisDimensions.map((setName, axisPosition) => {
      const existing = previous[axisPosition];
      const matching = available.find((index) => firstDimensions[index] === setName);
      if (existing?.mode === "point" && matching !== undefined) { available.splice(available.indexOf(matching), 1); return { mode: "point", element: null }; }
      if (existing && existing.mode !== "point" && existing.mode !== "all" && isChoiceStillValid(existing, setName, { mode: "xy" }, context)) {
        return { mode: existing.mode, element: existing.mode === "element" ? existing.element : null };
      }
      if (!existing && matching !== undefined) { available.splice(available.indexOf(matching), 1); return { mode: "point", element: null }; }
      return { mode: "sum", element: null };
    });
  }

  // 2. Séries : parcourues = dimensions consommées par les axes ; le reste garde le choix de l'utilisateur ou prend le défaut.
  for (const series of next.series) {
    const dimensions = dimensionsOf(series.quantity_kind, series.quantity_name, context);
    const previous = series.dimension_choices?.length === dimensions.length ? series.dimension_choices : [];
    const forcedPoints = positionsConsumedBySetAxes(dimensions, axes);
    const taken = new Set(forcedPoints);
    for (const axis of axes) {
      if (isSetAxis(axis)) continue;
      const axisDimensions = dimensionsOf(axis.source_kind, axis.source_name, context);
      matchAxisToSeries(dimensions, taken, axisDimensions, axis.dimension_choices).forEach(([, position]) => forcedPoints.add(position));
    }
    series.dimension_choices = dimensions.map((setName, position) => {
      if (forcedPoints.has(position)) return { mode: "point", element: null };
      const existing = previous[position];
      if (isChoiceStillValid(existing, setName, next, context)) return { mode: existing.mode, element: existing.mode === "element" ? existing.element : null };
      return defaultDimensionChoice(setName, next, context);
    });
    if (next.mode === "surface") series.value_axis = "left";
    const allowedTypes = (next.mode === "surface" ? SURFACE_CHART_TYPES : XY_CHART_TYPES).map((type) => type.id);
    if (series.chart_type && !allowedTypes.includes(series.chart_type)) series.chart_type = null;
    if (series.chart_type && axes.some((axis) => !isSetAxis(axis)) && CATEGORY_ONLY_TYPES.includes(series.chart_type)) series.chart_type = null;
  }
  return next;
}

// ---------------------------------------------------------------------- évaluation

/** Agrégat d'une case : somme si une dimension est sommée, moyenne sinon (ou valeur seule). */
function cellValue(cell, aggregatesWithSum) {
  return aggregatesWithSum ? cell.sum : cell.sum / cell.count;
}

/**
 * Regroupe les valeurs d'une grandeur : filtre les éléments fixés, agrège les dimensions sommées/moyennées, et classe
 * par groupe (dimensions « une courbe par élément ») puis par point (dimensions parcourues).
 * Renvoie Map(clé de groupe -> { groupElements, cells: Map(clé de point -> { pointIndex, value }) }).
 */
function groupEntries(entries, choices) {
  const pointPositions = choices.map((c, i) => (c.mode === "point" ? i : -1)).filter((i) => i >= 0);
  const groupPositions = choices.map((c, i) => (c.mode === "all" ? i : -1)).filter((i) => i >= 0);
  const aggregatesWithSum = choices.some((choice) => choice.mode === "sum");
  const groups = new Map();
  for (const { index, value } of entries) {
    if (value === null || value === undefined || !Number.isFinite(value)) continue;
    if (choices.some((choice, position) => choice.mode === "element" && index[position] !== choice.element)) continue;
    const groupElements = groupPositions.map((position) => index[position]);
    const groupKey = groupElements.join(KEY_SEPARATOR);
    const pointIndex = pointPositions.map((position) => index[position]);
    const pointKey = pointIndex.join(KEY_SEPARATOR);
    if (!groups.has(groupKey)) groups.set(groupKey, { groupElements, cells: new Map() });
    const cells = groups.get(groupKey).cells;
    const cell = cells.get(pointKey) ?? { pointIndex, sum: 0, count: 0 };
    cell.sum += value;
    cell.count += 1;
    cells.set(pointKey, cell);
  }
  for (const group of groups.values()) {
    for (const cell of group.cells.values()) cell.value = cellValue(cell, aggregatesWithSum);
  }
  return { groups, pointPositions };
}

/** Valeurs d'un axe « grandeur » : Map(clé des dimensions parcourues -> nombre). */
function buildAxisLookup(axis, entries) {
  const { groups } = groupEntries(entries, axis.dimension_choices);
  const lookup = new Map();
  const only = groups.get("");
  only?.cells.forEach((cell, key) => lookup.set(key, cell.value));
  return lookup;
}

/** Texte « nom (unité) » d'une grandeur, pour titres d'axes. */
function describeQuantity(kind, name, context) {
  const quantity = quantityOf(kind, name, context);
  return { label: quantity?.label ?? name, unit: quantity?.unit && quantity.unit !== "-" ? quantity.unit : "" };
}

/**
 * Calcule ce qu'il faut tracer. `getEntries(kind, name)` renvoie les valeurs { index, value } d'une grandeur, ou null si
 * elles sont indisponibles (ex. sortie absente du calcul). Renvoie :
 * { errors, warnings, axes: [{ kind: "category"|"value", title, unit, categories? }], series: [{ id, name, chartType, valueAxis, unit, points: [{ coords, value }] }] }
 */
export function evaluateCurve(curve, context, getEntries) {
  const errors = [];
  const warnings = [];
  const axes = axesOf(curve);
  if (!curve.series.length) errors.push("Ajoutez au moins une grandeur à tracer.");
  const axisViews = axes.map((axis) => {
    if (isSetAxis(axis)) {
      const set = context.setsByName.get(axis.source_name);
      if (!set || set.dimension_set_names?.length) { errors.push(`Axe : ensemble « ${axis.source_name} » introuvable.`); return { kind: "category", title: axis.source_name, unit: "", categories: [] }; }
      return { kind: "category", title: axis.label || set.label || set.name, unit: "", categories: [...set.elements] };
    }
    const quantity = describeQuantity(axis.source_kind, axis.source_name, context);
    if (!quantityOf(axis.source_kind, axis.source_name, context)) errors.push(`Axe : « ${axis.source_name} » introuvable.`);
    return { kind: "value", title: axis.label || quantity.label, unit: quantity.unit };
  });

  const axisLookups = axes.map((axis) => {
    if (isSetAxis(axis) || !quantityOf(axis.source_kind, axis.source_name, context)) return null;
    const entries = getEntries(axis.source_kind, axis.source_name);
    if (entries === null) { warnings.push(`Valeurs de « ${axis.source_name} » indisponibles pour ce calcul.`); return new Map(); }
    return buildAxisLookup(axis, entries);
  });

  const series = [];
  curve.series.forEach((seriesDefinition, seriesPosition) => {
    const quantity = quantityOf(seriesDefinition.quantity_kind, seriesDefinition.quantity_name, context);
    if (!quantity) { errors.push(`« ${seriesDefinition.quantity_name} » introuvable.`); return; }
    const owner = `Série « ${seriesDefinition.quantity_name} »`;
    const choices = seriesDefinition.dimension_choices ?? [];
    const dimensions = quantity.dimension_set_names;
    if (choices.length !== dimensions.length) { errors.push(`${owner} : ${dimensions.length} dimension(s) attendue(s).`); return; }
    const plan = planPointPositions(dimensions, choices, axes, context, owner);
    if (plan.errors.length > 0) { errors.push(...plan.errors); return; }
    const entries = getEntries(seriesDefinition.quantity_kind, seriesDefinition.quantity_name);
    if (entries === null) { warnings.push(`« ${quantity.label} » n'a pas de valeurs pour ce calcul.`); return; }
    const { groups, pointPositions } = groupEntries(entries, choices);
    const baseName = seriesDefinition.label || quantity.label;
    const unit = quantity.unit && quantity.unit !== "-" ? quantity.unit : "";
    for (const [groupKey, group] of groups) {
      const points = [];
      for (const cell of group.cells.values()) {
        const coords = [];
        let complete = true;
        axes.forEach((axis, axisIndex) => {
          if (isSetAxis(axis)) {
            coords.push(cell.pointIndex[pointPositions.indexOf(plan.setAxisPositions.get(axisIndex))]);
            return;
          }
          const key = plan.quantityAxisMatches.get(axisIndex).map(([, seriesPositionOfDimension]) => cell.pointIndex[pointPositions.indexOf(seriesPositionOfDimension)]).join(KEY_SEPARATOR);
          const axisValue = axisLookups[axisIndex]?.get(key);
          if (axisValue === undefined) complete = false; else coords.push(axisValue);
        });
        if (complete) points.push({ coords, value: cell.value });
      }
      const suffix = group.groupElements.join(" · ");
      series.push({
        id: `${seriesPosition}:${groupKey}`,
        name: suffix ? `${baseName} · ${suffix}` : baseName,
        chartType: seriesDefinition.chart_type ?? curve.chart_type,
        valueAxis: seriesDefinition.value_axis ?? "left",
        unit,
        quantityKind: seriesDefinition.quantity_kind,
        points,
      });
    }
    if (groups.size === 0) warnings.push(`« ${quantity.label} » n'a aucune valeur à tracer avec ces réglages.`);
  });
  return { errors, warnings, axes: axisViews, series };
}

/** Clé d'un point (ses coordonnées) pour retrouver le même point d'une série à l'autre. */
const coordinatesKey = (point) => point.coords.join(KEY_SEPARATOR);

/**
 * Évalue une courbe 2D pour PLUSIEURS calculs : les séries « sortie » sont tracées une fois par calcul (nom suffixé par le
 * calcul), les séries « paramètre » une seule fois. `getEntries(runId, kind, name)` renvoie les valeurs d'une grandeur
 * (runId vaut null pour un paramètre). Avec `deltaAgainstFirst`, les séries « sortie » des calculs suivants deviennent
 * l'écart avec le premier calcul (qui n'est plus tracé). Renvoie la même forme que `evaluateCurve`.
 */
export function evaluateCurveForRuns(curve, context, runs, getEntries, { deltaAgainstFirst = false } = {}) {
  const merged = { errors: [], warnings: [], axes: [], series: [] };
  const referenceSeries = new Map(); // id de série -> Map(clé de point -> valeur), calcul de référence
  const isComparison = runs.length > 1;
  runs.forEach((run, runPosition) => {
    const evaluation = evaluateCurve(curve, context, (kind, name) => getEntries(kind === "output" ? run.run_id : null, kind, name));
    if (runPosition === 0) { merged.axes = evaluation.axes; merged.errors = evaluation.errors; }
    merged.warnings.push(...evaluation.warnings.map((message) => (isComparison ? `${run.label} : ${message}` : message)));
    for (const series of evaluation.series) {
      if (series.quantityKind !== "output") {
        if (runPosition === 0) merged.series.push(series); // un paramètre ne dépend pas du calcul
        continue;
      }
      if (!isComparison) { merged.series.push(series); continue; }
      if (runPosition === 0) {
        referenceSeries.set(series.id, new Map(series.points.map((point) => [coordinatesKey(point), point.value])));
        if (deltaAgainstFirst) continue; // la référence vaut 0 par définition : on ne la trace pas
        merged.series.push({ ...series, id: `${run.run_id}|${series.id}`, name: `${series.name} · ${run.label}` });
        continue;
      }
      if (!deltaAgainstFirst) { merged.series.push({ ...series, id: `${run.run_id}|${series.id}`, name: `${series.name} · ${run.label}` }); continue; }
      const reference = referenceSeries.get(series.id) ?? new Map();
      const points = series.points
        .filter((point) => reference.has(coordinatesKey(point)))
        .map((point) => ({ coords: point.coords, value: point.value - reference.get(coordinatesKey(point)) }));
      merged.series.push({ ...series, id: `${run.run_id}|${series.id}`, name: `${series.name} · ${run.label} − ${runs[0].label}`, points });
    }
  });
  return merged;
}

/** Surface : valeurs de chaque axe (catégories ou nombres triés) et matrice z[ligneY][colonneX] (null si absente). */
export function buildSurfaceGrid(evaluation) {
  const [xView, yView] = evaluation.axes;
  const points = evaluation.series[0]?.points ?? [];
  const numericValues = (position) => [...new Set(points.map((point) => point.coords[position]))].sort((a, b) => a - b);
  const xValues = xView.kind === "category" ? xView.categories : numericValues(0);
  const yValues = yView.kind === "category" ? yView.categories : numericValues(1);
  const xIndex = new Map(xValues.map((value, index) => [value, index]));
  const yIndex = new Map(yValues.map((value, index) => [value, index]));
  const matrix = yValues.map(() => xValues.map(() => null));
  for (const point of points) {
    const column = xIndex.get(point.coords[0]);
    const row = yIndex.get(point.coords[1]);
    if (column !== undefined && row !== undefined) matrix[row][column] = point.value;
  }
  return { xValues, yValues, matrix };
}

/**
 * Tableau de lecture d'une évaluation : { rowHeader, rowLabels, columnLabels, cells }.
 * 2D : une ligne par abscisse, une colonne par série ; surface : lignes = axe Y, colonnes = axe X.
 */
export function buildCurveTable(evaluation, formatCoordinate = String) {
  if (evaluation.axes.length === 2) {
    const { xValues, yValues, matrix } = buildSurfaceGrid(evaluation);
    return { rowHeader: evaluation.axes[1].title, rowLabels: yValues.map(formatCoordinate), columnLabels: xValues.map(formatCoordinate), cells: matrix };
  }
  const [xView] = evaluation.axes;
  const abscissas = xView.kind === "category"
    ? xView.categories
    : [...new Set(evaluation.series.flatMap((serie) => serie.points.map((point) => point.coords[0])))].sort((a, b) => a - b);
  const lookups = evaluation.series.map((serie) => new Map(serie.points.map((point) => [point.coords[0], point.value])));
  return {
    rowHeader: xView.title, rowLabels: abscissas.map(formatCoordinate), columnLabels: evaluation.series.map((serie) => serie.name),
    cells: abscissas.map((abscissa) => lookups.map((lookup) => lookup.get(abscissa) ?? null)),
  };
}

/** Courbe vierge pour le dialogue de création. */
export function emptyCurve(mode, componentName) {
  return {
    curve_id: "", label: "", description: "", mode, component_name: componentName ?? null,
    chart_type: mode === "surface" ? "surface3d" : "line",
    x_axis: { source_kind: "set", source_name: "", dimension_choices: [], label: "" },
    y_axis: mode === "surface" ? { source_kind: "set", source_name: "", dimension_choices: [], label: "" } : null,
    series: [],
  };
}

// ---------------------------------------------------------------------- comparaison de calculs

/** Indice de la dimension d'une sortie tracée en abscisse : l'axe de temps s'il y en a un, sinon la première dimension. */
export function comparisonAxisPosition(output, context) {
  const timePosition = output.dimension_set_names.findIndex((name) => context.setsByName.get(name)?.is_time_axis);
  return timePosition >= 0 ? timePosition : 0;
}

/** Traitements par défaut des autres dimensions d'une sortie (somme), alignés sur ses dimensions ; null à la position de l'abscisse. */
export function defaultComparisonChoices(output, context) {
  const axisPosition = comparisonAxisPosition(output, context);
  return output.dimension_set_names.map((_, position) => (position === axisPosition ? null : { mode: "sum", element: null }));
}

/**
 * Courbe 2D synthétique pour comparer une sortie entre calculs : abscisse = `comparisonAxisPosition`, autres dimensions
 * traitées selon `choices` (voir `defaultComparisonChoices`). Une sortie sans dimension n'est pas
 * concernée (voir `isComparableAsCurve`) : elle se compare dans un tableau.
 */
export function buildOutputComparisonCurve(output, context, choices, chartType = "line") {
  const axisPosition = comparisonAxisPosition(output, context);
  return {
    curve_id: `compare-${output.name}`, label: output.label, description: "", mode: "xy", component_name: null, chart_type: chartType,
    x_axis: { source_kind: "set", source_name: output.dimension_set_names[axisPosition], dimension_choices: [], label: "" },
    y_axis: null,
    series: [{
      quantity_kind: "output", quantity_name: output.name, label: "", chart_type: null, value_axis: "left",
      dimension_choices: choices.map((choice, position) => (position === axisPosition || !choice ? { mode: "point", element: null } : choice)),
    }],
  };
}

/** Vrai si la sortie a au moins une dimension (sinon c'est un indicateur unique, comparé dans un tableau). */
export const isComparableAsCurve = (output) => output.dimension_set_names.length > 0;
