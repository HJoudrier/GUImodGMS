// Petits composants d'interface réutilisables : dialogues, bannières, états vides, confirmation.

import { h } from "../dom.js";
import { icon } from "../icons.js";

let dialogCounter = 0;

/**
 * Ouvre une boîte de dialogue modale basée sur <dialog> (piège à focus et touche Échap gérés par le navigateur).
 * `body` et `footer` sont des listes de nœuds. Renvoie { dialog, close }.
 */
export function openDialog({ title, body, footer, wide = false, onClose }) {
  // `wide: true` = 920 px ; `wide: "xl"` = 1200 px (tableaux à nombreuses colonnes).
  const dialogWidth = wide === "xl" ? 1200 : 920;
  const titleId = `dialog-title-${++dialogCounter}`;
  const closeButton = h("button", { type: "button", class: "icon-button", "aria-label": "Fermer" }, icon("x"));
  const dialog = h(
    "dialog",
    { class: "dialog", "aria-labelledby": titleId, style: wide ? { width: `min(${dialogWidth}px, calc(100vw - 32px))` } : undefined },
    h("div", { class: "dialog-header" }, h("h2", { id: titleId }, title), closeButton),
    h("div", { class: "dialog-body" }, body),
    footer && footer.length > 0 ? h("div", { class: "dialog-footer" }, footer) : null,
  );
  const close = () => dialog.close();
  closeButton.addEventListener("click", close);
  dialog.addEventListener("close", () => {
    dialog.remove();
    onClose?.();
  });
  document.body.append(dialog);
  dialog.showModal();
  return { dialog, close };
}

/** Zone d'erreur annoncée aux lecteurs d'écran : `show(erreur)` l'affiche, `clear()` la vide. */
export function createErrorBox() {
  const element = h("div", { "aria-live": "assertive" });
  return {
    element,
    show(error) {
      element.replaceChildren(errorBanner(error instanceof Error ? error.message : String(error)));
    },
    clear() {
      element.replaceChildren();
    },
  };
}

/**
 * Exécute une action asynchrone en désactivant le bouton pendant ce temps ;
 * toute erreur est affichée dans `errorBox`. Renvoie true en cas de réussite.
 */
export async function runWithBusyButton(button, errorBox, action) {
  errorBox?.clear();
  button.disabled = true;
  try {
    await action();
    return true;
  } catch (error) {
    errorBox?.show(error);
    return false;
  } finally {
    button.disabled = false;
  }
}

/** Bannière d'erreur. */
export function errorBanner(message) {
  return h("div", { class: "banner danger", role: "alert" }, icon("alert"), h("span", null, message));
}

/** Bannière d'information (ou d'avertissement). */
export function infoBanner(children, tone = "info") {
  return h("div", { class: `banner ${tone}` }, icon(tone === "info" ? "info" : "alert"), h("div", null, children));
}

/** Zone vide avec message et action éventuelle. */
export function emptyState({ title, description, action }) {
  return h("div", { class: "empty-state" }, h("h3", null, title), description ? h("p", null, description) : null, action);
}

/** Indicateur de chargement avec libellé pour lecteurs d'écran. */
export function loadingIndicator(label = "Chargement…") {
  return h("div", { class: "inline-actions", role: "status" }, h("span", { class: "spinner" }), h("span", { class: "muted" }, label));
}

/** Badge décrivant les dimensions : « scalaire » ou « b × t ». */
export function dimensionBadge(dimensionSetNames) {
  return h(
    "span",
    { class: "badge mono", title: "Ensembles sur lesquels l'élément est défini" },
    dimensionSetNames.length === 0 ? "scalaire" : dimensionSetNames.join(" × "),
  );
}

/** Demande de confirmation avant une action destructive. `onConfirm` est asynchrone ; une erreur reste affichée. */
export function confirmDialog({ title, message, confirmLabel, onConfirm }) {
  const errorBox = createErrorBox();
  const cancelButton = h("button", { type: "button", class: "button" }, "Annuler");
  const confirmButton = h("button", { type: "button", class: "button danger" }, confirmLabel);
  const { close } = openDialog({ title, body: [h("div", null, message), errorBox.element], footer: [cancelButton, confirmButton] });
  cancelButton.addEventListener("click", close);
  confirmButton.addEventListener("click", async () => {
    const succeeded = await runWithBusyButton(confirmButton, errorBox, onConfirm);
    if (succeeded) close();
  });
}

/** Construit un champ de formulaire avec libellé visible et aide éventuelle. */
export function field({ id, label, control, hint, className = "" }) {
  return h(
    "div",
    { class: `field ${className}`.trim() },
    h("label", { for: id }, label),
    control,
    hint ? h("span", { class: "hint" }, hint) : null,
  );
}

/** Construit un <select> : les options sont ajoutées AVANT d'affecter la valeur (sinon elle serait ignorée). */
export function selectElement({ id, options, value, onChange, disabled = false, ariaLabel, className = "select" }) {
  const select = h("select", { id, class: className, disabled, "aria-label": ariaLabel });
  options.forEach((option) => select.append(h("option", { value: option.value }, option.label)));
  select.value = value ?? "";
  if (onChange) select.addEventListener("change", () => onChange(select.value));
  return select;
}
