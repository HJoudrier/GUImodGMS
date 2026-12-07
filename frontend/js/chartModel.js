// Transforme les valeurs indexées d'un paramètre ou d'une sortie en un modèle prêt à tracer.
// Règle : si une dimension est un axe de temps, elle devient l'axe X et chaque combinaison des autres
// dimensions devient une courbe ; sinon 1 dimension = barres, 2+ dimensions = tableau croisé.

import { cartesianProduct } from "./text.js";

const KEY_SEPARATOR = "\u0000";

/** Vrai si l'ensemble, ou l'un de ses ancêtres, est marqué comme axe de temps. */
export function isTimeAxisSet(set, setsByName) {
  let current = set;
  const visited = new Set();
  while (current && !visited.has(current.name)) {
    if (current.is_time_axis) return true;
    visited.add(current.name);
    current = current.parent_set_name ? setsByName.get(current.parent_set_name) : undefined;
  }
  return false;
}

/** Position de la première dimension qui est un axe de temps, ou -1 s'il n'y en a pas. */
export function findTimeDimensionPosition(dimensionSetNames, setsByName) {
  return dimensionSetNames.findIndex((name) => {
    const set = setsByName.get(name);
    return set !== undefined && isTimeAxisSet(set, setsByName);
  });
}

/**
 * Construit le modèle de tracé adapté aux dimensions fournies :
 * { kind: "scalar", value } | { kind: "line", xLabels, series: [{name, values}] }
 * | { kind: "bar", categories, values } | { kind: "matrix", rowLabels, columnLabels, cells }
 */
export function buildChartModel(dimensionSetNames, entries, setsByName) {
  if (dimensionSetNames.length === 0) {
    return { kind: "scalar", value: entries.length > 0 ? entries[0].value : null };
  }
  const valueByIndexKey = new Map(entries.map((entry) => [entry.index.join(KEY_SEPARATOR), entry.value]));
  const elementsOfDimension = (position) => setsByName.get(dimensionSetNames[position])?.elements ?? [];
  const lookup = (index) => valueByIndexKey.get(index.join(KEY_SEPARATOR)) ?? null;

  const timePosition = findTimeDimensionPosition(dimensionSetNames, setsByName);
  if (timePosition >= 0) {
    const otherPositions = dimensionSetNames.map((_, position) => position).filter((position) => position !== timePosition);
    const xLabels = elementsOfDimension(timePosition);
    // On ne trace que les combinaisons qui ont au moins une valeur, pour éviter des courbes vides.
    const presentCombinations = new Set(entries.map((entry) => otherPositions.map((p) => entry.index[p]).join(KEY_SEPARATOR)));
    const combinations = cartesianProduct(otherPositions.map(elementsOfDimension)).filter(
      (combination) => otherPositions.length === 0 || presentCombinations.has(combination.join(KEY_SEPARATOR)),
    );
    const series = combinations.map((combination) => ({
      name: otherPositions.length === 0 ? "valeur" : combination.join(" · "),
      values: xLabels.map((timeElement) => {
        const index = new Array(dimensionSetNames.length);
        otherPositions.forEach((position, i) => (index[position] = combination[i]));
        index[timePosition] = timeElement;
        return lookup(index);
      }),
    }));
    return { kind: "line", xLabels, series };
  }

  if (dimensionSetNames.length === 1) {
    const categories = elementsOfDimension(0);
    return { kind: "bar", categories, values: categories.map((element) => lookup([element])) };
  }

  const rowLabels = elementsOfDimension(0);
  const columnCombinations = cartesianProduct(dimensionSetNames.slice(1).map((_, i) => elementsOfDimension(i + 1)));
  return {
    kind: "matrix",
    rowLabels,
    columnLabels: columnCombinations.map((combination) => combination.join(" · ")),
    cells: rowLabels.map((row) => columnCombinations.map((combination) => lookup([row, ...combination]))),
  };
}

/** Statistiques simples sur les valeurs présentes (null ignorés) ; null s'il n'y a aucune valeur. */
export function computeStatistics(values) {
  const present = values.filter((value) => value !== null);
  if (present.length === 0) return null;
  const sum = present.reduce((total, value) => total + value, 0);
  return { minimum: Math.min(...present), maximum: Math.max(...present), mean: sum / present.length, sum, count: present.length };
}

/** Affiche un nombre à la française, 3 décimales maximum. */
export function formatNumber(value) {
  if (value === null || value === undefined) return "—";
  return new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 3 }).format(value);
}
