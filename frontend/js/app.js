// Point d'entrée du navigateur : charge l'étude, construit le cadre et démarre le routeur.

import { ApiError, BackendUnreachableError } from "./api.js";
import { showBackendOffline } from "./components/backendOffline.js";
import { createLayout } from "./components/layout.js";
import { emptyState, errorBanner } from "./components/ui.js";
import { h } from "./dom.js";
import { mountComparePage } from "./pages/comparePage.js";
import { mountComponentPage } from "./pages/componentPage.js";
import { mountOverviewPage } from "./pages/overviewPage.js";
import { mountRunDetailPage } from "./pages/runDetailPage.js";
import { mountRunsPage } from "./pages/runsPage.js";
import { mountScenariosPage } from "./pages/scenariosPage.js";
import { mountSetsPage } from "./pages/setsPage.js";
import { addRoute, renderCurrentRoute, setOutlet, startRouter } from "./router.js";
import { loadStudy, reloadStudyAndRefreshViews, state } from "./state.js";

// Backend injoignable (au démarrage ou en cours de route) : on affiche comment l'installer et le lancer, puis on se
// reconnecte tout seul dès qu'il répond. Écouteur posé avant tout appel d'API.
window.addEventListener("backend-unreachable", () =>
  showBackendOffline({ onRecovered: () => (state.study ? void reloadStudyAndRefreshViews() : window.location.reload()) }));

async function start() {
  const root = document.getElementById("root");
  const { shell, outlet, renderSidebar } = createLayout();
  root.append(shell);
  setOutlet(outlet);

  try {
    await loadStudy();
  } catch (error) {
    if (error instanceof BackendUnreachableError) {
      outlet.append(emptyState({
        title: "Le backend n'est pas actif",
        description: "L'interface est chargée mais le programme Python qui stocke l'étude ne répond pas.",
        action: h("div", { class: "page-actions", style: { justifyContent: "center" } },
          h("button", { type: "button", class: "button primary", onClick: () => window.dispatchEvent(new Event("backend-unreachable")) }, "Voir comment le lancer"),
          h("a", { class: "button", href: "/guide.html", "data-external": "" }, "Ouvrir le guide")),
      }));
    } else {
      outlet.append(errorBanner(`Impossible de charger l'étude : ${error instanceof ApiError ? error.message : String(error)}`));
    }
    return;
  }

  addRoute("/", mountOverviewPage);
  addRoute("/sets", mountSetsPage);
  addRoute("/components/:componentName", mountComponentPage);
  addRoute("/scenarios", mountScenariosPage);
  addRoute("/compare", mountComparePage);
  addRoute("/runs", mountRunsPage);
  addRoute("/runs/:runId", mountRunDetailPage);

  // Après toute modification de la structure : redessiner la barre latérale puis la page courante.
  window.addEventListener("study-changed", () => {
    renderSidebar();
    void renderCurrentRoute();
  });
  // La barre latérale suit aussi la navigation (lien actif).
  const originalPushState = history.pushState.bind(history);
  const originalReplaceState = history.replaceState.bind(history);
  history.pushState = (...args) => { originalPushState(...args); renderSidebar(); };
  history.replaceState = (...args) => { originalReplaceState(...args); renderSidebar(); };
  window.addEventListener("popstate", renderSidebar);

  renderSidebar();
  await startRouter();
}

void start();
