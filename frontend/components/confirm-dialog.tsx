"use client";

import { useEffect, useRef } from "react";

type ConfirmDialogProps = {
  title: string;
  description: string;
  confirmLabel: string;
  busyLabel: string;
  busy: boolean;
  onCancel: () => void;
  onConfirm: () => void;
};

export function ConfirmDialog({ title, description, confirmLabel, busyLabel, busy, onCancel, onConfirm }: ConfirmDialogProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const cancelRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    const activeElement = document.activeElement as HTMLElement | null;
    const menuSummary = activeElement?.closest("details")?.querySelector("summary") as HTMLElement | null;
    const returnFocusTarget = menuSummary ?? activeElement;
    dialog.showModal();
    cancelRef.current?.focus();
    return () => {
      if (dialog.open) dialog.close();
      window.requestAnimationFrame(() => {
        const fallback = document.querySelector<HTMLElement>("[data-dialog-focus-fallback]");
        const target = returnFocusTarget?.isConnected ? returnFocusTarget : fallback;
        target?.focus();
      });
    };
  }, []);

  return <dialog
    className="confirm-dialog"
    ref={dialogRef}
    aria-labelledby="confirm-dialog-title"
    aria-describedby="confirm-dialog-description"
    onCancel={(event) => { event.preventDefault(); if (!busy) onCancel(); }}
    onClick={(event) => { if (event.target === dialogRef.current && !busy) onCancel(); }}
  >
    <div className="confirm-dialog-card">
      <span className="confirm-dialog-mark" aria-hidden="true">!</span>
      <h2 id="confirm-dialog-title">{title}</h2>
      <p id="confirm-dialog-description">{description}</p>
      <div className="confirm-dialog-actions">
        <button className="button button-secondary button-compact" ref={cancelRef} type="button" onClick={onCancel} disabled={busy}>Cancel</button>
        <button className="button button-danger-quiet button-compact" type="button" onClick={onConfirm} disabled={busy}>{busy ? busyLabel : confirmLabel}</button>
      </div>
    </div>
  </dialog>;
}