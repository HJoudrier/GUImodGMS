import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { buildCurveContext, buildCurveTable, buildSurfaceGrid, emptyCurve, evaluateCurve, evaluateCurveForRuns, normalizeCurve, buildOutputComparisonCurve, defaultComparisonChoices, comparisonAxisPosition, isComparableAsCurve } from "../js/curveModel.js";

const study = {
  sets: [
    { name: "t", label: "Temps", elements: ["t1", "t2", "t3"], is_time_axis: true },
    { name: "u", label: "Unités", elements: ["u1", "u2"] },
  ],
  parameters: [
    { name: "load", label: "Charge", unit: "kW", dimension_set_names: ["t"] },
    { name: "price", label: "Prix", unit: "€", dimension_set_names: ["t"] },
    { name: "cap", label: "Capacité", unit: "kW", dimension_set_names: ["u", "t"] },
    { name: "eff", label: "Rendement", unit: "-", dimension_set_names: [] },
  ],
  outputs: [{ name: "power", label: "Puissance", unit: "kW", dimension_set_names: ["u", "t"] }],
};
const context = buildCurveContext(study);
const data = {
  "parameter:load": [{ index: ["t1"], value: 10 }, { index: ["t2"], value: 20 }, { index: ["t3"], value: 30 }],
  "parameter:price": [{ index: ["t1"], value: 3 }, { index: ["t2"], value: 1 }, { index: ["t3"], value: 2 }],
  "parameter:cap": [{ index: ["u1", "t1"], value: 1 }, { index: ["u1", "t2"], value: 2 }, { index: ["u2", "t1"], value: 5 }, { index: ["u2", "t3"], value: 7 }],
  "output:power": [{ index: ["u1", "t1"], value: 4 }, { index: ["u2", "t1"], value: 6 }, { index: ["u1", "t2"], value: 8 }],
};
const getEntries = (kind, name) => data[`${kind}:${name}`] ?? null;
const point = { mode: "point", element: null };

function curve(overrides) {
  return { ...emptyCurve("xy", null), label: "c", x_axis: { source_kind: "set", source_name: "t", dimension_choices: [] }, ...overrides };
}
const series = (name, kind = "parameter", extra = {}) => ({ quantity_kind: kind, quantity_name: name, dimension_choices: [], label: "", chart_type: null, value_axis: "left", ...extra });

describe("normalizeCurve", () => {
  it("parcourt la dimension de l'axe et déploie les autres en courbes", () => {
    const fixed = normalizeCurve(curve({ series: [series("cap")] }), context);
    assert.deepEqual(fixed.series[0].dimension_choices.map((c) => c.mode), ["all", "point"]);
  });
  it("conserve un choix valide de l'utilisateur et reset un élément disparu", () => {
    const base = curve({ series: [series("cap", "parameter", { dimension_choices: [{ mode: "element", element: "u2" }, point] })] });
    assert.deepEqual(normalizeCurve(base, context).series[0].dimension_choices[0], { mode: "element", element: "u2" });
    base.series[0].dimension_choices[0].element = "zz";
    assert.equal(normalizeCurve(base, context).series[0].dimension_choices[0].mode, "all");
  });
  it("relie un axe « grandeur » aux dimensions de la série", () => {
    const fixed = normalizeCurve(curve({ x_axis: { source_kind: "parameter", source_name: "price", dimension_choices: [] }, series: [series("load")] }), context);
    assert.deepEqual(fixed.x_axis.dimension_choices.map((c) => c.mode), ["point"]);
    assert.deepEqual(fixed.series[0].dimension_choices.map((c) => c.mode), ["point"]);
  });
  it("une surface fixe le premier élément des dimensions restantes", () => {
    const surface = normalizeCurve({ ...emptyCurve("surface", null), x_axis: { source_kind: "set", source_name: "t", dimension_choices: [] }, y_axis: { source_kind: "set", source_name: "u", dimension_choices: [] }, series: [series("cap")] }, context);
    assert.deepEqual(surface.series[0].dimension_choices.map((c) => c.mode), ["point", "point"]);
    const slice = normalizeCurve({ ...surface, y_axis: { source_kind: "set", source_name: "t", dimension_choices: [] }, x_axis: { source_kind: "set", source_name: "t", dimension_choices: [] } }, context);
    assert.equal(slice.series[0].dimension_choices[0].mode, "element");
  });
});

