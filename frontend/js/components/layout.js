// Cadre de l'application : barre latérale de navigation et zone de contenu.

import { componentsDepthFirst } from "../componentTree.js";
import { h, setChildren } from "../dom.js";
import { icon } from "../icons.js";
import { state } from "../state.js";
import { currentTheme, toggleTheme } from "../theme.js";

/** Crée la structure fixe de la page et renvoie { shell, outlet, renderSidebar }. */
export function createLayout() {
  const sidebar = h("aside", { class: "sidebar" });
  const outlet = h("main", { id: "main-content", class: "main" });
  const shell = h("div", { class: "app-shell" }, h("a", { class: "skip-link", href: "#main-content" }, "Aller au contenu"), sidebar, outlet);

  /** Lien de navigation ; `aria-current="page"` si l'URL courante correspond. */
  const navLink = (href, children, { exact = false, depth = 0 } = {}) => {
    const path = window.location.pathname;
    const isCurrent = exact ? path === href : path === href || path.startsWith(`${href}/`);
    return h("li", null, h("a", { href, class: "nav-link", style: depth > 0 ? { paddingLeft: `calc(var(--space-3) + ${depth * 16}px)` } : undefined, "aria-current": isCurrent ? "page" : null }, children));
  };

  /** Redessine la barre latérale (composants, thème, lien actif). */
  function renderSidebar() {
    const study = state.study;
    const hasUnassigned = study && (study.parameters.some((p) => p.component_name === null) || study.outputs.some((o) => o.component_name === null));
    const themeButton = h("button", { type: "button", class: "button" });
    const refreshThemeButton = () => {
      const target = currentTheme() === "dark" ? "clair" : "sombre";
      themeButton.setAttribute("aria-label", `Passer en thème ${target}`);
      setChildren(themeButton, icon(currentTheme() === "dark" ? "sun" : "moon", 16), ` Thème ${target}`);
    };
    themeButton.addEventListener("click", () => { toggleTheme(); refreshThemeButton(); });
    refreshThemeButton();

    setChildren(
      sidebar,
      h("div", { class: "brand" }, icon("zap", 22), " GUImodGMS"),
      h("nav", { "aria-label": "Navigation principale" }, h("ul", { class: "nav-list" },
        navLink("/", [icon("dashboard"), " Vue d'ensemble"], { exact: true }),
        navLink("/sets", [icon("layers"), " Ensembles"]),
        navLink("/scenarios", [icon("bookmark"), " Scénarios"]),
        navLink("/runs", [icon("play"), " Calculs"]),
        navLink("/compare", [icon("gitCompare"), " Comparaison"]),
      )),
      h("nav", { "aria-label": "Composants" },
        h("div", { class: "nav-section-title" }, "Composants"),
        h("ul", { class: "nav-list" },
          componentsDepthFirst(study?.components ?? []).map(({ component, depth }) =>
            navLink(`/components/${component.name}`, [h("span", { class: "color-dot", style: { background: component.color }, "aria-hidden": "true" }), ` ${component.label}`], { depth })),
          hasUnassigned ? navLink("/components/_unassigned", [icon("box"), " Non rattachés"]) : null,
        )),
      h("div", { class: "sidebar-footer" },
        h("a", { class: "nav-link", href: "/guide.html", "data-external": "" }, icon("info"), " Aide et documentation"),
        themeButton),
    );
  }
  return { shell, outlet, renderSidebar };
}

/** En-tête de page : titre, sous-titre, fil d'Ariane et actions. */
export function pageHeader({ title, subtitle, breadcrumb, actions }) {
  return h(
    "header", { class: "page-header" },
    h("div", { class: "title-block" }, breadcrumb, h("h1", null, title), subtitle ? h("p", { class: "muted" }, subtitle) : null),
    actions ? h("div", { class: "page-actions" }, actions) : null,
  );
}
