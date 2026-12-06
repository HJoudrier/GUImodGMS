// Vue d'ensemble : une carte par composant, avec le nombre de paramètres et de sorties qu'il regroupe.

import { useState } from "react";
import { Link } from "react-router-dom";
import { Plus } from "lucide-react";
import { useRuns, useStudy } from "../api/hooks";
import { ComponentDialog } from "../components/ComponentDialog";
import { RunStatusBadge, formatDateTime } from "../components/RunWidgets";
import { EmptyState, ErrorBanner, LoadingIndicator } from "../components/ui";

export function OverviewPage() {
  const { data: study, isLoading, error } = useStudy();
  const { data: runs } = useRuns();
  const [isCreating, setIsCreating] = useState(false);

  if (isLoading) return <LoadingIndicator />;
  if (error || !study) return <ErrorBanner error={error ?? new Error("Étude indisponible")} />;

  const latestRun = runs?.[0];
  const unassignedParameterCount = study.parameters.filter((p) => p.component_name === null).length;
  const unassignedOutputCount = study.outputs.filter((o) => o.component_name === null).length;

  return (
    <div className="page">
      <header className="page-header">
        <div className="title-block">
          <h1>Vue d'ensemble</h1>
          <p className="muted">Regroupez les paramètres qui agissent sur un même périmètre dans un composant.</p>
        </div>
        <div className="page-actions">
          <button type="button" className="button primary" onClick={() => setIsCreating(true)}><Plus size={16} aria-hidden /> Nouveau composant</button>
        </div>
      </header>

      <section aria-label="Chiffres clés" className="stat-row">
        <div className="stat"><span className="stat-value">{study.sets.length}</span><span className="stat-label">ensembles</span></div>
        <div className="stat"><span className="stat-value">{study.parameters.length}</span><span className="stat-label">paramètres d'entrée</span></div>
        <div className="stat"><span className="stat-value">{study.outputs.length}</span><span className="stat-label">sorties déclarées</span></div>
        <div className="stat">
          <span className="stat-value" style={{ fontSize: "1rem", paddingTop: 8 }}>{latestRun ? <RunStatusBadge status={latestRun.status} /> : "—"}</span>
          <span className="stat-label">{latestRun ? `dernier calcul · ${formatDateTime(latestRun.created_at)}` : "aucun calcul"}</span>
        </div>
      </section>

      <section aria-labelledby="components-title" style={{ display: "flex", flexDirection: "column", gap: 16 }}>
        <h2 id="components-title">Composants</h2>
        {study.components.length === 0 && unassignedParameterCount === 0 ? (
          <EmptyState
            title="Aucun composant pour l'instant"
            description="Commencez par créer vos ensembles (temps, unités…), puis un composant, puis ses paramètres."
            action={<button type="button" className="button primary" onClick={() => setIsCreating(true)}><Plus size={16} aria-hidden /> Créer un composant</button>}
          />
        ) : (
          <div className="component-grid">
            {study.components.map((component) => (
              <Link key={component.name} to={`/components/${component.name}`} className="card component-card" style={{ ["--component-color" as string]: component.color }}>
                <div className="title-block">
                  <h3>{component.label}</h3>
                  {component.description && <p className="muted" style={{ fontSize: "0.85rem" }}>{component.description}</p>}
                </div>
                <div className="counts">
                  <span><b>{study.parameters.filter((p) => p.component_name === component.name).length}</b> paramètres</span>
                  <span><b>{study.outputs.filter((o) => o.component_name === component.name).length}</b> sorties</span>
                </div>
              </Link>
            ))}
            {(unassignedParameterCount > 0 || unassignedOutputCount > 0) && (
              <Link to="/components/_unassigned" className="card component-card">
                <div className="title-block"><h3>Non rattachés</h3><p className="muted" style={{ fontSize: "0.85rem" }}>Paramètres et sorties sans composant.</p></div>
                <div className="counts"><span><b>{unassignedParameterCount}</b> paramètres</span><span><b>{unassignedOutputCount}</b> sorties</span></div>
              </Link>
            )}
            <button type="button" className="card add-card" onClick={() => setIsCreating(true)}><Plus size={20} aria-hidden /> Nouveau composant</button>
          </div>
        )}
      </section>
      <ComponentDialog open={isCreating} onClose={() => setIsCreating(false)} />
    </div>
  );
}