describe("evaluateCurve (2D)", () => {
  it("une courbe par élément, alignée sur l'ensemble de l'axe", () => {
    const result = evaluateCurve(normalizeCurve(curve({ series: [series("cap")] }), context), context, getEntries);
    assert.deepEqual(result.errors, []);
    assert.deepEqual(result.series.map((s) => s.name), ["Capacité · u1", "Capacité · u2"]);
    assert.deepEqual(result.series[1].points, [{ coords: ["t1"], value: 5 }, { coords: ["t3"], value: 7 }]);
    assert.deepEqual(result.axes[0].categories, ["t1", "t2", "t3"]);
  });
  it("somme et moyenne sur une dimension", () => {
    const sum = normalizeCurve(curve({ series: [series("cap", "parameter", { dimension_choices: [{ mode: "sum", element: null }, point] })] }), context);
    assert.deepEqual(evaluateCurve(sum, context, getEntries).series[0].points.map((p) => p.value), [6, 2, 7]);
    const mean = structuredClone(sum); mean.series[0].dimension_choices[0].mode = "mean";
    assert.deepEqual(evaluateCurve(mean, context, getEntries).series[0].points.map((p) => p.value), [3, 2, 7]);
  });
  it("une grandeur en fonction d'une autre (jointure par t), triable par abscisse", () => {
    const xy = normalizeCurve(curve({ chart_type: "scatter", x_axis: { source_kind: "parameter", source_name: "price", dimension_choices: [] }, series: [series("load")] }), context);
    const result = evaluateCurve(xy, context, getEntries);
    assert.deepEqual(result.errors, []);
    assert.deepEqual(result.series[0].points.map((p) => [p.coords[0], p.value]), [[3, 10], [1, 20], [2, 30]]);
    assert.equal(result.axes[0].kind, "value");
    const table = buildCurveTable(result);
    assert.deepEqual(table.rowLabels, ["1", "2", "3"]);
    assert.deepEqual(table.cells.map((row) => row[0]), [20, 30, 10]);
  });
  it("signale les incohérences et les valeurs absentes", () => {
    const wrong = curve({ series: [series("cap", "parameter", { dimension_choices: [point, point] })] });
    assert.match(evaluateCurve(wrong, context, getEntries).errors[0], /en trop|aucune dimension/);
    const missing = evaluateCurve(normalizeCurve(curve({ series: [series("power", "output")] }), context), context, () => null);
    assert.equal(missing.series.length, 0);
    assert.match(missing.warnings[0], /pas de valeurs/);
    assert.match(evaluateCurve(curve({ series: [] }), context, getEntries).errors[0], /au moins une grandeur/);
  });
});

describe("surfaces", () => {
  const surface = normalizeCurve({ ...emptyCurve("surface", null), x_axis: { source_kind: "set", source_name: "t", dimension_choices: [] }, y_axis: { source_kind: "set", source_name: "u", dimension_choices: [] }, series: [series("cap")] }, context);
  it("construit la grille z[ligne = axe Y][colonne = axe X]", () => {
    const result = evaluateCurve(surface, context, getEntries);
    assert.deepEqual(result.errors, []);
    const grid = buildSurfaceGrid(result);
    assert.deepEqual(grid.matrix, [[1, 2, null], [5, null, 7]]);
    assert.deepEqual(buildCurveTable(result).cells, grid.matrix);
  });
  it("accepte deux axes « grandeur » (nuage de points)", () => {
    const scatter = normalizeCurve({ ...emptyCurve("surface", null), chart_type: "scatter3d",
      x_axis: { source_kind: "parameter", source_name: "load", dimension_choices: [] }, y_axis: { source_kind: "parameter", source_name: "price", dimension_choices: [] }, series: [series("price")] }, context);
    const result = evaluateCurve(scatter, context, getEntries);
    assert.deepEqual(result.errors, []);
    assert.deepEqual(result.series[0].points.map((p) => p.coords), [[10, 3], [20, 1], [30, 2]]);
  });
});

