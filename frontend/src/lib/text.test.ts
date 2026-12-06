import { describe, expect, it } from "vitest";
import { generateSequence, parseElementList, parseLooseNumber, slugifyToIdentifier } from "./text";

describe("text utilities", () => {
  it("slugifies labels into GAMS-safe identifiers", () => {
    expect(slugifyToIdentifier("Stockage batteries")).toBe("stockage_batteries");
    expect(slugifyToIdentifier("Éolien (2ᵉ)")).toBe("eolien_2");
    expect(slugifyToIdentifier("3D")).toBe("c_3d");
    expect(slugifyToIdentifier("   ")).toBe("");
  });
  it("parses element lists and removes duplicates", () => {
    expect(parseElementList("a, b\nc;a")).toEqual(["a", "b", "c"]);
  });
  it("generates padded sequences", () => {
    expect(generateSequence("t", 1, 3, 2)).toEqual(["t01", "t02", "t03"]);
  });
  it("parses numbers with decimal comma and flags invalid ones", () => {
    expect(parseLooseNumber("1,5")).toBe(1.5);
    expect(parseLooseNumber("")).toBeNull();
    expect(Number.isNaN(parseLooseNumber("abc"))).toBe(true);
  });
});
