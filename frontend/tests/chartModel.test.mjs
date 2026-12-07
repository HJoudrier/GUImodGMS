// Tests de la logique pure (modèle de graphique, utilitaires de texte). Lancer : node --test frontend/tests
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { buildChartModel, computeStatistics, isTimeAxisSet } from "../js/chartModel.js";
import { generateSequence, parseElementList, parseLooseNumber, parseTupleList, slugifyToIdentifier } from "../js/text.js";

const makeSet = (name, elements, extra = {}) => ({ name, label: name, elements, parent_set_name: null, is_time_axis: false, description: "", ...extra });
const sets = new Map([
  ["t", makeSet("t", ["t1", "t2", "t3"], { is_time_axis: true })],
  ["b", makeSet("b", ["b1", "b2"])],
  ["tsub", makeSet("tsub", ["t1"], { parent_set_name: "t" })],
]);

describe("buildChartModel", () => {
  it("renvoie un scalaire pour un paramètre sans dimension", () => {
    assert.deepEqual(buildChartModel([], [{ index: [], value: 0.9 }], sets), { kind: "scalar", value: 0.9 });
  });
  it("trace une courbe par élément non temporel, avec des trous à null", () => {
    const model = buildChartModel(["b", "t"], [
      { index: ["b1", "t1"], value: 1 }, { index: ["b1", "t3"], value: 3 }, { index: ["b2", "t2"], value: 5 },
    ], sets);
    assert.equal(model.kind, "line");
    assert.deepEqual(model.xLabels, ["t1", "t2", "t3"]);
    assert.deepEqual(model.series, [{ name: "b1", values: [1, null, 3] }, { name: "b2", values: [null, 5, null] }]);
  });
  it("gère l'axe de temps placé en première dimension", () => {
    const model = buildChartModel(["t", "b"], [{ index: ["t2", "b2"], value: 7 }], sets);
    assert.deepEqual(model.series, [{ name: "b2", values: [null, 7, null] }]);
  });
  it("reconnaît un sous-ensemble du temps comme axe de temps", () => {
    assert.equal(isTimeAxisSet(sets.get("tsub"), sets), true);
    assert.equal(isTimeAxisSet(sets.get("b"), sets), false);
  });
  it("utilise des barres pour 1 dimension non temporelle", () => {
    assert.deepEqual(buildChartModel(["b"], [{ index: ["b2"], value: 4 }], sets), { kind: "bar", categories: ["b1", "b2"], values: [null, 4] });
  });
  it("utilise une matrice pour 2 dimensions non temporelles", () => {
    assert.deepEqual(buildChartModel(["b", "b"], [{ index: ["b1", "b2"], value: 2 }], sets),
      { kind: "matrix", rowLabels: ["b1", "b2"], columnLabels: ["b1", "b2"], cells: [[null, 2], [null, null]] });
  });
});

describe("computeStatistics", () => {
  it("ignore les valeurs absentes", () => {
    assert.deepEqual(computeStatistics([1, null, 3]), { minimum: 1, maximum: 3, mean: 2, sum: 4, count: 2 });
    assert.equal(computeStatistics([null]), null);
  });
});

describe("utilitaires de texte", () => {
  it("transforme un libellé en identifiant GAMS valide", () => {
    assert.equal(slugifyToIdentifier("Stockage batteries"), "stockage_batteries");
    assert.equal(slugifyToIdentifier("Éolien (2ᵉ)"), "eolien_2");
    assert.equal(slugifyToIdentifier("3D"), "c_3d");
    assert.equal(slugifyToIdentifier("   "), "");
  });
  it("découpe des n-uplets (séparateurs . , ; tabulation) sans doublons ni lignes vides", () =>
    assert.deepEqual(parseTupleList("i1.j1\n\ni2, j2\ni1;j1\ni3\tj3"), [["i1", "j1"], ["i2", "j2"], ["i3", "j3"]]));
  it("découpe une liste d'éléments sans doublons", () => assert.deepEqual(parseElementList("a, b\nc;a"), ["a", "b", "c"]));
  it("génère des séquences complétées de zéros", () => assert.deepEqual(generateSequence("t", 1, 3, 2), ["t01", "t02", "t03"]));
  it("lit les nombres à virgule décimale et signale les invalides", () => {
    assert.equal(parseLooseNumber("1,5"), 1.5);
    assert.equal(parseLooseNumber(""), null);
    assert.ok(Number.isNaN(parseLooseNumber("abc")));
  });
});