describe("evaluateCurveForRuns", () => {
  const runs = [{ run_id: "r1", label: "Base" }, { run_id: "r2", label: "Variante" }];
  const outputsByRun = {
    r1: [{ index: ["u1", "t1"], value: 4 }, { index: ["u1", "t2"], value: 8 }],
    r2: [{ index: ["u1", "t1"], value: 5 }, { index: ["u1", "t2"], value: 6 }, { index: ["u1", "t3"], value: 1 }],
  };
  const getRunEntries = (runId, kind, name) => (kind === "output" ? (outputsByRun[runId] ?? null) : getEntries(kind, name));
  const choices = [{ mode: "element", element: "u1" }, point];
  const comparedCurve = curve({ series: [series("power", "output", { dimension_choices: choices }), series("load", "parameter", { dimension_choices: [point] })] });

  it("trace une série de sortie par calcul et le paramètre une seule fois", () => {
    const evaluation = evaluateCurveForRuns(comparedCurve, context, runs, getRunEntries);
    assert.deepEqual(evaluation.series.map((s) => s.name), ["Puissance · Base", "Charge", "Puissance · Variante"]);
    assert.deepEqual(evaluation.series[2].points.map((p) => p.value), [5, 6, 1]);
  });
  it("avec un seul calcul, ne change pas les noms", () => {
    const evaluation = evaluateCurveForRuns(comparedCurve, context, [runs[0]], getRunEntries);
    assert.deepEqual(evaluation.series.map((s) => s.name), ["Puissance", "Charge"]);
  });
  it("calcule l'écart avec le premier calcul sur les points communs", () => {
    const evaluation = evaluateCurveForRuns(comparedCurve, context, runs, getRunEntries, { deltaAgainstFirst: true });
    const delta = evaluation.series.find((s) => s.name.includes("−"));
    assert.equal(delta.name, "Puissance · Variante − Base");
    assert.deepEqual(delta.points.map((p) => p.value), [1, -2]); // t3 absent de la référence : ignoré
    assert.ok(!evaluation.series.some((s) => s.name === "Puissance · Base"));
  });
  it("signale un calcul sans la sortie, en le nommant", () => {
    const evaluation = evaluateCurveForRuns(comparedCurve, context, [...runs, { run_id: "r3", label: "Vide" }], getRunEntries);
    assert.ok(evaluation.warnings.some((message) => message.startsWith("Vide :")));
  });
});

describe("courbe de comparaison d'une sortie", () => {
  const power = study.outputs[0];
  it("met le temps en abscisse et additionne les autres dimensions", () => {
    assert.equal(comparisonAxisPosition(power, context), 1);
    const choices = defaultComparisonChoices(power, context);
    assert.deepEqual(choices, [{ mode: "sum", element: null }, null]);
    const synthetic = buildOutputComparisonCurve(power, context, choices);
    assert.deepEqual(synthetic.series[0].dimension_choices.map((c) => c.mode), ["sum", "point"]);
    assert.equal(synthetic.x_axis.source_name, "t");
  });
  it("produit une courbe évaluable pour plusieurs calculs", () => {
    const synthetic = buildOutputComparisonCurve(power, context, [{ mode: "element", element: "u1" }, null]);
    const runs = [{ run_id: "r1", label: "A" }, { run_id: "r2", label: "B" }];
    const evaluation = evaluateCurveForRuns(synthetic, context, runs, (runId, kind, name) => (kind === "output" ? data["output:power"].map((e) => ({ ...e, value: e.value * (runId === "r2" ? 2 : 1) })) : null));
    assert.deepEqual(evaluation.errors, []);
    assert.deepEqual(evaluation.series.map((s) => s.name), ["Puissance · A", "Puissance · B"]);
    assert.deepEqual(evaluation.series[1].points.map((p) => p.value), [8, 16]);
  });
  it("ne propose pas de courbe pour une sortie sans dimension", () => {
    assert.equal(isComparableAsCurve({ dimension_set_names: [] }), false);
    assert.equal(isComparableAsCurve(power), true);
  });
});
