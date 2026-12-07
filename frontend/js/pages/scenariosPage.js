// Scénarios : jeux de valeurs de paramètres nommés. On les enregistre, les applique, les compare et les lance en calcul.

import { api } from "../api.js";
import { h, setChildren } from "../dom.js";
import { icon } from "../icons.js";
import { pageHeader } from "../components/layout.js";
import { formatDateTime } from "../components/runWidgets.js";
import { openScenarioComparisonDialog } from "../components/scenarioWidgets.js";
import { confirmDialog, createErrorBox, emptyState, errorBanner, field, infoBanner, loadingIndicator, openDialog, runWithBusyButton } from "../components/ui.js";
import { navigate } from "../router.js";
import { reloadStudyAndRefreshViews } from "../state.js";

/** Dialogue de création (valeurs actuelles) ou de modification (nom, description, option « reprendre les valeurs actuelles »). */
function openScenarioDialog({ existing = null, onSaved }) {
  const errorBox = createErrorBox();
  const labelInput = h("input", { id: "scenario-label", class: "input", value: existing?.label ?? "", placeholder: "Ex. Sans photovoltaïque", maxlength: 120 });
  const descriptionInput = h("textarea", { id: "scenario-description", class: "input", rows: 3, placeholder: "À quoi sert ce scénario ? (facultatif)" });
  descriptionInput.value = existing?.description ?? "";
  const captureCheckbox = h("input", { type: "checkbox", id: "scenario-capture" });
  const cancelButton = h("button", { type: "button", class: "button" }, "Annuler");
  const saveButton = h("button", { type: "button", class: "button primary" }, existing ? "Enregistrer" : "Créer le scénario");
  const { close } = openDialog({
    title: existing ? `Modifier « ${existing.label} »` : "Enregistrer les valeurs actuelles comme scénario",
    body: [
      existing ? null : h("p", { class: "muted" }, "Toutes les valeurs saisies des paramètres sont copiées dans le scénario. Vous pourrez ensuite les modifier librement sans l'affecter."),
      field({ id: "scenario-label", label: "Nom", control: labelInput }),
      field({ id: "scenario-description", label: "Description", control: descriptionInput }),
      existing ? h("label", { class: "checkbox-row", for: "scenario-capture" }, captureCheckbox, "Remplacer les valeurs du scénario par les valeurs actuelles") : null,
      errorBox.element,
    ].filter(Boolean),
    footer: [cancelButton, saveButton],
  });
  cancelButton.addEventListener("click", close);
  const save = async () => {
    const succeeded = await runWithBusyButton(saveButton, errorBox, async () => {
      if (existing) await api.updateScenario(existing.scenario_id, { label: labelInput.value, description: descriptionInput.value, captureCurrent: captureCheckbox.checked });
      else await api.createScenario(labelInput.value, descriptionInput.value);
      await onSaved();
    });
    if (succeeded) close();
  };
  saveButton.addEventListener("click", save);
  labelInput.addEventListener("keydown", (event) => event.key === "Enter" && save());
  labelInput.focus();
}

/** Dialogue de duplication : demande le nom de la copie. */
function openDuplicateDialog(scenario, onSaved) {
  const errorBox = createErrorBox();
  const labelInput = h("input", { id: "duplicate-label", class: "input", value: `${scenario.label} (copie)`, maxlength: 120 });
  const cancelButton = h("button", { type: "button", class: "button" }, "Annuler");
  const saveButton = h("button", { type: "button", class: "button primary" }, "Dupliquer");
  const { close } = openDialog({ title: `Dupliquer « ${scenario.label} »`, body: [field({ id: "duplicate-label", label: "Nom de la copie", control: labelInput }), errorBox.element], footer: [cancelButton, saveButton] });
  cancelButton.addEventListener("click", close);
  saveButton.addEventListener("click", async () => {
    const succeeded = await runWithBusyButton(saveButton, errorBox, async () => { await api.duplicateScenario(scenario.scenario_id, labelInput.value); await onSaved(); });
    if (succeeded) close();
  });
}

/** Applique un scénario aux valeurs actuelles après confirmation, puis signale les paramètres ignorés. */
function confirmApply(scenario) {
  confirmDialog({
    title: "Appliquer le scénario", confirmLabel: "Appliquer",
    message: ["Remplacer les valeurs actuelles de ", h("b", null, "tous les paramètres"), " par celles de ", h("b", null, scenario.label), " ? Enregistrez-les d'abord comme scénario si vous voulez pouvoir les retrouver."],
    onConfirm: async () => {
      const result = await api.applyScenario(scenario.scenario_id);
      await reloadStudyAndRefreshViews();
      if (result.ignored_parameters.length > 0) {
        openDialog({ title: "Scénario appliqué", body: [infoBanner(`Ces paramètres du scénario n'existent plus et ont été ignorés : ${result.ignored_parameters.join(", ")}.`, "warning")] });
      }
    },
  });
}

