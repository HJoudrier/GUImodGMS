// Calculs : réglages d'exécution, lancement, aperçu du fichier d'entrée GAMS et historique.

import { api } from "../api.js";
import { Scope, h, setChildren } from "../dom.js";
import { icon } from "../icons.js";
import { pageHeader } from "../components/layout.js";
import { formatDateTime, runStatusBadge } from "../components/runWidgets.js";
import { confirmDialog, createErrorBox, emptyState, infoBanner, loadingIndicator, openDialog, runWithBusyButton, selectElement, errorBanner } from "../components/ui.js";
import { navigate } from "../router.js";

const MODEL_CONTRACT_SNIPPET = `$if not set interface_data    $abort "interface_data non défini"
$include "%interface_data%"     * ensembles et paramètres envoyés par l'interface

* ... votre modèle existant ...

execute_unload "%interface_results%", sortie_1, sortie_2;   * noms déclarés dans l'interface`;

/** Ouvre l'aperçu du fichier d'entrée GAMS généré à partir des valeurs actuelles. */
function openModelInputPreview() {
  const body = h("div", { class: "stack" }, loadingIndicator());
  openDialog({ title: "Fichier d'entrée GAMS généré", body: [body], wide: true });
  api.getModelInputPreview().then(
    (preview) => setChildren(body, h("pre", { class: "code-block", style: { maxHeight: "60vh" }, tabindex: "0" }, preview.text)),
    (error) => setChildren(body, errorBanner(error.message)),
  );
}

/** Formulaire des réglages d'exécution (mode démo ou GAMS réel). */
async function createRunSettingsSection() {
  const saved = await api.getRunSettings();
  let settings = { ...saved };
  const errorBox = createErrorBox();
  const detailsHolder = h("div", { class: "form-grid" });
  const saveButton = h("button", { type: "button", class: "button primary", disabled: true }, "Enregistrer les réglages");

  const refreshDirty = () => { saveButton.disabled = JSON.stringify(settings) === JSON.stringify(saved); };
  const textField = (id, label, key, { full = false, placeholder = "" } = {}) => {
    const input = h("input", { id, class: "input mono", value: settings[key], placeholder });
    input.addEventListener("input", () => { settings[key] = input.value; refreshDirty(); });
    return h("div", { class: `field ${full ? "full" : ""}`.trim() }, h("label", { for: id }, label), input);
  };

  const renderDetails = () => {
    if (settings.runner_kind !== "gams_cli") {
      return setChildren(detailsHolder, h("div", { class: "full" }, infoBanner("Le mode démonstration utilise une règle de dispatch simple (pas d'optimisation) et ne fonctionne que sur le projet de démonstration. Choisissez « GAMS » pour votre modèle.")));
    }
    setChildren(detailsHolder,
      textField("model-path", "Fichier du modèle (.gms)", "model_file_path", { full: true, placeholder: "/chemin/vers/mon_modele.gms" }),
      textField("gams-path", "Exécutable GAMS", "gams_executable_path"),
      textField("gdxdump-path", "Exécutable gdxdump", "gdxdump_executable_path"),
      textField("gams-args", "Arguments GAMS supplémentaires", "extra_gams_arguments", { full: true, placeholder: "--scenario=base optcr=0.01" }),
      h("div", { class: "full" }, infoBanner([h("strong", null, "Contrat avec votre modèle GAMS"), " — à ajouter une seule fois :", h("pre", { class: "code-block", style: { marginTop: "8px" } }, MODEL_CONTRACT_SNIPPET)])),
    );
  };

  const kindSelect = selectElement({
    id: "runner-kind", value: settings.runner_kind,
    options: [{ value: "demo", label: "Démonstration (simulation intégrée, sans GAMS)" }, { value: "gams_cli", label: "GAMS (ligne de commande)" }],
    onChange: (value) => { settings.runner_kind = value; renderDetails(); refreshDirty(); },
  });
  renderDetails();

  saveButton.addEventListener("click", async () => {
    await runWithBusyButton(saveButton, errorBox, async () => {
      const result = await api.updateRunSettings(settings);
      Object.assign(saved, result);
      settings = { ...result };
      refreshDirty();
    });
  });

  return h("section", { class: "card", "aria-labelledby": "settings-title" },
    h("h2", { id: "settings-title" }, "Réglages d'exécution"),
    h("div", { class: "form-grid" }, h("div", { class: "field full" }, h("label", { for: "runner-kind" }, "Mode de calcul"), kindSelect)),
    detailsHolder,
    h("div", { class: "inline-actions" }, saveButton,
      h("button", { type: "button", class: "button", onClick: openModelInputPreview }, icon("fileCode", 16), " Aperçu du fichier d'entrée GAMS")),
    errorBox.element,
  );
}


