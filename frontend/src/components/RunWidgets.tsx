// Éléments liés aux calculs : badge de statut, sélecteur de calcul, formatage de dates.

import { CheckCircle2, Loader2, XCircle } from "lucide-react";
import type { RunRecord, RunStatus } from "../api/types";

/** Date et heure à la française. */
export function formatDateTime(isoText: string | null): string {
  if (!isoText) return "—";
  return new Intl.DateTimeFormat("fr-FR", { dateStyle: "short", timeStyle: "medium" }).format(new Date(isoText));
}

/** Statut d'un calcul : icône + texte (jamais la couleur seule). */
export function RunStatusBadge({ status }: { status: RunStatus }) {
  if (status === "running") return <span className="badge info"><Loader2 size={12} aria-hidden className="spinner-icon" /> En cours</span>;
  if (status === "succeeded") return <span className="badge success"><CheckCircle2 size={12} aria-hidden /> Terminé</span>;
  return <span className="badge danger"><XCircle size={12} aria-hidden /> Échec</span>;
}

/** Liste déroulante des calculs réussis, du plus récent au plus ancien. */
export function RunSelect(props: { runs: RunRecord[]; selectedRunId: string | undefined; onChange: (runId: string) => void }) {
  const succeededRuns = props.runs.filter((run) => run.status === "succeeded");
  return (
    <div className="field run-select">
      <label htmlFor="run-select">Résultats du calcul</label>
      <select id="run-select" className="select" value={props.selectedRunId ?? ""} disabled={succeededRuns.length === 0} onChange={(e) => props.onChange(e.target.value)}>
        {succeededRuns.length === 0 && <option value="">Aucun calcul terminé</option>}
        {succeededRuns.map((run) => <option key={run.run_id} value={run.run_id}>{run.label} · {formatDateTime(run.created_at)}</option>)}
      </select>
    </div>
  );
}
