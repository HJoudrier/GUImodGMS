// Création / modification d'un composant (regroupement de paramètres et de sorties).

import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { useRefreshStudy } from "../api/hooks";
import type { ComponentDefinition } from "../api/types";
import { slugifyToIdentifier } from "../lib/text";
import { Dialog, ErrorBanner } from "./ui";

const COLOR_CHOICES = ["#F59E0B", "#22C55E", "#38BDF8", "#A78BFA", "#F472B6", "#2DD4BF", "#FB923C", "#94A3B8"];

export function ComponentDialog(props: { open: boolean; onClose: () => void; existingComponent?: ComponentDefinition }) {
  const refreshStudy = useRefreshStudy();
  const navigate = useNavigate();
  const isEdit = props.existingComponent !== undefined;
  const [label, setLabel] = useState(props.existingComponent?.label ?? "");
  const [description, setDescription] = useState(props.existingComponent?.description ?? "");
  const [color, setColor] = useState(props.existingComponent?.color ?? COLOR_CHOICES[0]);
  const name = props.existingComponent?.name ?? slugifyToIdentifier(label);

  const mutation = useMutation({
    mutationFn: () => {
      const payload: ComponentDefinition = { name, label, description, color };
      return isEdit ? api.updateComponent(payload) : api.createComponent(payload);
    },
    onSuccess: (saved) => {
      refreshStudy();
      props.onClose();
      if (!isEdit) navigate(`/components/${saved.name}`);
    },
  });

  return (
    <Dialog
      open={props.open}
      onClose={props.onClose}
      title={isEdit ? "Modifier le composant" : "Nouveau composant"}
      footer={
        <>
          <button type="button" className="button" onClick={props.onClose}>Annuler</button>
          <button type="button" className="button primary" disabled={!label.trim() || !name || mutation.isPending} onClick={() => mutation.mutate()}>
            {isEdit ? "Enregistrer" : "Créer le composant"}
          </button>
        </>
      }
    >
      <div className="field">
        <label htmlFor="component-label">Nom du composant</label>
        <input id="component-label" className="input" value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Stockage batteries" autoComplete="off" />
        {name && <span className="hint">Identifiant interne : <code>{name}</code></span>}
      </div>
      <div className="field">
        <label htmlFor="component-description">Description (périmètre couvert)</label>
        <input id="component-description" className="input" value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Batteries stationnaires du site" />
      </div>
      <div className="field">
        <span className="field-label" id="component-color-label">Couleur</span>
        <div className="inline-actions" role="radiogroup" aria-labelledby="component-color-label">
          {COLOR_CHOICES.map((choice) => (
            <button
              key={choice} type="button" role="radio" aria-checked={color === choice} aria-label={`Couleur ${choice}`}
              onClick={() => setColor(choice)}
              style={{ width: 40, height: 40, borderRadius: 8, background: choice, cursor: "pointer", border: color === choice ? "3px solid var(--color-focus)" : "2px solid transparent" }}
            />
          ))}
        </div>
      </div>
      <ErrorBanner error={mutation.error} />
    </Dialog>
  );
}
