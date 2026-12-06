// Carte d'une sortie : définition + valeurs obtenues pour un calcul donné.

import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Pencil, Trash2 } from "lucide-react";
import { api, ApiError } from "../api/client";
import { useRefreshStudy, useRunOutputValues } from "../api/hooks";
import type { ComponentDefinition, OutputDefinition, SetDefinition } from "../api/types";
import { formatNumber } from "../lib/chartModel";
import { DefinitionDialog } from "./DefinitionDialog";
import { ConfirmDialog, DimensionBadge, ErrorBanner, LoadingIndicator } from "./ui";
import { ValuesChart } from "./ValuesChart";

export function OutputCard(props: {
  output: OutputDefinition;
  runId: string | undefined;
  setsByName: Map<string, SetDefinition>;
  /** Si fourni, affiche les boutons modifier/supprimer. */
  editing?: { sets: SetDefinition[]; components: ComponentDefinition[] };
}) {
  const { output } = props;
  const refreshStudy = useRefreshStudy();
  const [isEditing, setIsEditing] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const { data, isLoading, error } = useRunOutputValues(props.runId, output.name);
  const deletion = useMutation({
    mutationFn: () => api.deleteOutput(output.name),
    onSuccess: () => {
      refreshStudy();
      setIsDeleting(false);
    },
  });

  const isMissingInRun = error instanceof ApiError && error.statusCode === 404;
  return (
    <article className="card" aria-labelledby={`output-${output.name}`}>
      <div className="card-header">
        <div className="title-block">
          <h3 id={`output-${output.name}`}>{output.label}</h3>
          <div className="badge-row">
            <span className="badge mono">{output.name}</span>
            {output.unit && output.unit !== "-" && <span className="badge mono">{output.unit}</span>}
            <DimensionBadge dimensionSetNames={output.dimension_set_names} />
          </div>
          {output.description && <p className="muted" style={{ fontSize: "0.85rem" }}>{output.description}</p>}
        </div>
        {props.editing && (
          <div className="card-actions">
            <button type="button" className="icon-button small" aria-label={`Modifier ${output.label}`} onClick={() => setIsEditing(true)}><Pencil size={16} aria-hidden /></button>
            <button type="button" className="icon-button small" aria-label={`Supprimer ${output.label}`} onClick={() => setIsDeleting(true)}><Trash2 size={16} aria-hidden /></button>
          </div>
        )}
      </div>

      {!props.runId && <p className="muted">Lancez un calcul pour obtenir des valeurs.</p>}
      {props.runId && isLoading && <LoadingIndicator />}
      {props.runId && isMissingInRun && <p className="muted">Cette sortie n'est pas présente dans le calcul sélectionné.</p>}
      {props.runId && error && !isMissingInRun && <ErrorBanner error={error} />}
      {data && output.dimension_set_names.length === 0 && (
        <p><span className="mono" style={{ fontSize: "1.8rem" }}>{formatNumber(data.entries[0]?.value)}</span> <span className="muted mono">{output.unit}</span></p>
      )}
      {data && output.dimension_set_names.length > 0 && (
        <ValuesChart title={output.label} unit={output.unit} dimensionSetNames={output.dimension_set_names} entries={data.entries} setsByName={props.setsByName} />
      )}

      {props.editing && (
        <>
          <DefinitionDialog open={isEditing} onClose={() => setIsEditing(false)} kind="output" sets={props.editing.sets} components={props.editing.components} existingDefinition={output} />
          <ConfirmDialog
            open={isDeleting} title="Supprimer la sortie" confirmLabel="Supprimer" isBusy={deletion.isPending} error={deletion.error}
            onClose={() => setIsDeleting(false)} onConfirm={() => deletion.mutate()}
            message={<>Retirer <b>{output.label}</b> (<code>{output.name}</code>) des sorties à récupérer ? Les anciens calculs conservent leurs valeurs.</>}
          />
        </>
      )}
    </article>
  );
}
