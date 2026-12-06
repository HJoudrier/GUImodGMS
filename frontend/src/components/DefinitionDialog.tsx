// Création / modification de la définition d'un paramètre d'entrée ou d'une sortie (même formulaire, champs voisins).

import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { api } from "../api/client";
import { useRefreshStudy } from "../api/hooks";
import type { ComponentDefinition, OutputDefinition, ParameterDefinition, SetDefinition } from "../api/types";
import { parseLooseNumber } from "../lib/text";
import { Dialog, ErrorBanner } from "./ui";

type DefinitionKind = "parameter" | "output";

interface DefinitionDialogProps {
  open: boolean;
  onClose: () => void;
  kind: DefinitionKind;
  sets: SetDefinition[];
  components: ComponentDefinition[];
  /** Composant présélectionné à la création. */
  defaultComponentName?: string | null;
  existingDefinition?: ParameterDefinition | OutputDefinition;
}

export function DefinitionDialog(props: DefinitionDialogProps) {
  const refreshStudy = useRefreshStudy();
  const existing = props.existingDefinition;
  const isEdit = existing !== undefined;
  const isParameter = props.kind === "parameter";
  const [name, setName] = useState(existing?.name ?? "");
  const [label, setLabel] = useState(existing?.label ?? "");
  const [unit, setUnit] = useState(existing?.unit ?? "");
  const [description, setDescription] = useState(existing?.description ?? "");
  const [componentName, setComponentName] = useState(existing?.component_name ?? props.defaultComponentName ?? "");
  const [dimensionSetNames, setDimensionSetNames] = useState<string[]>(existing?.dimension_set_names ?? []);
  const [defaultValueText, setDefaultValueText] = useState(
    existing && "default_value" in existing && existing.default_value !== null ? String(existing.default_value) : "",
  );

  const parsedDefaultValue = parseLooseNumber(defaultValueText);
  const isDefaultValueInvalid = parsedDefaultValue !== null && Number.isNaN(parsedDefaultValue);

  const mutation = useMutation({
    mutationFn: () => {
      const common = { name, label: label || name, unit, description, dimension_set_names: dimensionSetNames, component_name: componentName || null };
      if (isParameter) {
        const payload: ParameterDefinition = { ...common, default_value: parsedDefaultValue };
        return isEdit ? api.updateParameter(payload) : api.createParameter(payload);
      }
      return isEdit ? api.updateOutput(common) : api.createOutput(common);
    },
    onSuccess: () => {
      refreshStudy();
      props.onClose();
    },
  });

  const noun = isParameter ? "paramètre" : "sortie";
  return (
    <Dialog
      open={props.open}
      onClose={props.onClose}
      title={isEdit ? `Modifier ${isParameter ? "le" : "la"} ${noun} « ${name} »` : `Nouveau ${noun}`}
      footer={
        <>
          <button type="button" className="button" onClick={props.onClose}>Annuler</button>
          <button type="button" className="button primary" disabled={!name || isDefaultValueInvalid || mutation.isPending} onClick={() => mutation.mutate()}>
            {isEdit ? "Enregistrer" : "Créer"}
          </button>
        </>
      }
    >
      <div className="form-grid">
        <div className="field">
          <label htmlFor="definition-name">Nom GAMS</label>
          <input id="definition-name" className="input mono" value={name} disabled={isEdit} onChange={(e) => setName(e.target.value)} placeholder={isParameter ? "bess_power_max" : "bess_state_of_charge"} autoComplete="off" />
          <span className="hint">Identique au symbole du modèle GAMS (lettres, chiffres, « _ »).</span>
        </div>
        <div className="field">
          <label htmlFor="definition-label">Libellé</label>
          <input id="definition-label" className="input" value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Puissance maximale" />
        </div>
        <div className="field">
          <label htmlFor="definition-unit">Unité</label>
          <input id="definition-unit" className="input mono" value={unit} onChange={(e) => setUnit(e.target.value)} placeholder="kW" />
        </div>
        <div className="field">
          <label htmlFor="definition-component">Composant</label>
          <select id="definition-component" className="select" value={componentName} onChange={(e) => setComponentName(e.target.value)}>
            <option value="">— non rattaché —</option>
            {props.components.map((component) => <option key={component.name} value={component.name}>{component.label}</option>)}
          </select>
        </div>

        <fieldset className="field full" style={{ border: "1px solid var(--color-border)", borderRadius: 8, padding: 12 }}>
          <legend className="field-label" style={{ padding: "0 6px" }}>Dimensions (ensembles sur lesquels {isParameter ? "il" : "elle"} est défini{isParameter ? "" : "e"})</legend>
          {dimensionSetNames.length === 0 && <p className="muted">Aucune dimension : {isParameter ? "valeur unique (scalaire)" : "valeur unique"}.</p>}
          {dimensionSetNames.map((dimensionSetName, position) => (
            <div className="dimension-row" key={position} style={{ marginBottom: 8 }}>
              <select
                className="select" aria-label={`Dimension ${position + 1}`} value={dimensionSetName} disabled={isEdit}
                onChange={(e) => setDimensionSetNames(dimensionSetNames.map((current, i) => (i === position ? e.target.value : current)))}
              >
                {props.sets.map((set) => <option key={set.name} value={set.name}>{set.name} · {set.label} ({set.elements.length})</option>)}
              </select>
              {!isEdit && (
                <button type="button" className="icon-button" aria-label={`Retirer la dimension ${position + 1}`} onClick={() => setDimensionSetNames(dimensionSetNames.filter((_, i) => i !== position))}>
                  <Trash2 size={16} aria-hidden />
                </button>
              )}
            </div>
          ))}
          {!isEdit && (
            <button type="button" className="button small" disabled={props.sets.length === 0} onClick={() => setDimensionSetNames([...dimensionSetNames, props.sets[0].name])}>
              <Plus size={14} aria-hidden /> Ajouter une dimension
            </button>
          )}
          {isEdit && <span className="hint">Les dimensions ne sont pas modifiables : supprimez puis recréez.</span>}
          {!isEdit && props.sets.length === 0 && <span className="hint">Créez d'abord un ensemble dans l'onglet « Ensembles ».</span>}
        </fieldset>

        {isParameter && (
          <div className="field">
            <label htmlFor="definition-default">Valeur par défaut (optionnel)</label>
            <input id="definition-default" className="input mono" inputMode="decimal" value={defaultValueText} aria-invalid={isDefaultValueInvalid} onChange={(e) => setDefaultValueText(e.target.value)} placeholder="ex. 0.95" />
            <span className="hint">Appliquée aux combinaisons non saisies lors de l'écriture du fichier GAMS.</span>
          </div>
        )}
        <div className={`field ${isParameter ? "" : "full"}`}>
          <label htmlFor="definition-description">Description</label>
          <input id="definition-description" className="input" value={description} onChange={(e) => setDescription(e.target.value)} />
        </div>
      </div>
      <ErrorBanner error={mutation.error} />
    </Dialog>
  );
}
