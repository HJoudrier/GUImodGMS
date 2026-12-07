// Aide affichée quand le backend ne répond pas : comment l'installer et le lancer, avec reconnexion automatique.

import { h } from "../dom.js";
import { icon } from "../icons.js";
import { openDialog } from "./ui.js";

const RETRY_DELAY_MILLISECONDS = 3000;
const HIDDEN_DURATION_MILLISECONDS = 30000;

let activeDialog = null; // une seule fenêtre à la fois
let hiddenUntil = 0; // après « Masquer », on ne rouvre pas la fenêtre pendant un moment

/** Bloc de commande avec bouton de copie. */
function commandBlock(label, commandText) {
  const copyButton = h("button", { type: "button", class: "button", style: { minHeight: "32px" } }, "Copier");
  copyButton.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(commandText);
      copyButton.textContent = "Copié ✓";
      setTimeout(() => { copyButton.textContent = "Copier"; }, 1500);
    } catch {
      /* presse-papiers indisponible : le texte reste sélectionnable à la main */
    }
  });
  return h("div", { class: "stack", style: { gap: "4px" } },
    h("div", { class: "muted tab-note" }, label),
    h("div", { class: "inline-actions", style: { alignItems: "stretch" } },
      h("pre", { style: { flex: "1", margin: 0, padding: "10px 12px", overflowX: "auto", background: "var(--color-surface-raised)", border: "1px solid var(--color-border)", borderRadius: "8px", font: "0.85rem/1.5 var(--font-mono)" } }, commandText),
      copyButton));
}

/** Teste si le backend répond (le vrai backend renvoie {"status":"ok"} sur /api/health). */
async function isBackendAlive() {
  try {
    const response = await fetch("/api/health", { cache: "no-store" });
    if (!response.ok) return false;
    const body = await response.json();
    return body?.status === "ok";
  } catch {
    return false;
  }
}

/**
 * Affiche la fenêtre « Le backend ne répond pas » (une seule à la fois) et vérifie toutes les 3 s s'il est revenu ;
 * dans ce cas la fenêtre se ferme et `onRecovered` est appelé.
 */
export function showBackendOffline({ onRecovered }) {
  if (activeDialog || Date.now() < hiddenUntil) return;

  const statusLine = h("p", { class: "muted", role: "status" }, "Nouvelle vérification automatique toutes les 3 secondes…");
  const retryButton = h("button", { type: "button", class: "button primary" }, icon("loader", 16), " Réessayer maintenant");
  const hideButton = h("button", { type: "button", class: "button" }, "Masquer");
  const guideLink = h("a", { class: "button", href: "/guide.html", "data-external": "" }, icon("info", 16), " Guide complet");
  let timerId = null;

  const { close } = openDialog({
    title: "Le backend ne répond pas",
    wide: true,
    body: [
      h("p", null, "L'interface est chargée, mais le programme Python qui stocke l'étude et lance les calculs n'est pas joignable : il n'est pas lancé, ou il s'est arrêté. Vos données sont conservées dans son dossier ",
        h("code", null, "data"), "."),
      h("h3", null, "Le lancer"),
      h("p", { class: "muted" }, "Dans un terminal, depuis le dossier du projet :"),
      commandBlock("Windows (PowerShell)", "cd backend\npy -m guimodgms.main"),
      commandBlock("macOS / Linux", "cd backend\npython3 -m guimodgms.main"),
      h("p", { class: "muted" }, "Puis laissez ce terminal ouvert. Cette fenêtre se ferme toute seule dès que le backend répond."),
      h("h3", null, "Première utilisation ?"),
      commandBlock("Installation, une seule fois (depuis le dossier backend)", 'py -m pip install -e ".[dev]"'),
      h("p", { class: "muted" }, "Python 3.11 ou plus récent est nécessaire. Sous macOS / Linux, remplacez ", h("code", null, "py"), " par ", h("code", null, "python3"), "."),
      statusLine,
    ],
    footer: [guideLink, hideButton, retryButton],
    onClose: () => { clearInterval(timerId); activeDialog = null; },
  });
  activeDialog = close;

  const check = async () => {
    retryButton.disabled = true;
    const alive = await isBackendAlive();
    retryButton.disabled = false;
    if (alive) {
      close();
      onRecovered?.();
      return;
    }
    statusLine.textContent = `Backend toujours injoignable — dernière vérification à ${new Date().toLocaleTimeString("fr-FR")}.`;
  };
  retryButton.addEventListener("click", () => void check());
  hideButton.addEventListener("click", () => { hiddenUntil = Date.now() + HIDDEN_DURATION_MILLISECONDS; close(); });
  timerId = setInterval(() => void check(), RETRY_DELAY_MILLISECONDS);
  retryButton.focus();
}