/** Lance un calcul avec les valeurs d'un scénario (les valeurs actuelles ne sont pas modifiées). */
async function startRunWithScenario(button, scenario, errorBox) {
  await runWithBusyButton(button, errorBox, async () => {
    const run = await api.startRun("", scenario.scenario_id);
    await navigate(`/runs/${run.run_id}`);
  });
}

/** Carte d'un scénario avec ses actions. */
function buildScenarioCard(scenario, allScenarios, refresh, errorBox) {
  const runButton = h("button", { type: "button", class: "button primary small" }, icon("play", 14), " Lancer un calcul");
  runButton.addEventListener("click", () => void startRunWithScenario(runButton, scenario, errorBox));
  return h("article", { class: "card", "aria-labelledby": `scenario-${scenario.scenario_id}` },
    h("div", { class: "card-header" },
      h("div", { class: "title-block" },
        h("h3", { id: `scenario-${scenario.scenario_id}` }, scenario.label),
        h("div", { class: "badge-row" },
          h("span", { class: "badge mono" }, `${scenario.parameter_count} paramètre(s)`),
          h("span", { class: "badge mono" }, `${scenario.value_count} valeur(s)`),
          h("span", { class: "muted" }, `Enregistré le ${formatDateTime(scenario.created_at)}`)),
        scenario.description ? h("p", { class: "muted", style: { fontSize: "0.85rem" } }, scenario.description) : null),
      h("div", { class: "card-actions" },
        h("button", { type: "button", class: "icon-button small", "aria-label": `Modifier ${scenario.label}`, onClick: () => openScenarioDialog({ existing: scenario, onSaved: refresh }) }, icon("pencil", 16)),
        h("button", { type: "button", class: "icon-button small", "aria-label": `Dupliquer ${scenario.label}`, onClick: () => openDuplicateDialog(scenario, refresh) }, icon("copy", 16)),
        h("button", { type: "button", class: "icon-button small", "aria-label": `Supprimer ${scenario.label}`, onClick: () => confirmDialog({
          title: "Supprimer le scénario", confirmLabel: "Supprimer",
          message: ["Supprimer ", h("b", null, scenario.label), " ? Les calculs déjà faits avec ce scénario sont conservés."],
          onConfirm: async () => { await api.deleteScenario(scenario.scenario_id); await refresh(); },
        }) }, icon("trash", 16)))),
    h("div", { class: "inline-actions" },
      runButton,
      h("button", { type: "button", class: "button small", onClick: () => confirmApply(scenario) }, icon("download", 14), " Appliquer aux valeurs actuelles"),
      h("button", { type: "button", class: "button small", onClick: () => openScenarioComparisonDialog({ scenarios: allScenarios, leftId: scenario.scenario_id }) }, icon("gitCompare", 14), " Comparer"),
      h("button", { type: "button", class: "button small", onClick: () => confirmDialog({
        title: "Mettre à jour le scénario", confirmLabel: "Mettre à jour",
        message: ["Remplacer les valeurs de ", h("b", null, scenario.label), " par les valeurs actuelles ?"],
        onConfirm: async () => { await api.updateScenario(scenario.scenario_id, { label: scenario.label, description: scenario.description, captureCurrent: true }); await refresh(); },
      }) }, icon("refresh", 14), " Mettre à jour depuis les valeurs actuelles")));
}

export async function mountScenariosPage(outlet) {
  let isDisposed = false;
  const errorBox = createErrorBox();
  const listHolder = h("div", { class: "stack-lg" }, loadingIndicator());

  async function refresh() {
    let scenarios;
    try { scenarios = await api.listScenarios(); } catch (error) { return setChildren(listHolder, errorBanner(error.message)); }
    if (isDisposed) return;
    setChildren(listHolder, scenarios.length === 0
      ? emptyState({ title: "Aucun scénario", description: "Réglez vos paramètres, puis enregistrez-les comme scénario. Modifiez ensuite quelques valeurs, enregistrez un second scénario, lancez un calcul pour chacun et comparez les résultats.",
          action: h("button", { type: "button", class: "button primary", onClick: () => openScenarioDialog({ onSaved: refresh }) }, icon("plus", 16), " Enregistrer les valeurs actuelles") })
      : scenarios.map((scenario) => buildScenarioCard(scenario, scenarios, refresh, errorBox)));
  }

  outlet.append(h("div", { class: "page" },
    pageHeader({
      title: "Scénarios", subtitle: "Des jeux de valeurs de paramètres nommés : on les lance en calcul sans toucher aux valeurs actuelles, puis on compare les résultats.",
      actions: [h("button", { type: "button", class: "button primary", onClick: () => openScenarioDialog({ onSaved: refresh }) }, icon("plus", 16), " Enregistrer les valeurs actuelles")],
    }),
    errorBox.element, listHolder));
  await refresh();
  return () => { isDisposed = true; };
}
