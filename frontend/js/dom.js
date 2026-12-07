// Aides de construction du DOM : fonction `h` (hyperscript) et petits utilitaires.
// Tout texte est inséré via des nœuds texte (jamais innerHTML) : pas de risque d'injection.

/**
 * Crée un élément HTML.
 * - `props.class` : classes CSS ; `props.style` : objet de styles ; `onXxx` : écouteur d'évènement ;
 * - propriétés DOM (value, checked, disabled, id, type…) affectées directement, sinon attributs.
 * - `children` : textes, nœuds, tableaux (aplatis), null/false ignorés.
 */
export function h(tag, props, ...children) {
  const element = document.createElement(tag);
  for (const [name, value] of Object.entries(props || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (name === "class") element.className = value;
    else if (name === "style" && typeof value === "object") Object.assign(element.style, value);
    else if (name.startsWith("on") && typeof value === "function") element.addEventListener(name.slice(2).toLowerCase(), value);
    else if (name === "for") element.setAttribute("for", value);
    else if (name.startsWith("aria-") || name === "role" || name === "inputmode" || name === "tabindex" || name === "list") element.setAttribute(name, value === true ? "true" : String(value));
    else if (name in element) element[name] = value;
    else element.setAttribute(name, value === true ? "" : String(value));
  }
  appendChildren(element, children);
  return element;
}

/** Ajoute des enfants (texte, nœuds ou tableaux imbriqués) à un élément. */
export function appendChildren(parent, children) {
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    parent.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
}

/** Vide un élément de tous ses enfants. */
export function clear(element) {
  while (element.firstChild) element.removeChild(element.firstChild);
}

/** Remplace tout le contenu d'un élément. */
export function setChildren(element, ...children) {
  clear(element);
  appendChildren(element, children);
}

/**
 * Regroupe des fonctions de nettoyage (graphiques à détruire, minuteurs à arrêter).
 * Une page crée une portée ; la changer de page ou la recharger appelle `disposeAll`.
 */
export class Scope {
  constructor() { this.disposers = []; }
  /** Enregistre une fonction à appeler au nettoyage. */
  add(disposer) { this.disposers.push(disposer); return disposer; }
  /** Crée une sous-portée nettoyée avec celle-ci. */
  child() { const child = new Scope(); this.add(() => child.disposeAll()); return child; }
  /** Appelle tous les nettoyages, une seule fois. */
  disposeAll() {
    const pending = this.disposers.splice(0);
    pending.forEach((disposer) => { try { disposer(); } catch (error) { console.error(error); } });
  }
}
