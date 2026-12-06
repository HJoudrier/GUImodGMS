// Résultats d'un calcul : toutes les sorties, regroupées par composant.

import { Link, useParams } from "react-router-dom";
import { useRun, useRunOutputNames, useStudyIndex } from "../api/hooks";
import { OutputCard } from "../components/OutputCard";
import { RunStatusBadge, formatDateTime } from "../components/RunWidgets";
import { EmptyState, ErrorBanner, InfoBanner, LoadingIndicator } from "../components/ui";

export function RunDetailPage() {
  const { runId } = useParams();
  const { data: run, isLoading, error } = useRun(runId);
  const { study, setsByName, componentsByName } = useStudyIndex();
  const { data: availableOutputNames = [] } = useRunOutputNames(runId, run?.status === "succeeded");

  if (isLoading || !study) return <LoadingIndicator />;
  if (error || !run) return <ErrorBanner error={error ?? new Error("Calcul introuvable")} />;

  // Sorties disponibles dans ce calcul, regroupées par composant (puis « non rattachés »).
  const outputsOfRun = study.outputs.filter((output) => availableOutputNames.includes(output.name));
  const groups = [
    ...study.components.map((component) => ({ key: component.name, title: component.label, color: component.color, outputs: outputsOfRun.filter((o) => o.component_name === component.name) })),
    { key: "_unassigned", title: "Non rattachés", color: undefined, outputs: outputsOfRun.filter((o) => o.component_name === null || !componentsByName.has(o.component_name)) },
  ].filter((group) => group.outputs.length > 0);

  return (
    <div className="page">
      <header className="page-header">
        <div className="title-block">
          <div className="breadcrumb"><Link to="/runs">Calculs</Link> / Résultats</div>
          <h1>{run.label}</h1>
          <div className="inline-actions">
            <RunStatusBadge status={run.status} />
            <span className="muted">Lancé le {formatDateTime(run.created_at)} · mode <code>{run.runner_kind}</code></span>
          </div>
        </div>
      </header>

      {run.status === "running" && <InfoBanner>Calcul en cours… cette page se met à jour automatiquement.</InfoBanner>}
      {run.status === "failed" && <ErrorBanner error={new Error(run.error_message || "Le calcul a échoué.")} />}
      {run.log_text && (
        <details className="card">
          <summary style={{ cursor: "pointer", fontWeight: 500 }}>Journal d'exécution</summary>
          <pre className="code-block" tabIndex={0}>{run.log_text}</pre>
        </details>
      )}

      {run.status === "succeeded" && groups.length === 0 && (
        <EmptyState title="Aucune sortie dans ce calcul" description="Déclarez des sorties dans les composants, puis relancez le calcul." />
      )}
      {groups.map((group) => (
        <section key={group.key} aria-labelledby={`group-${group.key}`} style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          <h2 id={`group-${group.key}`} style={{ display: "flex", alignItems: "center", gap: 8 }}>
            {group.color && <span className="color-dot" style={{ background: group.color }} aria-hidden />}
            {group.title}
          </h2>
          {group.outputs.map((output) => <OutputCard key={output.name} output={output} runId={run.run_id} setsByName={setsByName} />)}
        </section>
      ))}
    </div>
  );
}