/** Ligne d'historique : nom (lien), statut, mode, dates et actions. `onDeleted` recharge la liste après suppression. */
function buildHistoryRow(run, onDeleted, selection) {
  const deleteButton = h("button", { type: "button", class: "icon-button small", "aria-label": `Supprimer ${run.label}` }, icon("trash", 16));
  deleteButton.addEventListener("click", () =>
    confirmDialog({
      title: "Supprimer le calcul", confirmLabel: "Supprimer",
      message: ["Supprimer ", h("b", null, run.label), " et tous ses résultats ?"],
      onConfirm: async () => { await api.deleteRun(run.run_id); await onDeleted(); },
    }));
  const viewLink = h("a", { class: "icon-button small", href: `/runs/${run.run_id}`, "aria-label": `Voir ${run.label}` }, icon("eye", 16));
  const selectBox = h("input", { type: "checkbox", "aria-label": `Sélectionner ${run.label} pour la comparaison`, disabled: run.status !== "succeeded", checked: selection.ids.has(run.run_id) });
  selectBox.addEventListener("change", () => { if (selectBox.checked) selection.ids.add(run.run_id); else selection.ids.delete(run.run_id); selection.onChange(); });
  return h("tr", null,
    h("td", null, selectBox),
    h("th", { scope: "row" }, h("a", { href: `/runs/${run.run_id}` }, run.label)),
    h("td", null, runStatusBadge(run.status)),
    h("td", null, run.scenario_label ? h("span", { class: "badge", title: "Scénario utilisé pour ce calcul" }, icon("bookmark", 12), " ", run.scenario_label) : h("span", { class: "muted" }, "valeurs actuelles")),
    h("td", { class: "mono" }, run.runner_kind),
    h("td", null, formatDateTime(run.created_at)),
    h("td", null, formatDateTime(run.finished_at)),
    h("td", null, h("div", { class: "card-actions" }, viewLink, deleteButton)));
}

/** Tableau de l'historique des calculs. */
function buildHistoryTable(runs, onDeleted, selection) {
  const headers = ["Nom", "Statut", "Valeurs", "Mode", "Lancé le", "Terminé le"].map((text) => h("th", { scope: "col" }, text));
  headers.unshift(h("th", { scope: "col" }, h("span", { class: "visually-hidden" }, "Comparer")));
  const actionsHeader = h("th", { scope: "col" }, h("span", { class: "visually-hidden" }, "Actions"));
  return h("div", { class: "table-wrap unbounded" },
    h("table", { class: "data-table" },
      h("thead", null, h("tr", null, headers, actionsHeader)),
      h("tbody", null, runs.map((run) => buildHistoryRow(run, onDeleted, selection)))));
}

