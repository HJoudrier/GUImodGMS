// Petits composants d'interface réutilisables : boîte de dialogue, bannières, états vides, confirmation.

import { useEffect, useId, useRef, type ReactNode } from "react";
import { AlertTriangle, Info, X } from "lucide-react";

/** Boîte de dialogue modale basée sur <dialog> (piège à focus et touche Échap gérés par le navigateur). */
export function Dialog(props: {
  open: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
  wide?: boolean;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (props.open && !dialog.open) dialog.showModal();
    if (!props.open && dialog.open) dialog.close();
  }, [props.open]);

  return (
    <dialog
      ref={dialogRef}
      className="dialog"
      aria-labelledby={titleId}
      style={props.wide ? { width: "min(920px, calc(100vw - 32px))" } : undefined}
      onCancel={(event) => {
        event.preventDefault();
        props.onClose();
      }}
    >
      {props.open && (
        <>
          <div className="dialog-header">
            <h2 id={titleId}>{props.title}</h2>
            <button type="button" className="icon-button" onClick={props.onClose} aria-label="Fermer">
              <X size={18} aria-hidden />
            </button>
          </div>
          <div className="dialog-body">{props.children}</div>
          {props.footer && <div className="dialog-footer">{props.footer}</div>}
        </>
      )}
    </dialog>
  );
}

/** Bannière d'erreur (annoncée aux lecteurs d'écran). */
export function ErrorBanner({ error }: { error: unknown }) {
  if (!error) return null;
  const message = error instanceof Error ? error.message : String(error);
  return (
    <div className="banner danger" role="alert">
      <AlertTriangle size={18} aria-hidden />
      <span>{message}</span>
    </div>
  );
}

/** Bannière d'information. */
export function InfoBanner({ children, tone = "info" }: { children: ReactNode; tone?: "info" | "warning" }) {
  return (
    <div className={`banner ${tone}`}>
      {tone === "info" ? <Info size={18} aria-hidden /> : <AlertTriangle size={18} aria-hidden />}
      <div>{children}</div>
    </div>
  );
}

/** Zone vide avec message et action éventuelle. */
export function EmptyState(props: { title: string; description?: string; action?: ReactNode }) {
  return (
    <div className="empty-state">
      <h3>{props.title}</h3>
      {props.description && <p>{props.description}</p>}
      {props.action}
    </div>
  );
}

/** Indicateur de chargement avec libellé pour lecteurs d'écran. */
export function LoadingIndicator({ label = "Chargement…" }: { label?: string }) {
  return (
    <div className="inline-actions" role="status">
      <span className="spinner" aria-hidden />
      <span className="muted">{label}</span>
    </div>
  );
}

/** Demande de confirmation avant une action destructive. */
export function ConfirmDialog(props: {
  open: boolean;
  title: string;
  message: ReactNode;
  confirmLabel: string;
  isBusy?: boolean;
  error?: unknown;
  onConfirm: () => void;
  onClose: () => void;
}) {
  return (
    <Dialog
      open={props.open}
      title={props.title}
      onClose={props.onClose}
      footer={
        <>
          <button type="button" className="button" onClick={props.onClose}>Annuler</button>
          <button type="button" className="button danger" onClick={props.onConfirm} disabled={props.isBusy}>
            {props.confirmLabel}
          </button>
        </>
      }
    >
      <div>{props.message}</div>
      <ErrorBanner error={props.error} />
    </Dialog>
  );
}

/** Badge décrivant les dimensions d'un paramètre : « scalaire » ou « b × t ». */
export function DimensionBadge({ dimensionSetNames }: { dimensionSetNames: string[] }) {
  return (
    <span className="badge mono" title="Ensembles sur lesquels le paramètre est défini">
      {dimensionSetNames.length === 0 ? "scalaire" : dimensionSetNames.join(" × ")}
    </span>
  );
}
