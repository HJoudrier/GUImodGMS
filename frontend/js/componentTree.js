// Hiérarchie des composants (sous-composants facultatifs) : fonctions pures, indépendantes du DOM.

/** Composants rangés en profondeur d'abord (parent puis ses enfants), avec leur niveau : [{ component, depth }]. */
export function componentsDepthFirst(components) {
  const names = new Set(components.map((component) => component.name));
  const childrenByParent = new Map();
  for (const component of components) {
    // Un parent inconnu (ne devrait pas arriver) est traité comme « premier niveau » pour ne rien perdre.
    const parentKey = component.parent_component_name && names.has(component.parent_component_name) ? component.parent_component_name : null;
    if (!childrenByParent.has(parentKey)) childrenByParent.set(parentKey, []);
    childrenByParent.get(parentKey).push(component);
  }
  const ordered = [];
  const visit = (parentKey, depth, visited) => {
    for (const component of childrenByParent.get(parentKey) ?? []) {
      if (visited.has(component.name)) continue; // protège d'une boucle improbable
      ordered.push({ component, depth });
      visit(component.name, depth + 1, new Set([...visited, component.name]));
    }
  };
  visit(null, 0, new Set());
  return ordered;
}

/** Enfants directs d'un composant. */
export function childComponents(components, name) {
  return components.filter((component) => component.parent_component_name === name);
}

/** Le composant et tous ses descendants (noms). */
export function descendantNames(components, name) {
  const found = new Set([name]);
  let grew = true;
  while (grew) {
    grew = false;
    for (const component of components) {
      if (component.parent_component_name && found.has(component.parent_component_name) && !found.has(component.name)) {
        found.add(component.name);
        grew = true;
      }
    }
  }
  return found;
}

/** Ancêtres puis le composant lui-même, de la racine vers lui. */
export function componentPath(components, name) {
  const byName = new Map(components.map((component) => [component.name, component]));
  const path = [];
  const seen = new Set();
  let current = byName.get(name);
  while (current && !seen.has(current.name)) {
    path.unshift(current);
    seen.add(current.name);
    current = current.parent_component_name ? byName.get(current.parent_component_name) : undefined;
  }
  return path;
}

/** Libellé lisible « Parent › Enfant ». */
export function componentPathLabel(components, name) {
  return componentPath(components, name).map((component) => component.label).join(" › ") || name;
}

/** Options de liste déroulante, hiérarchie indentée ; `excluded` retire des noms (et leurs descendants si on les y a mis). */
export function componentTreeOptions(components, excluded = new Set()) {
  return componentsDepthFirst(components)
    .filter(({ component }) => !excluded.has(component.name))
    .map(({ component, depth }) => ({ value: component.name, label: `${" ".repeat(depth)}${depth > 0 ? "↳ " : ""}${component.label}` }));
}
