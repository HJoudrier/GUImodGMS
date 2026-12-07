import assert from "node:assert/strict";
import { test } from "node:test";
import { childComponents, componentPath, componentPathLabel, componentTreeOptions, componentsDepthFirst, descendantNames } from "../js/componentTree.js";

const components = [
  { name: "site", label: "Site", parent_component_name: null },
  { name: "load", label: "Charge", parent_component_name: "site" },
  { name: "storage", label: "Stockage", parent_component_name: "site" },
  { name: "bess", label: "Batteries", parent_component_name: "storage" },
  { name: "grid", label: "Réseau", parent_component_name: null },
];

test("depth-first order puts each child under its parent with its depth", () => {
  assert.deepEqual(componentsDepthFirst(components).map(({ component, depth }) => [component.name, depth]),
    [["site", 0], ["load", 1], ["storage", 1], ["bess", 2], ["grid", 0]]);
});

test("unknown parents and loops do not lose or repeat components", () => {
  const odd = [{ name: "a", label: "A", parent_component_name: "ghost" }, { name: "b", label: "B", parent_component_name: "c" }, { name: "c", label: "C", parent_component_name: "b" }];
  assert.deepEqual(componentsDepthFirst(odd).map(({ component }) => component.name), ["a"]);
});

test("children, descendants and path", () => {
  assert.deepEqual(childComponents(components, "site").map((c) => c.name), ["load", "storage"]);
  assert.deepEqual([...descendantNames(components, "site")].sort(), ["bess", "load", "site", "storage"]);
  assert.deepEqual(componentPath(components, "bess").map((c) => c.name), ["site", "storage", "bess"]);
  assert.equal(componentPathLabel(components, "bess"), "Site › Stockage › Batteries");
  assert.equal(componentPathLabel(components, "unknown"), "unknown");
});

test("tree options are indented and can exclude a component with its subtree", () => {
  const options = componentTreeOptions(components, descendantNames(components, "storage"));
  assert.deepEqual(options.map((o) => o.value), ["site", "load", "grid"]);
  assert.ok(options[1].label.includes("↳ Charge"));
});

test("files are encoded to base64 in chunks without corrupting bytes", async () => {
  const { encodeFileToBase64 } = await import("../js/api.js");
  const bytes = Uint8Array.from({ length: 100_000 }, (_, i) => i % 256);
  const encoded = await encodeFileToBase64(new File([bytes], "x.gdx"));
  assert.deepEqual(new Uint8Array(Buffer.from(encoded, "base64")), bytes);
});

test("only non-JSON error pages are treated as a missing backend", async () => {
  const { looksLikeMissingBackend } = await import("../js/api.js");
  assert.equal(looksLikeMissingBackend(404, "text/html; charset=utf-8"), true); // serveur statique sans backend
  assert.equal(looksLikeMissingBackend(200, "text/html"), true); // page d'accueil renvoyée à la place de l'API
  assert.equal(looksLikeMissingBackend(502, "text/plain"), true); // proxy sans backend derrière
  assert.equal(looksLikeMissingBackend(503, null), true);
  assert.equal(looksLikeMissingBackend(503, "application/json"), false); // vrai backend : GAMS Transfer absent
  assert.equal(looksLikeMissingBackend(404, "application/json"), false);
  assert.equal(looksLikeMissingBackend(500, "text/plain; charset=utf-8"), false); // erreur interne du backend, pas une absence
  assert.equal(looksLikeMissingBackend(200, "application/json"), false);
});
