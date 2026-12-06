// Page d'un composant : ses paramètres (saisie et courbes) et ses sorties (résultats d'un calcul).

import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useMutation } from "@tanstack/react-query";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { api } from "../api/client";
import { useRefreshStudy, useRuns, useStudyIndex } from "../api/hooks";
import { ComponentDialog } from "../components/ComponentDialog";
import { DefinitionDialog } from "../components/DefinitionDialog";
import { OutputCard } from "../components/OutputCard";
import { ParameterCard } from "../components/ParameterCard";
import { RunSelect } from "../components/RunWidgets";
import { ConfirmDialog, EmptyState, ErrorBanner, LoadingIndicator } from "../components/ui";

const UNASSIGNED_ROUTE_NAME = "_unassigned";

export function ComponentPage() {
  const { componentName = "" } = useParams();
  const navigate = useNavigate();
  const refreshStudy = useRefreshStudy();
  const [searchParams, setSearchParams] = useSearchParams();
  const { study, setsByName, componentsByName, isLoading, error } = useStudyIndex();
  const { data: runs = [] } = useRuns();
  const [dialog, setDialog] = useState<"edit" | "delete" | "parameter" | "output" | null>(null);

  const deletion = useMutation({
    mutationFn: () => api.deleteComponent(componentName),
    onSuccess: () => {
      refreshStudy();
      navigate("/");
    },
  });

  if (isLoading) return <LoadingIndicator />;
  if (error || !study) return <ErrorBanner error={error ?? new Error("Étude indisponible")} />;

  const isUnassigned = componentName === UNASSIGNED_ROUTE_NAME;
  const component = componentsByName.get(componentName);
  if (!isUnassigned && !component) {
    return <EmptyState title="Composant introuvable" action={<Link className="button" to="/">Retour à la vue d'ensemble</Link>} />;
  }

  const belongsHere = (owner: string | null) => (isUnassigned ? owner === null : owner === componentName);
  const parameters = study.parameters.filter((p) => belongsHere(p.component_name));
  const outputs = study.outputs.filter((o) => belongsHere(o.component_name));
  const activeTab = searchParams.get("tab") === "outputs" ? "outputs" : "parameters";
  const latestSucceededRun = runs.find((run) => run.status === "succeeded");
  const selectedRunId = searchParams.get("run") ?? latestSucceededRun?.run_id;

  /** Met à jour un paramètre d'URL (onglet, calcul sélectionné) sans perdre les autres. */
  const updateSearch = (changes: Record<string, string>) => setSearchParams({ ...Object.fromEntries(searchParams), ...changes }, { replace: true });
  const title = isUnassigned ? "Non rattachés" : component!.label;

  return (
    <div className="page">
      <header className="page-header">
        <div className="title-block">
          <div className="breadcrumb"><Link to="/">Vue d'ensemble</Link> / Composants</div>
          <h1 style={{ display: "flex", alignItems: "center", gap: 12 }}>
            {component && <span className="color-dot" style={{ background: component.color, width: 14, height: 14 }} aria-hidden />}
            {title}
          </h1>
          <p className="muted">{isUnassigned ? "Paramètres et sorties qui ne sont rattachés à aucun composant." : component!.description || "Aucune description."}</p>
        </div>
        <div className="page-actions">
          {!isUnassigned && (
            <>
              <button type="button" className="button" onClick={() => setDialog("edit")}><Pencil size={16} aria-hidden /> Modifier</button>
              <button type="button" className="button danger" onClick={() => setDialog("delete")}><Trash2 size={16} aria-hidden /> Supprimer</button>
            </>
          )}
        </div>
      </header>

      <div className="tabs" role="tablist" aria-label="Contenu du composant">
        <button type="button" role="tab" id="tab-parameters" aria-selected={activeTab === "parameters"} aria-controls="panel-parameters" className="tab" onClick={() => updateSearch({ tab: "parameters" })}>Paramètres ({parameters.length})</button>
        <button type="button" role="tab" id="tab-outputs" aria-selected={activeTab === "outputs"} aria-controls="panel-outputs" className="tab" onClick={() => updateSearch({ tab: "outputs" })}>Sorties ({outputs.length})</button>
      </div>

      {activeTab === "parameters" ? (
        <section id="panel-parameters" role="tabpanel" aria-labelledby="tab-parameters" style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          <div className="page-actions">
            <button type="button" className="button primary" onClick={() => setDialog("parameter")}><Plus size={16} aria-hidden /> Ajouter un paramètre</button>
          </div>
          {parameters.length === 0 ? (
            <EmptyState title="Aucun paramètre" description="Ajoutez les paramètres d'entrée du modèle qui concernent ce composant." />
          ) : (
            parameters.map((parameter) => (
              <ParameterCard key={parameter.name} parameter={parameter} setsByName={setsByName} sets={study.sets} components={study.components} />
            ))
          )}
        </section>
      ) : (
        <section id="panel-outputs" role="tabpanel" aria-labelledby="tab-outputs" style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          <div className="page-actions" style={{ alignItems: "flex-end", justifyContent: "space-between" }}>
            <RunSelect runs={runs} selectedRunId={selectedRunId} onChange={(runId) => updateSearch({ run: runId })} />
            <button type="button" className="button primary" onClick={() => setDialog("output")}><Plus size={16} aria-hidden /> Déclarer une sortie</button>
          </div>
          {outputs.length === 0 ? (
            <EmptyState title="Aucune sortie déclarée" description="Déclarez les variables ou paramètres GAMS à récupérer après le calcul." />
          ) : (
            outputs.map((output) => (
              <OutputCard key={output.name} output={output} runId={selectedRunId} setsByName={setsByName} editing={{ sets: study.sets, components: study.components }} />
            ))
          )}
        </section>
      )}

      {dialog === "edit" && component && <ComponentDialog open onClose={() => setDialog(null)} existingComponent={component} />}
      {(dialog === "parameter" || dialog === "output") && (
        <DefinitionDialog open onClose={() => setDialog(null)} kind={dialog} sets={study.sets} components={study.components} defaultComponentName={isUnassigned ? null : componentName} />
      )}
      <ConfirmDialog
        open={dialog === "delete"} title="Supprimer le composant" confirmLabel="Supprimer" isBusy={deletion.isPending} error={deletion.error}
        onClose={() => setDialog(null)} onConfirm={() => deletion.mutate()}
        message={<>Supprimer <b>{title}</b> ? Ses {parameters.length} paramètre(s) et {outputs.length} sortie(s) sont conservés mais deviennent « non rattachés ».</>}
      />
    </div>
  );
}
