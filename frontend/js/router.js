// Routeur minimal basé sur l'API History : pas de rechargement de page, liens <a href="/..."> interceptés.

const routes = [];
let currentDispose = null;
let outletElement = null;
let renderToken = 0;

/** Déclare une route : `pattern` avec segments « :nom », `mount(outlet, context)` renvoie une fonction de nettoyage. */
export function addRoute(pattern, mount) {
  const names = [];
  const regexSource = pattern.replace(/:([a-zA-Z]+)/g, (_, name) => {
    names.push(name);
    return "([^/]+)";
  });
  routes.push({ regex: new RegExp(`^${regexSource}$`), names, mount });
}

/** Indique à quel élément le contenu des pages doit être ajouté. */
export function setOutlet(element) {
  outletElement = element;
}

/** Affiche la page correspondant à l'URL courante (nettoie la précédente). */
export async function renderCurrentRoute() {
  const token = ++renderToken;
  if (currentDispose) {
    currentDispose();
    currentDispose = null;
  }
  outletElement.replaceChildren();
  const { pathname, search } = window.location;
  const matched = routes.find((route) => route.regex.test(pathname)) ?? routes[0];
  const match = matched.regex.exec(pathname) ?? [];
  const params = Object.fromEntries(matched.names.map((name, i) => [name, decodeURIComponent(match[i + 1] ?? "")]));
  const dispose = await matched.mount(outletElement, { params, query: new URLSearchParams(search) });
  // Si l'utilisateur a navigué pendant le chargement, on nettoie tout de suite cette page devenue obsolète.
  if (token !== renderToken) dispose?.();
  else currentDispose = dispose ?? null;
}

/** Navigue vers une URL interne (ajoute à l'historique, ou remplace avec `replace`). */
export function navigate(url, { replace = false } = {}) {
  if (replace) window.history.replaceState({}, "", url);
  else window.history.pushState({}, "", url);
  return renderCurrentRoute();
}

/** Active le routeur : écoute les clics sur les liens internes et les boutons précédent/suivant. */
export function startRouter() {
  window.addEventListener("popstate", () => void renderCurrentRoute());
  document.addEventListener("click", (event) => {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const link = event.target instanceof Element ? event.target.closest("a[href]") : null;
    if (!link || link.hasAttribute("download") || link.hasAttribute("data-external") || link.target === "_blank" || link.origin !== window.location.origin || !link.getAttribute("href").startsWith("/")) return;
    event.preventDefault();
    void navigate(link.pathname + link.search);
  });
  return renderCurrentRoute();
}
