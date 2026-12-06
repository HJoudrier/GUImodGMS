// Calculs : réglages d'exécution, lancement, aperçu du fichier d'entrée GAMS et historique.

import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Eye, FileCode2, Play, Trash2 } from "lucide-react";
import { api } from "../api/client";
import { useRuns } from "../api/hooks";
import type { RunRecord, RunSettings } from "../api/types";
import { RunStatusBadge, formatDateTime } from "../components/RunWidgets";
import { ConfirmDialog, Dialog, EmptyState, ErrorBanner, InfoBanner, LoadingIndicator } from "../components/ui";

const MODEL_CONTRACT_SNIPPET = `$if not set interface_data    $abort "interface_data non défini"
$include "%interface_data%"     * ensembles et paramètres envoyés par l'interface

* ... votre modèle existant ...

execute_unload "%interface_results%", sortie_1, sortie_2;   * noms déclarés dans l'interface`;

/** Réglages d'exécution (mode démo ou GAMS réel). */
function RunSettingsForm() {
  const queryClient = useQueryClient();
  const { data: savedSettings, isLoading } = useQuery({ queryKey: ["run-settings"], queryFn: api.getRunSettings });
  const [settings, setSettings] = useState<RunSettings | null>(null);
  useEffect(() => { if (savedSettings) setSettings(savedSettings); }, [savedSettings]);
  const mutation = useMutation({
    mutationFn: (next: RunSettings) => api.updateRunSettings(next),
    onSuccess: (saved) => queryClient.setQueryData(["run-settings"], saved),
  });
  const [isPreviewOpen, setIsPreviewOpen] = useState(false);
  const preview = useQuery({ queryKey: ["model-input-preview"], queryFn: api.getModelInputPreview, enabled: isPreviewOpen, gcTime: 0 });

  if (isLoading || !settings) return <LoadingIndicator />;
  const update = (changes: Partial<RunSettings>) => setSettings({ ...settings, ...changes });
  const isGams = settings.runner_kind === "gams_cli";
  const isDirty = JSON.stringify(settings) !== JSON.stringify(savedSettings);

  return (
    <section className="card" aria-labelledby="settings-title">
      <h2 id="settings-title">Réglages d'exécution</h2>
      <div className="form-grid">
        <div className="field full">
          <label htmlFor="runner-kind">Mode de calcul</label>
          <select id="runner-kind" className="select" value={settings.runner_kind} onChange={(e) => update({ runner_kind: e.target.value })}>
            <option value="demo">Démonstration (simulation intégrée, sans GAMS)</option>
            <option value="gams_cli">GAMS (ligne de commande)</option>
          </select>
        </div>
        {!isGams && (
          <div className="full">
            <InfoBanner>Le mode démonstration utilise une règle de dispatch simple (pas d'optimisation) et ne fonctionne que sur le projet de démonstration. Choisissez « GAMS » pour votre modèle.</InfoBanner>
          </div>
        )}
        {isGams && (
          <>
            <div className="field full">
              <label htmlFor="model-path">Fichier du modèle (.gms)</label>
              <input id="model-path" className="input mono" value={settings.model_file_path} onChange={(e) => update({ model_file_path: e.target.value })} placeholder="/chemin/vers/mon_modele.gms" />
            </div>
            <div className="field">
              <label htmlFor="gams-path">Exécutable GAMS</label>
              <input id="gams-path" className="input mono" value={settings.gams_executable_path} onChange={(e) => update({ gams_executable_path: e.target.value })} />
            </div>
            <div className="field">
              <label htmlFor="gdxdump-path">Exécutable gdxdump</label>
              <input id="gdxdump-path" className="input mono" value={settings.gdxdump_executable_path} onChange={(e) => update({ gdxdump_executable_path: e.target.value })} />
            </div>
            <div className="field full">
              <label htmlFor="gams-args">Arguments GAMS supplémentaires</label>
              <input id="gams-args" className="input mono" value={settings.extra_gams_arguments} onChange={(e) => update({ extra_gams_arguments: e.target.value })} placeholder="--scenario=base optcr=0.01" />
            </div>
            <div className="full">
              <InfoBanner>
                <strong>Contrat avec votre modèle GAMS</strong> — à ajouter une seule fois :
                <pre className="code-block" style={{ marginTop: 8 }}>{MODEL_CONTRACT_SNIPPET}</pre>
              </InfoBanner>
            </div>
          </>
        )}
      </div>
      <div className="inline-actions">
        <button type="button" className="button primary" disabled={!isDirty || mutation.isPending} onClick={() => mutation.mutate(settings)}>Enregistrer les réglages</button>
        <button type="button" className="button" onClick={() => setIsPreviewOpen(true)}><FileCode2 size={16} aria-hidden /> Aperçu du fichier d'entrée GAMS</button>
      </div>
      <ErrorBanner error={mutation.error} />
      <Dialog open={isPreviewOpen} onClose={() => setIsPreviewOpen(false)} title="Fichier d'entrée GAMS généré" wide>
        {preview.isLoading && <LoadingIndicator />}
        <ErrorBanner error={preview.error} />
        {preview.data && <pre className="code-block" style={{ maxHeight: "60vh" }} tabIndex={0}>{preview.data.text}</pre>}
      </Dialog>
    </section>
  );
}

export function RunsPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { data: runs = [], isLoading } = useRuns();
  const [label, setLabel] = useState("");
  const [runToDelete, setRunToDelete] = useState<RunRecord | null>(null);

  const start = useMutation({
    mutationFn: () => api.startRun(label),
    onSuccess: (run) => {
      setLabel("");
      void queryClient.invalidateQueries({ queryKey: ["runs"] });
      navigate(`/runs/${run.run_id}`);
    },
  });
  const deletion = useMutation({
    mutationFn: (runId: string) => api.deleteRun(runId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["runs"] });
      setRunToDelete(null);
    },
  });

  return (
    <div className="page">
      <header className="page-header">
        <div className="title-block">
          <h1>Calculs</h1>
          <p className="muted">Lancez le modèle avec les valeurs actuelles et consultez l'historique des résultats.</p>
        </div>
      </header>

      <section className="card" aria-labelledby="launch-title">
        <h2 id="launch-title">Lancer un calcul</h2>
        <div className="inline-actions" style={{ alignItems: "flex-end" }}>
          <div className="field" style={{ flex: 1, minWidth: 240 }}>
            <label htmlFor="run-label">Nom du calcul (optionnel)</label>
            <input id="run-label" className="input" value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Scénario de base" onKeyDown={(e) => e.key === "Enter" && start.mutate()} />
          </div>
          <button type="button" className="button primary" disabled={start.isPending} onClick={() => start.mutate()}><Play size={16} aria-hidden /> Lancer</button>
        </div>
        <span className="hint muted" style={{ fontSize: "0.8rem" }}>Les valeurs sont figées au moment du lancement : vous pouvez continuer à les modifier pendant le calcul.</span>
        <ErrorBanner error={start.error} />
      </section>

      <RunSettingsForm />

      <section aria-labelledby="history-title" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        <h2 id="history-title">Historique</h2>
        {isLoading ? <LoadingIndicator /> : runs.length === 0 ? (
          <EmptyState title="Aucun calcul" description="Lancez un premier calcul pour voir apparaître les sorties." />
        ) : (
          <div className="table-wrap unbounded">
            <table className="data-table">
              <thead><tr><th scope="col">Nom</th><th scope="col">Statut</th><th scope="col">Mode</th><th scope="col">Lancé le</th><th scope="col">Terminé le</th><th scope="col"><span className="visually-hidden">Actions</span></th></tr></thead>
              <tbody>
                {runs.map((run) => (
                  <tr key={run.run_id}>
                    <th scope="row"><Link to={`/runs/${run.run_id}`}>{run.label}</Link></th>
                    <td><RunStatusBadge status={run.status} /></td>
                    <td className="mono">{run.runner_kind}</td>
                    <td>{formatDateTime(run.created_at)}</td>
                    <td>{formatDateTime(run.finished_at)}</td>
                    <td>
                      <div className="card-actions">
                        <Link className="icon-button small" to={`/runs/${run.run_id}`} aria-label={`Voir ${run.label}`}><Eye size={16} aria-hidden /></Link>
                        <button type="button" className="icon-button small" aria-label={`Supprimer ${run.label}`} onClick={() => setRunToDelete(run)}><Trash2 size={16} aria-hidden /></button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      <ConfirmDialog
        open={runToDelete !== null} title="Supprimer le calcul" confirmLabel="Supprimer" isBusy={deletion.isPending} error={deletion.error}
        onClose={() => setRunToDelete(null)} onConfirm={() => runToDelete && deletion.mutate(runToDelete.run_id)}
        message={<>Supprimer <b>{runToDelete?.label}</b> et tous ses résultats ?</>}
      />
    </div>
  );
}
