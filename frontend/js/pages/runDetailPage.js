// Résultats d'un calcul : toutes les sorties, regroupées par composant.

import { componentPathLabel, componentsDepthFirst } from "../componentTree.js";
import { api } from "../api.js";
import { Scope, h, setChildren } from "../dom.js";
import { icon } from "../icons.js";
import { createOutputCard } from "../components/cards.js";
import { pageHeader } from "../components/layout.js";
import { formatDateTime, runStatusBadge } from "../components/runWidgets.js";
import { emptyState, errorBanner, infoBanner, loadingIndicator } from "../components/ui.js";
import { state } from "../state.js";

export async function mountRunDetailPage(outlet, { params }) {
  const scope = new Scope();
  let isDisposed = false;
  let pollTimer = null;
  scope.add(() => { isDisposed = true; clearTimeout(pollTimer); });
  const content = h("div", { class: "page" }, loadingIndicator());
  outlet.append(content);

  /** Charge le calcul ; tant qu'il est en cours, recommence toutes les 1,5 s, puis affiche les résultats. */
  async function render() {
    let run;
    try { run = await api.getRun(params.runId); } catch (error) { return setChildren(content, errorBanner(error.message)); }
    if (isDisposed) return;
    const outputsScope = scope.child();
    const availableOutputNames = run.status === "succeeded" ? await api.listRunOutputs(run.run_id) : [];
    if (isDisposed) return;

    const study = state.study;
    const outputsOfRun = study.outputs.filter((output) => availableOutputNames.includes(output.name));
    const groups = [
      ...componentsDepthFirst(study.components).map(({ component }) => ({ key: component.name, title: componentPathLabel(study.components, component.name), color: component.color, outputs: outputsOfRun.filter((o) => o.component_name === component.name) })),
      { key: "_unassigned", title: "Non rattachés", color: null, outputs: outputsOfRun.filter((o) => o.component_name === null || !state.componentsByName.has(o.component_name)) },
    ].filter((group) => group.outputs.length > 0);

    setChildren(content,
      pageHeader({
        breadcrumb: h("div", { class: "breadcrumb" }, h("a", { href: "/runs" }, "Calculs"), " / Résultats"),
        title: run.label,
        subtitle: null,
      }),
      h("div", { class: "inline-actions" }, runStatusBadge(run.status), h("span", { class: "muted" }, `Lancé le ${formatDateTime(run.created_at)} · mode `, h("code", null, run.runner_kind),
        run.scenario_label ? [" · scénario ", h("b", null, run.scenario_label)] : " · valeurs actuelles au lancement"),
        h("a", { class: "button small", href: `/compare?runs=${run.run_id}` }, icon("gitCompare", 14), " Comparer à d'autres calculs")),
      run.status === "running" ? infoBanner("Calcul en cours… cette page se met à jour automatiquement.") : null,
      run.status === "failed" ? errorBanner(run.error_message || "Le calcul a échoué.") : null,
      run.log_text ? h("details", { class: "card" }, h("summary", { style: { cursor: "pointer", fontWeight: "500" } }, "Journal d'exécution"), h("pre", { class: "code-block", tabindex: "0" }, run.log_text)) : null,
      run.status === "succeeded" && groups.length === 0 ? emptyState({ title: "Aucune sortie dans ce calcul", description: "Déclarez des sorties dans les composants, puis relancez le calcul." }) : null,
      groups.map((group) => h("section", { "aria-labelledby": `group-${group.key}`, class: "stack-lg" },
        h("h2", { id: `group-${group.key}`, style: { display: "flex", alignItems: "center", gap: "8px" } },
          group.color ? h("span", { class: "color-dot", style: { background: group.color }, "aria-hidden": "true" }) : null, group.title),
        group.outputs.map((output) => createOutputCard(output, run.run_id, false, outputsScope)))),
    );
    if (run.status === "running") pollTimer = setTimeout(() => { outputsScope.disposeAll(); void render(); }, 1500);
  }
  await render();
  return () => scope.disposeAll();
}
