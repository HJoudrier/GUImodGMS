// Carte d'un paramètre : en-tête (nom, unité, dimensions) + panneau de valeurs.

import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Pencil, Trash2 } from "lucide-react";
import { api } from "../api/client";
import { useRefreshStudy } from "../api/hooks";
import type { ComponentDefinition, ParameterDefinition, SetDefinition } from "../api/types";
import { DefinitionDialog } from "./DefinitionDialog";
import { ParameterValuesPanel } from "./ParameterValuesPanel";
import { ConfirmDialog, DimensionBadge } from "./ui";

export function ParameterCard(props: { parameter: ParameterDefinition; setsByName: Map<string, SetDefinition>; sets: SetDefinition[]; components: ComponentDefinition[] }) {
  const { parameter } = props;
  const refreshStudy = useRefreshStudy();
  const [isEditing, setIsEditing] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const deletion = useMutation({
    mutationFn: () => api.deleteParameter(parameter.name),
    onSuccess: () => {
      refreshStudy();
      setIsDeleting(false);
    },
  });

  return (
    <article className="card" aria-labelledby={`parameter-${parameter.name}`}>
      <div className="card-header">
        <div className="title-block">
          <h3 id={`parameter-${parameter.name}`}>{parameter.label}</h3>
          <div className="badge-row">
            <span className="badge mono">{parameter.name}</span>
            {parameter.unit && parameter.unit !== "-" && <span className="badge mono">{parameter.unit}</span>}
            <DimensionBadge dimensionSetNames={parameter.dimension_set_names} />
            {parameter.default_value !== null && <span className="badge info" title="Valeur par défaut appliquée aux combinaisons non saisies">défaut {parameter.default_value}</span>}
          </div>
          {parameter.description && <p className="muted" style={{ fontSize: "0.85rem" }}>{parameter.description}</p>}
        </div>
        <div className="card-actions">
          <button type="button" className="icon-button small" aria-label={`Modifier ${parameter.label}`} onClick={() => setIsEditing(true)}><Pencil size={16} aria-hidden /></button>
          <button type="button" className="icon-button small" aria-label={`Supprimer ${parameter.label}`} onClick={() => setIsDeleting(true)}><Trash2 size={16} aria-hidden /></button>
        </div>
      </div>
      <ParameterValuesPanel parameter={parameter} setsByName={props.setsByName} />
      <DefinitionDialog open={isEditing} onClose={() => setIsEditing(false)} kind="parameter" sets={props.sets} components={props.components} existingDefinition={parameter} />
      <ConfirmDialog
        open={isDeleting} title="Supprimer le paramètre" confirmLabel="Supprimer" isBusy={deletion.isPending} error={deletion.error}
        onClose={() => setIsDeleting(false)} onConfirm={() => deletion.mutate()}
        message={<>Supprimer <b>{parameter.label}</b> (<code>{parameter.name}</code>) et toutes ses valeurs ? Cette action est définitive.</>}
      />
    </article>
  );
}
