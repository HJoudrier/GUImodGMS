// Création / modification d'un ensemble (liste d'éléments, sous-ensemble, axe de temps).

import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { api } from "../api/client";
import { useRefreshStudy } from "../api/hooks";
import type { SetDefinition } from "../api/types";
import { generateSequence, parseElementList } from "../lib/text";
import { Dialog, ErrorBanner } from "./ui";

export function SetDialog(props: { open: boolean; onClose: () => void; existingSet?: SetDefinition; allSets: SetDefinition[] }) {
  const refreshStudy = useRefreshStudy();
  const isEdit = props.existingSet !== undefined;
  const [name, setName] = useState(props.existingSet?.name ?? "");
  const [label, setLabel] = useState(props.existingSet?.label ?? "");
  const [description, setDescription] = useState(props.existingSet?.description ?? "");
  const [parentSetName, setParentSetName] = useState(props.existingSet?.parent_set_name ?? "");
  const [isTimeAxis, setIsTimeAxis] = useState(props.existingSet?.is_time_axis ?? false);
  const [elementsText, setElementsText] = useState(props.existingSet?.elements.join("\n") ?? "");
  const [sequencePrefix, setSequencePrefix] = useState("t");
  const [sequenceCount, setSequenceCount] = useState(24);

  const elements = parseElementList(elementsText);
  const mutation = useMutation({
    mutationFn: () => {
      const payload: SetDefinition = {
        name, label: label || name, description, elements, is_time_axis: isTimeAxis, parent_set_name: parentSetName || null,
      };
      return isEdit ? api.updateSet(payload) : api.createSet(payload);
    },
    onSuccess: () => {
      refreshStudy();
      props.onClose();
    },
  });

  const parentCandidates = props.allSets.filter((candidate) => candidate.name !== name);
  const parentElements = new Set(props.allSets.find((s) => s.name === parentSetName)?.elements ?? []);
  const elementsOutsideParent = parentSetName ? elements.filter((element) => !parentElements.has(element)) : [];

  return (
    <Dialog
      open={props.open}
      onClose={props.onClose}
      title={isEdit ? `Modifier l'ensemble « ${props.existingSet?.name} »` : "Nouvel ensemble"}
      footer={
        <>
          <button type="button" className="button" onClick={props.onClose}>Annuler</button>
          <button type="button" className="button primary" disabled={!name || mutation.isPending} onClick={() => mutation.mutate()}>
            {isEdit ? "Enregistrer" : "Créer l'ensemble"}
          </button>
        </>
      }
    >
      <div className="form-grid">
        <div className="field">
          <label htmlFor="set-name">Nom GAMS</label>
          <input id="set-name" className="input mono" value={name} disabled={isEdit} onChange={(e) => setName(e.target.value)} placeholder="t" autoComplete="off" />
          <span className="hint">Doit correspondre au nom de l'ensemble dans le modèle.</span>
        </div>
        <div className="field">
          <label htmlFor="set-label">Libellé</label>
          <input id="set-label" className="input" value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Pas de temps horaires" />
        </div>
        <div className="field">
          <label htmlFor="set-parent">Sous-ensemble de</label>
          <select id="set-parent" className="select" value={parentSetName} onChange={(e) => setParentSetName(e.target.value)}>
            <option value="">— ensemble indépendant —</option>
            {parentCandidates.map((candidate) => <option key={candidate.name} value={candidate.name}>{candidate.name} · {candidate.label}</option>)}
          </select>
        </div>
        <div className="field">
          <span className="field-label">Rôle dans les graphiques</span>
          <label className="checkbox-row">
            <input type="checkbox" checked={isTimeAxis} onChange={(e) => setIsTimeAxis(e.target.checked)} />
            Axe de temps (abscisse des séries temporelles)
          </label>
        </div>
        <div className="field full">
          <label htmlFor="set-description">Description</label>
          <input id="set-description" className="input" value={description} onChange={(e) => setDescription(e.target.value)} />
        </div>
        <div className="field full">
          <label htmlFor="set-elements">Éléments ({elements.length})</label>
          <textarea id="set-elements" className="textarea mono" value={elementsText} onChange={(e) => setElementsText(e.target.value)} placeholder={"BESS_1\nBESS_2"} />
          <span className="hint">Un élément par ligne (ou séparés par des virgules). Sans espace en début/fin, sans apostrophe ni point.</span>
          {elementsOutsideParent.length > 0 && (
            <span className="hint" style={{ color: "var(--color-danger)" }} role="alert">
              Absents du parent « {parentSetName} » : {elementsOutsideParent.slice(0, 5).join(", ")}
            </span>
          )}
        </div>
        <fieldset className="field full" style={{ border: "1px solid var(--color-border)", borderRadius: 8, padding: 12 }}>
          <legend className="field-label" style={{ padding: "0 6px" }}>Générer une séquence</legend>
          <div className="inline-actions">
            <div className="field" style={{ width: 120 }}>
              <label htmlFor="seq-prefix">Préfixe</label>
              <input id="seq-prefix" className="input mono" value={sequencePrefix} onChange={(e) => setSequencePrefix(e.target.value)} />
            </div>
            <div className="field" style={{ width: 140 }}>
              <label htmlFor="seq-count">Nombre</label>
              <input id="seq-count" type="number" min={1} max={100000} className="input mono" value={sequenceCount} onChange={(e) => setSequenceCount(Number(e.target.value))} />
            </div>
            <button
              type="button" className="button" style={{ alignSelf: "flex-end" }}
              onClick={() => setElementsText(generateSequence(sequencePrefix, 1, Math.max(1, sequenceCount), String(sequenceCount).length).join("\n"))}
            >
              Remplacer les éléments
            </button>
          </div>
        </fieldset>
      </div>
      {isEdit && <p className="muted" style={{ fontSize: "0.85rem" }}>Retirer un élément supprime aussi les valeurs de paramètres qui lui sont associées.</p>}
      <ErrorBanner error={mutation.error} />
    </Dialog>
  );
}
