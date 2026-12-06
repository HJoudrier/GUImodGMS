// Gestion des ensembles globaux et sous-ensembles (temps, unités, etc.).

import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Clock, Pencil, Plus, Trash2 } from "lucide-react";
import { api } from "../api/client";
import { useRefreshStudy, useStudy } from "../api/hooks";
import type { SetDefinition } from "../api/types";
import { SetDialog } from "../components/SetDialog";
import { ConfirmDialog, EmptyState, ErrorBanner, LoadingIndicator } from "../components/ui";

export function SetsPage() {
  const { data: study, isLoading, error } = useStudy();
  const refreshStudy = useRefreshStudy();
  const [editedSet, setEditedSet] = useState<SetDefinition | "new" | null>(null);
  const [deletedSet, setDeletedSet] = useState<SetDefinition | null>(null);
  const deletion = useMutation({
    mutationFn: (name: string) => api.deleteSet(name),
    onSuccess: () => {
      refreshStudy();
      setDeletedSet(null);
    },
  });

  if (isLoading) return <LoadingIndicator />;
  if (error || !study) return <ErrorBanner error={error ?? new Error("Étude indisponible")} />;

  /** Nombre de paramètres et de sorties définis sur un ensemble. */
  const usageCount = (setName: string) =>
    study.parameters.filter((p) => p.dimension_set_names.includes(setName)).length + study.outputs.filter((o) => o.dimension_set_names.includes(setName)).length;

  return (
    <div className="page">
      <header className="page-header">
        <div className="title-block">
          <h1>Ensembles</h1>
          <p className="muted">Les indices du modèle : pas de temps, unités, nœuds… Les paramètres sont définis sur un ou plusieurs ensembles.</p>
        </div>
        <div className="page-actions">
          <button type="button" className="button primary" onClick={() => setEditedSet("new")}><Plus size={16} aria-hidden /> Nouvel ensemble</button>
        </div>
      </header>
      {study.sets.length === 0 ? (
        <EmptyState title="Aucun ensemble" description="Créez par exemple l'ensemble « t » des pas de temps, marqué comme axe de temps." />
      ) : (
        <div className="table-wrap unbounded">
          <table className="data-table">
            <thead>
              <tr><th scope="col">Nom</th><th scope="col">Libellé</th><th scope="col">Parent</th><th scope="col" className="number">Éléments</th><th scope="col">Aperçu</th><th scope="col" className="number">Utilisé par</th><th scope="col"><span className="visually-hidden">Actions</span></th></tr>
            </thead>
            <tbody>
              {study.sets.map((set) => (
                <tr key={set.name}>
                  <th scope="row" className="mono">
                    {set.name} {set.is_time_axis && <span className="badge info" title="Axe de temps"><Clock size={12} aria-hidden /> temps</span>}
                  </th>
                  <td>{set.label}</td>
                  <td className="mono">{set.parent_set_name ?? "—"}</td>
                  <td className="number">{set.elements.length}</td>
                  <td>
                    <div className="element-chips">
                      {set.elements.slice(0, 5).map((element) => <span key={element} className="badge">{element}</span>)}
                      {set.elements.length > 5 && <span className="muted">+{set.elements.length - 5}</span>}
                    </div>
                  </td>
                  <td className="number">{usageCount(set.name)}</td>
                  <td>
                    <div className="card-actions">
                      <button type="button" className="icon-button small" aria-label={`Modifier ${set.name}`} onClick={() => setEditedSet(set)}><Pencil size={16} aria-hidden /></button>
                      <button type="button" className="icon-button small" aria-label={`Supprimer ${set.name}`} onClick={() => setDeletedSet(set)}><Trash2 size={16} aria-hidden /></button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {editedSet !== null && (
        <SetDialog open onClose={() => setEditedSet(null)} existingSet={editedSet === "new" ? undefined : editedSet} allSets={study.sets} />
      )}
      <ConfirmDialog
        open={deletedSet !== null} title="Supprimer l'ensemble" confirmLabel="Supprimer" isBusy={deletion.isPending} error={deletion.error}
        onClose={() => setDeletedSet(null)} onConfirm={() => deletedSet && deletion.mutate(deletedSet.name)}
        message={<>Supprimer l'ensemble <b>{deletedSet?.name}</b> ? Impossible s'il est encore utilisé par un paramètre ou une sortie.</>}
      />
    </div>
  );
}
