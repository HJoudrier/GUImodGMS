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
  localStorage.setItem(STORAGE_KEY, next);
  window.dispatchEvent(new Event("themechange"));
  return next;
}
