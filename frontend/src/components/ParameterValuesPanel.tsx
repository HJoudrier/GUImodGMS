// Édition des valeurs d'un paramètre, adaptée à sa forme : scalaire, grille (1D/2D), ou série temporelle (graphique + import).

import { useEffect, useMemo, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { FileUp, Wand2, Check } from "lucide-react";
import { api } from "../api/client";
import { useParameterValues } from "../api/hooks";
import type { ParameterDefinition, SetDefinition, ValueEntry } from "../api/types";
import { findTimeDimensionPosition } from "../lib/chartModel";
import { parseLooseNumber } from "../lib/text";
import { Dialog, ErrorBanner, LoadingIndicator } from "./ui";
import { ValuesChart } from "./ValuesChart";

const MAX_EDITABLE_CELLS = 1500;

/** Produit cartésien de listes d'éléments (colonnes d'une grille). */
function cartesian(lists: string[][]): string[][] {
  return lists.reduce<string[][]>((acc, list) => acc.flatMap((prefix) => list.map((element) => [...prefix, element])), [[]]);
}

// ------------------------------------------------------------------ import CSV

function CsvImportDialog(props: { open: boolean; onClose: () => void; parameter: ParameterDefinition; onImported: () => void }) {
  const [csvText, setCsvText] = useState("");
  const mutation = useMutation({
    mutationFn: () => api.importParameterValuesCsv(props.parameter.name, csvText),
    onSuccess: () => {
      props.onImported();
      props.onClose();
    },
  });
  const dims = props.parameter.dimension_set_names;
  return (
    <Dialog
      open={props.open}
      onClose={props.onClose}
      title={`Importer des valeurs : ${props.parameter.name}`}
      footer={
        <>
          <button type="button" className="button" onClick={props.onClose}>Annuler</button>
          <button type="button" className="button primary" disabled={!csvText.trim() || mutation.isPending} onClick={() => mutation.mutate()}>
            Importer et remplacer
          </button>
        </>
      }
    >
      <div className="field">
        <label htmlFor="csv-file">Fichier CSV</label>
        <input
          id="csv-file" type="file" accept=".csv,.txt,.tsv" className="input" style={{ paddingTop: 7 }}
          onChange={async (event) => {
            const file = event.target.files?.[0];
            if (file) setCsvText(await file.text());
          }}
        />
      </div>
      <div className="field">
        <label htmlFor="csv-text">… ou coller le contenu (depuis un tableur)</label>
        <textarea id="csv-text" className="textarea mono" value={csvText} onChange={(e) => setCsvText(e.target.value)} placeholder={dims.length === 1 ? "valeur\n12.5\n13.1\n…" : `${[...dims, "value"].join(",")}\n…`} />
      </div>
      <div className="banner info" style={{ flexDirection: "column", gap: 4 }}>
        <strong>Formats acceptés</strong>
        <span>• Une colonne de valeurs, dans l'ordre des éléments de l'ensemble (1 dimension).</span>
        <span>• Colonnes <code>{[...dims, "value"].join(", ")}</code>, une ligne par valeur.</span>
        {dims.length === 2 && <span>• Tableau croisé : première cellule = <code>{dims[0]}</code>, en-têtes = éléments de <code>{dims[1]}</code>.</span>}
        <span>Séparateur virgule, point-virgule ou tabulation ; virgule décimale acceptée avec « ; ». Les valeurs actuelles sont <b>remplacées</b>.</span>
      </div>
      <ErrorBanner error={mutation.error} />
    </Dialog>
  );
}

// ------------------------------------------------------------------ transformation de série

function TransformDialog(props: { open: boolean; onClose: () => void; parameter: ParameterDefinition; sets: Map<string, SetDefinition>; entries: ValueEntry[]; onDone: () => void }) {
  const [mode, setMode] = useState<"constant" | "multiply">(props.entries.length > 0 ? "multiply" : "constant");
  const [numberText, setNumberText] = useState("1");
  const parsed = parseLooseNumber(numberText);
  const isInvalid = parsed === null || Number.isNaN(parsed);
  const mutation = useMutation({
    mutationFn: () => {
      const factor = parsed as number;
      if (mode === "multiply") return api.replaceParameterValues(props.parameter.name, props.entries.map((e) => ({ index: e.index, value: e.value * factor })));
      const combinations = cartesian(props.parameter.dimension_set_names.map((n) => props.sets.get(n)?.elements ?? []));
      return api.replaceParameterValues(props.parameter.name, combinations.map((index) => ({ index, value: factor })));
    },
    onSuccess: () => {
      props.onDone();
      props.onClose();
    },
  });
  return (
    <Dialog
      open={props.open}
      onClose={props.onClose}
      title={`Transformer : ${props.parameter.name}`}
      footer={
        <>
          <button type="button" className="button" onClick={props.onClose}>Annuler</button>
          <button type="button" className="button primary" disabled={isInvalid || mutation.isPending} onClick={() => mutation.mutate()}>Appliquer</button>
        </>
      }
    >
      <fieldset className="field" style={{ border: "none", padding: 0, margin: 0 }}>
        <legend className="field-label">Opération</legend>
        <label className="checkbox-row"><input type="radio" name="transform-mode" checked={mode === "multiply"} disabled={props.entries.length === 0} onChange={() => setMode("multiply")} /> Multiplier toutes les valeurs par un facteur</label>
        <label className="checkbox-row"><input type="radio" name="transform-mode" checked={mode === "constant"} onChange={() => setMode("constant")} /> Remplacer par une valeur constante (toutes les combinaisons)</label>
      </fieldset>
      <div className="field">
        <label htmlFor="transform-number">{mode === "multiply" ? "Facteur" : "Valeur"}</label>
        <input id="transform-number" className="input mono" inputMode="decimal" value={numberText} aria-invalid={isInvalid} onChange={(e) => setNumberText(e.target.value)} />
      </div>
      <ErrorBanner error={mutation.error} />
    </Dialog>
  );
}

// ------------------------------------------------------------------ grille éditable

/** Grille d'édition pour scalaires (1 cellule), vecteurs (1 dimension) et matrices (2 dimensions ou plus). */
function EditableGrid(props: { parameter: ParameterDefinition; sets: Map<string, SetDefinition>; entries: ValueEntry[]; onSaved: () => void }) {
  const { parameter } = props;
  const dims = parameter.dimension_set_names;
  const rowLabels = dims.length === 0 ? ["valeur"] : (props.sets.get(dims[0])?.elements ?? []);
  const columnCombinations = useMemo(
    () => (dims.length <= 1 ? [[]] : cartesian(dims.slice(1).map((n) => props.sets.get(n)?.elements ?? []))),
    [dims, props.sets],
  );
  const cellCount = rowLabels.length * columnCombinations.length;

  const toKey = (row: string, combination: string[]) => (dims.length === 0 ? "" : [row, ...combination].join("\u0000"));
  const initialDraft = useMemo(() => {
    const draft: Record<string, string> = {};
    props.entries.forEach((entry) => (draft[entry.index.join("\u0000")] = String(entry.value)));
    return draft;
  }, [props.entries]);

  const [draft, setDraft] = useState(initialDraft);
  useEffect(() => setDraft(initialDraft), [initialDraft]);

  const invalidKeys = Object.entries(draft).filter(([, text]) => { const n = parseLooseNumber(text); return n !== null && Number.isNaN(n); }).map(([key]) => key);
  const isDirty = JSON.stringify(draft) !== JSON.stringify(initialDraft);

  const draftEntries: ValueEntry[] = useMemo(
    () => Object.entries(draft).flatMap(([key, text]) => {
      const number = parseLooseNumber(text);
      return number === null || Number.isNaN(number) ? [] : [{ index: key === "" ? [] : key.split("\u0000"), value: number }];
    }),
    [draft],
  );

  const mutation = useMutation({
    mutationFn: () => api.replaceParameterValues(parameter.name, draftEntries),
    onSuccess: props.onSaved,
  });

  if (dims.length === 0) {
    // Scalaire : un simple champ numérique avec son unité, plus lisible qu'un tableau d'une cellule.
    const scalarText = draft[""] ?? "";
    const isScalarInvalid = invalidKeys.includes("");
    return (
      <div className="card" style={{ background: "transparent", padding: 0, border: "none" }}>
        <div className="number-with-unit">
          <input
            className="input mono" style={{ maxWidth: 200 }} inputMode="decimal" aria-label={parameter.label}
            aria-invalid={isScalarInvalid} value={scalarText} placeholder="non saisi"
            onChange={(e) => setDraft({ ...draft, "": e.target.value })}
            onKeyDown={(e) => e.key === "Enter" && isDirty && !isScalarInvalid && mutation.mutate()}
          />
          <span className="unit">{parameter.unit === "-" ? "" : parameter.unit}</span>
          <button type="button" className="button primary small" disabled={!isDirty || isScalarInvalid || mutation.isPending} onClick={() => mutation.mutate()}>
            <Check size={14} aria-hidden /> Enregistrer
          </button>
          {isDirty && <button type="button" className="button small ghost" onClick={() => setDraft(initialDraft)}>Annuler</button>}
          {isScalarInvalid && <span role="alert" style={{ color: "var(--color-danger)" }}>Valeur non numérique.</span>}
          {mutation.isSuccess && !isDirty && <span className="muted">Enregistré</span>}
        </div>
        <ErrorBanner error={mutation.error} />
      </div>
    );
  }
  if (cellCount > MAX_EDITABLE_CELLS) {
    return <ValuesChart title={parameter.label} unit={parameter.unit} dimensionSetNames={dims} entries={props.entries} setsByName={props.sets} />;
  }
  const columnLabels = dims.length <= 1 ? [parameter.unit || "valeur"] : columnCombinations.map((c) => c.join(" · "));

  return (
    <div className="card" style={{ background: "transparent", padding: 0, border: "none" }}>
      {dims.length === 1 && <ValuesChart title={parameter.label} unit={parameter.unit} dimensionSetNames={dims} entries={draftEntries} setsByName={props.sets} hideTableToggle />}
      {rowLabels.length === 0 && <p className="muted">L'ensemble « {dims[0]} » n'a pas encore d'éléments.</p>}
      {rowLabels.length > 0 && (
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">{dims.length === 0 ? "" : dims[0]}</th>
                {columnLabels.map((label) => <th key={label} scope="col" className="number">{label}</th>)}
              </tr>
            </thead>
            <tbody>
              {rowLabels.map((row) => (
                <tr key={row}>
                  <th scope="row" className="mono">{dims.length === 0 ? "valeur" : row}</th>
                  {columnCombinations.map((combination, column) => {
                    const key = toKey(row, combination);
                    return (
                      <td key={column}>
                        <input
                          className="input mono" inputMode="decimal" style={{ minWidth: 96 }}
                          aria-label={`${parameter.label} ${dims.length === 0 ? "" : [row, ...combination].join(" ")}`}
                          aria-invalid={invalidKeys.includes(key)}
                          value={draft[key] ?? ""}
                          onChange={(e) => setDraft({ ...draft, [key]: e.target.value })}
                        />
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="sticky-save">
        <button type="button" className="button primary small" disabled={!isDirty || invalidKeys.length > 0 || mutation.isPending} onClick={() => mutation.mutate()}>
          <Check size={14} aria-hidden /> Enregistrer
        </button>
        <button type="button" className="button small ghost" disabled={!isDirty} onClick={() => setDraft(initialDraft)}>Annuler les modifications</button>
        {invalidKeys.length > 0 && <span role="alert" style={{ color: "var(--color-danger)" }}>Valeur non numérique.</span>}
        {mutation.isSuccess && !isDirty && <span className="muted">Enregistré</span>}
      </div>
      <ErrorBanner error={mutation.error} />
    </div>
  );
}

// ------------------------------------------------------------------ panneau principal

export function ParameterValuesPanel(props: { parameter: ParameterDefinition; setsByName: Map<string, SetDefinition> }) {
  const { parameter, setsByName } = props;
  const queryClient = useQueryClient();
  const { data, isLoading, error } = useParameterValues(parameter.name);
  const [isImportOpen, setIsImportOpen] = useState(false);
  const [isTransformOpen, setIsTransformOpen] = useState(false);

  const refresh = () => void queryClient.invalidateQueries({ queryKey: ["parameter-values", parameter.name] });

  if (isLoading) return <LoadingIndicator />;
  if (error || !data) return <ErrorBanner error={error ?? new Error("Valeurs indisponibles")} />;

  const isTimeSeries = findTimeDimensionPosition(parameter.dimension_set_names, setsByName) >= 0;
  const importButtons = (
    <>
      <button type="button" className="button small" onClick={() => setIsImportOpen(true)}><FileUp size={14} aria-hidden /> Importer CSV</button>
      <button type="button" className="button small" onClick={() => setIsTransformOpen(true)}><Wand2 size={14} aria-hidden /> Transformer</button>
    </>
  );

  return (
    <>
      {isTimeSeries ? (
        data.entries.length === 0 ? (
          <div className="empty-state" style={{ padding: 16 }}>
            <p>Aucune valeur saisie pour cette série temporelle.</p>
            <div className="inline-actions">{importButtons}</div>
          </div>
        ) : (
          <ValuesChart title={parameter.label} unit={parameter.unit} dimensionSetNames={parameter.dimension_set_names} entries={data.entries} setsByName={setsByName} toolbarExtras={importButtons} />
        )
      ) : (
        <>
          <EditableGrid parameter={parameter} sets={setsByName} entries={data.entries} onSaved={refresh} />
          {parameter.dimension_set_names.length > 0 && <div className="inline-actions">{importButtons}</div>}
        </>
      )}
      <CsvImportDialog open={isImportOpen} onClose={() => setIsImportOpen(false)} parameter={parameter} onImported={refresh} />
      <TransformDialog open={isTransformOpen} onClose={() => setIsTransformOpen(false)} parameter={parameter} sets={setsByName} entries={data.entries} onDone={refresh} />
    </>
  );
}
