// Point d'entrée du navigateur : charge l'étude, construit le cadre et démarre le routeur.

import { createLayout } from "./components/layout.js";
import { errorBanner } from "./components/ui.js";
import { mountComponentPage } from "./pages/componentPage.js";
import { mountOverviewPage } from "./pages/overviewPage.js";
import { mountRunDetailPage } from "./pages/runDetailPage.js";
import { mountRunsPage } from "./pages/runsPage.js";
import { mountSetsPage } from "./pages/setsPage.js";
import { addRoute, renderCurrentRoute, setOutlet, startRouter } from "./router.js";
import { loadStudy } from "./state.js";

async function start() {
  const root = document.getElementById("root");
  const { shell, outlet, renderSidebar } = createLayout();
  root.append(shell);
  setOutlet(outlet);

  try {
    await loadStudy();
  } catch (error) {
    outlet.append(errorBanner(`Impossible de joindre le serveur : ${error.message}`));
    return;
  }

  addRoute("/", mountOverviewPage);
  addRoute("/sets", mountSetsPage);
  addRoute("/components/:componentName", mountComponentPage);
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
