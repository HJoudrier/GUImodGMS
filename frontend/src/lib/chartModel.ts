// Transforme les valeurs indexées d'un paramètre ou d'une sortie en un modèle prêt à tracer.
// Règle : si une dimension est un axe de temps, elle devient l'axe X et chaque combinaison des autres
// dimensions devient une courbe ; sinon 1 dimension = barres, 2+ dimensions = tableau croisé.

import type { SetDefinition, ValueEntry } from "../api/types";

export type ChartModel =
  | { kind: "scalar"; value: number | null }
  | { kind: "line"; xLabels: string[]; series: SeriesModel[] }
  | { kind: "bar"; categories: string[]; values: (number | null)[] }
  | { kind: "matrix"; rowLabels: string[]; columnLabels: string[]; cells: (number | null)[][] };

export interface SeriesModel {
  name: string;
  values: (number | null)[];
}

/** Vrai si l'ensemble, ou l'un de ses ancêtres, est marqué comme axe de temps. */
export function isTimeAxisSet(set: SetDefinition, setsByName: Map<string, SetDefinition>): boolean {
  let current: SetDefinition | undefined = set;
  const visited = new Set<string>();
  while (current && !visited.has(current.name)) {
    if (current.is_time_axis) return true;
    visited.add(current.name);
    current = current.parent_set_name ? setsByName.get(current.parent_set_name) : undefined;
  }
  return false;
}

/** Position de la première dimension qui est un axe de temps, ou -1 s'il n'y en a pas. */
export function findTimeDimensionPosition(dimensionSetNames: string[], setsByName: Map<string, SetDefinition>): number {
  return dimensionSetNames.findIndex((name) => {
    const set = setsByName.get(name);
    return set !== undefined && isTimeAxisSet(set, setsByName);
  });
}

/** Produit cartésien d'une liste de listes d'éléments, dans l'ordre naturel. */
function cartesianProduct(lists: string[][]): string[][] {
  return lists.reduce<string[][]>((combinations, list) => combinations.flatMap((prefix) => list.map((element) => [...prefix, element])), [[]]);
}

/** Construit le modèle de tracé adapté aux dimensions fournies. */
export function buildChartModel(
  dimensionSetNames: string[],
  entries: ValueEntry[],
  setsByName: Map<string, SetDefinition>,
): ChartModel {
  if (dimensionSetNames.length === 0) {
    return { kind: "scalar", value: entries.length > 0 ? entries[0].value : null };
  }
  const valueByIndexKey = new Map(entries.map((entry) => [entry.index.join("\u0000"), entry.value]));
  const elementsOfDimension = (position: number) => setsByName.get(dimensionSetNames[position])?.elements ?? [];
  const lookup = (index: string[]) => valueByIndexKey.get(index.join("\u0000")) ?? null;

  const timePosition = findTimeDimensionPosition(dimensionSetNames, setsByName);
  if (timePosition >= 0) {
    const otherPositions = dimensionSetNames.map((_, position) => position).filter((position) => position !== timePosition);
    const xLabels = elementsOfDimension(timePosition);
    // On ne trace que les combinaisons qui ont au moins une valeur, pour éviter des courbes vides.
    const presentCombinations = new Set(entries.map((entry) => otherPositions.map((p) => entry.index[p]).join("\u0000")));
    const combinations = cartesianProduct(otherPositions.map(elementsOfDimension)).filter(
      (combination) => otherPositions.length === 0 || presentCombinations.has(combination.join("\u0000")),
    );
    const series = combinations.map((combination) => ({
      name: otherPositions.length === 0 ? "valeur" : combination.join(" · "),
      values: xLabels.map((timeElement) => {
        const index = new Array<string>(dimensionSetNames.length);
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

export interface SeriesStatistics {
  minimum: number;
  maximum: number;
  mean: number;
  sum: number;
  count: number;
}

/** Statistiques simples sur les valeurs présentes (null ignorés) ; null s'il n'y a aucune valeur. */
export function computeStatistics(values: (number | null)[]): SeriesStatistics | null {
  const present = values.filter((value): value is number => value !== null);
  if (present.length === 0) return null;
  const sum = present.reduce((total, value) => total + value, 0);
  return { minimum: Math.min(...present), maximum: Math.max(...present), mean: sum / present.length, sum, count: present.length };
}

/** Affiche un nombre à la française, 3 décimales maximum. */
export function formatNumber(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 3 }).format(value);
}
