// Visualisation complète d'un jeu de valeurs indexées : graphique adapté + statistiques + tableau de données accessible.

import { useMemo, useRef, useState } from "react";
import { Table2, ZoomIn, ZoomOut, Maximize2 } from "lucide-react";
import type { SetDefinition, ValueEntry } from "../api/types";
import { buildChartModel, computeStatistics, formatNumber } from "../lib/chartModel";
import { SeriesChart, type SeriesChartHandle } from "./SeriesChart";

const PAGE_SIZE = 50;

/** Tableau de lignes/colonnes numériques paginé (alternative textuelle au graphique). */
function PagedTable(props: { rowHeader: string; rowLabels: string[]; columnLabels: string[]; cells: (number | null)[][] }) {
  const [page, setPage] = useState(0);
  const pageCount = Math.max(1, Math.ceil(props.rowLabels.length / PAGE_SIZE));
  const firstRow = page * PAGE_SIZE;
  return (
    <>
      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th scope="col">{props.rowHeader}</th>
              {props.columnLabels.map((label) => <th key={label} scope="col" className="number">{label}</th>)}
            </tr>
          </thead>
          <tbody>
            {props.rowLabels.slice(firstRow, firstRow + PAGE_SIZE).map((rowLabel, offset) => (
              <tr key={rowLabel}>
                <th scope="row" className="mono">{rowLabel}</th>
                {props.cells[firstRow + offset].map((value, column) => (
                  <td key={column} className="number">{formatNumber(value)}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {pageCount > 1 && (
        <div className="pagination">
          <span>Lignes {firstRow + 1}–{Math.min(firstRow + PAGE_SIZE, props.rowLabels.length)} sur {props.rowLabels.length}</span>
          <button type="button" className="button small" disabled={page === 0} onClick={() => setPage(page - 1)}>Précédent</button>
          <button type="button" className="button small" disabled={page >= pageCount - 1} onClick={() => setPage(page + 1)}>Suivant</button>
        </div>
      )}
    </>
  );
}

export function ValuesChart(props: {
  title: string;
  unit: string;
  dimensionSetNames: string[];
  entries: ValueEntry[];
  setsByName: Map<string, SetDefinition>;
  /** Contenu supplémentaire affiché dans la barre d'outils (ex. boutons d'import). */
  toolbarExtras?: React.ReactNode;
  /** Masque le bouton « Afficher le tableau » quand une grille éditable est déjà affichée à côté. */
  hideTableToggle?: boolean;
}) {
  const model = useMemo(
    () => buildChartModel(props.dimensionSetNames, props.entries, props.setsByName),
    [props.dimensionSetNames, props.entries, props.setsByName],
  );
  const chartHandle = useRef<SeriesChartHandle>(null);
  const [isStacked, setIsStacked] = useState(false);
  const [isTableVisible, setIsTableVisible] = useState(false);

  if (model.kind === "scalar") return null;

  const allValues = model.kind === "line" ? model.series.flatMap((s) => s.values) : model.kind === "bar" ? model.values : [];
  const statistics = computeStatistics(allValues);
  const isChartKind = model.kind === "line" || model.kind === "bar";

  const tableProps =
    model.kind === "line"
      ? { rowHeader: props.dimensionSetNames.find((n) => props.setsByName.get(n)?.is_time_axis) ?? "t", rowLabels: model.xLabels, columnLabels: model.series.map((s) => s.name), cells: model.xLabels.map((_, row) => model.series.map((s) => s.values[row])) }
      : model.kind === "bar"
        ? { rowHeader: props.dimensionSetNames[0], rowLabels: model.categories, columnLabels: ["valeur"], cells: model.values.map((v) => [v]) }
        : { rowHeader: props.dimensionSetNames[0], rowLabels: model.rowLabels, columnLabels: model.columnLabels, cells: model.cells };

  return (
    <div className="card" style={{ background: "transparent", padding: 0, border: "none" }}>
      {isChartKind && (
        <div className="chart-toolbar">
          {model.kind === "line" && (
            <>
              <button type="button" className="icon-button small" onClick={() => chartHandle.current?.zoomIn()} aria-label="Zoom avant"><ZoomIn size={16} aria-hidden /></button>
              <button type="button" className="icon-button small" onClick={() => chartHandle.current?.zoomOut()} aria-label="Zoom arrière"><ZoomOut size={16} aria-hidden /></button>
              <button type="button" className="icon-button small" onClick={() => chartHandle.current?.resetZoom()} aria-label="Réinitialiser le zoom"><Maximize2 size={16} aria-hidden /></button>
              {model.series.length > 1 && (
                <label className="checkbox-row" style={{ minHeight: 32 }}>
                  <input type="checkbox" checked={isStacked} onChange={(e) => setIsStacked(e.target.checked)} />
                  Empiler
                </label>
              )}
            </>
          )}
          <span className="spacer" />
          {props.toolbarExtras}
        </div>
      )}
      {isChartKind && (
        <SeriesChart
          ref={chartHandle}
          model={model}
          unit={props.unit}
          stacked={isStacked}
          height={model.kind === "bar" ? 200 : 300}
          ariaLabel={`${props.title} : ${statistics ? `de ${formatNumber(statistics.minimum)} à ${formatNumber(statistics.maximum)} ${props.unit}, moyenne ${formatNumber(statistics.mean)}` : "aucune valeur"}`}
        />
      )}
      {statistics && isChartKind && (
        <div className="mini-stats">
          <span>min <b>{formatNumber(statistics.minimum)}</b></span>
          <span>max <b>{formatNumber(statistics.maximum)}</b></span>
          <span>moyenne <b>{formatNumber(statistics.mean)}</b></span>
          <span>somme <b>{formatNumber(statistics.sum)}</b></span>
          <span>{statistics.count} valeurs</span>
        </div>
      )}
      <div className="inline-actions">
        {isChartKind && !props.hideTableToggle && (
          <button type="button" className="button small ghost" onClick={() => setIsTableVisible(!isTableVisible)} aria-expanded={isTableVisible}>
            <Table2 size={14} aria-hidden /> {isTableVisible ? "Masquer le tableau" : "Afficher le tableau"}
          </button>
        )}
      </div>
      {(isTableVisible || !isChartKind) && <PagedTable {...tableProps} />}
    </div>
  );
}
