import { describe, expect, it } from "vitest";
import type { SetDefinition } from "../api/types";
import { buildChartModel, computeStatistics, isTimeAxisSet } from "./chartModel";

const makeSet = (name: string, elements: string[], extra: Partial<SetDefinition> = {}): SetDefinition => ({
  name, label: name, elements, parent_set_name: null, is_time_axis: false, description: "", ...extra,
});
const sets = new Map<string, SetDefinition>([
  ["t", makeSet("t", ["t1", "t2", "t3"], { is_time_axis: true })],
  ["b", makeSet("b", ["b1", "b2"])],
  ["tsub", makeSet("tsub", ["t1"], { parent_set_name: "t" })],
]);

describe("buildChartModel", () => {
  it("renvoie un scalaire pour un paramètre sans dimension", () => {
    expect(buildChartModel([], [{ index: [], value: 0.9 }], sets)).toEqual({ kind: "scalar", value: 0.9 });
  });

  it("trace une courbe par élément non temporel, avec des trous à null", () => {
    const model = buildChartModel(["b", "t"], [
      { index: ["b1", "t1"], value: 1 }, { index: ["b1", "t3"], value: 3 }, { index: ["b2", "t2"], value: 5 },
    ], sets);
    expect(model.kind).toBe("line");
    if (model.kind !== "line") return;
    expect(model.xLabels).toEqual(["t1", "t2", "t3"]);
    expect(model.series).toEqual([
      { name: "b1", values: [1, null, 3] },
      { name: "b2", values: [null, 5, null] },
    ]);
  });

  it("gère l'axe de temps placé en première dimension", () => {
    const model = buildChartModel(["t", "b"], [{ index: ["t2", "b2"], value: 7 }], sets);
    if (model.kind !== "line") throw new Error("courbe attendue");
    expect(model.series).toEqual([{ name: "b2", values: [null, 7, null] }]);
  });

  it("reconnaît un sous-ensemble du temps comme axe de temps", () => {
    expect(isTimeAxisSet(sets.get("tsub")!, sets)).toBe(true);
    expect(isTimeAxisSet(sets.get("b")!, sets)).toBe(false);
  });

  it("utilise des barres pour 1 dimension non temporelle", () => {
    expect(buildChartModel(["b"], [{ index: ["b2"], value: 4 }], sets)).toEqual({
      kind: "bar", categories: ["b1", "b2"], values: [null, 4],
    });
  });

  it("utilise une matrice pour 2 dimensions non temporelles", () => {
    const model = buildChartModel(["b", "b"], [{ index: ["b1", "b2"], value: 2 }], sets);
    expect(model).toEqual({ kind: "matrix", rowLabels: ["b1", "b2"], columnLabels: ["b1", "b2"], cells: [[null, 2], [null, null]] });
  });
});

describe("computeStatistics", () => {
  it("ignore les valeurs absentes", () => {
    expect(computeStatistics([1, null, 3])).toEqual({ minimum: 1, maximum: 3, mean: 2, sum: 4, count: 2 });
    expect(computeStatistics([null])).toBeNull();
  });
});