export async function mountRunsPage(outlet) {
  const scope = new Scope();
  let isDisposed = false;
  let pollTimer = null;
  scope.add(() => { isDisposed = true; clearTimeout(pollTimer); });

  const errorBox = createErrorBox();
  const labelInput = h("input", { id: "run-label", class: "input", placeholder: "Nom libre, ou celui du scénario par défaut" });
  const scenarioSelect = selectElement({ id: "run-scenario", options: [{ value: "", label: "Valeurs actuelles" }], value: "" });
  api.listScenarios().then((scenarios) => {
    if (isDisposed) return;
    scenarioSelect.replaceChildren(...[{ value: "", label: "Valeurs actuelles" }, ...scenarios.map((scenario) => ({ value: scenario.scenario_id, label: `Scénario : ${scenario.label}` }))]
      .map((option) => h("option", { value: option.value }, option.label)));
  }).catch(() => { /* sans la liste, on peut quand même lancer avec les valeurs actuelles */ });
  const selection = { ids: new Set(), onChange: () => refreshCompareButton() };
  const compareButton = h("button", { type: "button", class: "button", disabled: true }, icon("gitCompare", 16), " Comparer la sélection");
  const refreshCompareButton = () => {
    compareButton.disabled = selection.ids.size < 2;
    compareButton.lastChild.textContent = selection.ids.size > 0 ? ` Comparer la sélection (${selection.ids.size})` : " Comparer la sélection";
  };
  compareButton.addEventListener("click", () => void navigate(`/compare?runs=${[...selection.ids].join(",")}`));
  const launchButton = h("button", { type: "button", class: "button primary" }, icon("play", 16), " Lancer");
  const launch = async () => {
    await runWithBusyButton(launchButton, errorBox, async () => {
      const run = await api.startRun(labelInput.value, scenarioSelect.value || null);
      await navigate(`/runs/${run.run_id}`);
    });
  };
  launchButton.addEventListener("click", launch);
  labelInput.addEventListener("keydown", (event) => event.key === "Enter" && launch());

  const historyHolder = h("div", null, loadingIndicator());
  /** Recharge l'historique ; tant qu'un calcul est en cours, recommence toutes les 1,5 s. */
  async function refreshHistory() {
    let runs;
    try { runs = await api.listRuns(); } catch (error) { return setChildren(historyHolder, errorBanner(error.message)); }
    if (isDisposed) return;
    setChildren(historyHolder, runs.length === 0
      ? emptyState({ title: "Aucun calcul", description: "Lancez un premier calcul pour voir apparaître les sorties." })
      : h("div", { class: "stack" }, buildHistoryTable(runs, refreshHistory, selection), h("div", { class: "inline-actions" }, compareButton)));
    refreshCompareButton();
    if (runs.some((run) => run.status === "running")) pollTimer = setTimeout(refreshHistory, 1500);
  }

  const settingsHolder = h("div", null, loadingIndicator());
  createRunSettingsSection().then((section) => !isDisposed && setChildren(settingsHolder, section), (error) => setChildren(settingsHolder, errorBanner(error.message)));

  outlet.append(h("div", { class: "page" },
    pageHeader({ title: "Calculs", subtitle: "Lancez le modèle avec les valeurs actuelles et consultez l'historique des résultats." }),
    h("section", { class: "card", "aria-labelledby": "launch-title" },
      h("h2", { id: "launch-title" }, "Lancer un calcul"),
      h("div", { class: "inline-actions", style: { alignItems: "flex-end" } },
        h("div", { class: "field", style: { flex: "1", minWidth: "240px" } }, h("label", { for: "run-label" }, "Nom du calcul (optionnel)"), labelInput),
        h("div", { class: "field", style: { minWidth: "240px" } }, h("label", { for: "run-scenario" }, "Valeurs utilisées"), scenarioSelect), launchButton),
      h("span", { class: "hint muted", style: { fontSize: "0.8rem" } }, "Les valeurs sont figées au moment du lancement : vous pouvez continuer à les modifier pendant le calcul. Avec un scénario, les valeurs actuelles ne sont pas touchées."),
      errorBox.element),
    settingsHolder,
    h("section", { "aria-labelledby": "history-title", class: "stack-lg" }, h("h2", { id: "history-title" }, "Historique"), historyHolder),
  ));
  void refreshHistory();
  return () => scope.disposeAll();
}
