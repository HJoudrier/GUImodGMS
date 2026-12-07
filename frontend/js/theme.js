// Thème clair/sombre : mémorisé dans le navigateur, appliqué via l'attribut data-theme de <html>.

const STORAGE_KEY = "guimodgms-theme";

/** Thème courant ("dark" ou "light"). */
export function currentTheme() {
  return document.documentElement.dataset.theme === "light" ? "light" : "dark";
}

/** Bascule le thème, le mémorise et prévient les graphiques via l'évènement `themechange`. */
export function toggleTheme() {
  const next = currentTheme() === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = next;
  try {
    localStorage.setItem(STORAGE_KEY, next);
  } catch {
    /* stockage bloqué par le navigateur (navigation privée, protection renforcée) : le thème n'est juste pas mémorisé */
  }
  window.dispatchEvent(new Event("themechange"));
  return next;
}
