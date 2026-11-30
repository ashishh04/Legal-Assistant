import { useEffect, useState, type ReactNode } from "react";
import { RotateCcw, Trash2 } from "lucide-react";
import { Dialog } from "./Dialog";
import { Field, FormError, TextArea, TextInput } from "./forms";
import { Button, Callout } from "./ui";

/** Confirms a deletion: what goes, why (required, it goes in the audit trail), and for a whole case the case number
 *  typed in. Nothing is erased: the administrator can restore it from Deleted items. */
export function DeleteDialog({ open, onClose, title, subtitle, children, confirmWord, action = "Delete", restorable = true,
  onDelete }: {
  open: boolean; onClose: () => void; title: ReactNode; subtitle?: ReactNode; children?: ReactNode;
  /** typed in to confirm (a case number), for deletions that take a lot with them */
  confirmWord?: string; action?: string; restorable?: boolean;
  onDelete: (reason: string) => Promise<void>;
}) {
  const [reason, setReason] = useState("");
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (open) { setReason(""); setTyped(""); setError(null); }
  }, [open]);

  const confirmed = !confirmWord || typed.trim().toUpperCase() === confirmWord.toUpperCase();
  const ready = reason.trim().length >= 3 && confirmed;
  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      await onDelete(reason.trim());
      onClose();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onClose={onClose} busy={busy} title={title} subtitle={subtitle} tone="critical" icon={<Trash2 size={17} />}
      footer={<>
        <Button variant="ghost" onClick={onClose} disabled={busy}>Cancel</Button>
        <Button variant="danger" icon={Trash2} onClick={submit} disabled={busy || !ready}>{busy ? "Deleting…" : action}</Button>
      </>}>
      <FormError>{error}</FormError>
      {children && <div className="mb-4 text-[13.5px] leading-relaxed text-ink-2">{children}</div>}
      {restorable && (
        <Callout icon={RotateCcw} className="mb-5">
          Nothing is erased. The deletion and its reason go in the audit trail, and the administrator can restore it
          from <span className="font-medium text-ink">Deleted items</span>.
        </Callout>
      )}
      <Field label="Reason for deleting" hint="At least a few words: it is kept with the deletion.">
        <TextArea value={reason} onChange={(e) => setReason(e.target.value)} rows={3} maxLength={2000} data-autofocus
          placeholder="For example: registered twice, or added to the wrong case" />
      </Field>
      {confirmWord && (
        <Field className="mt-4" label={<span>Type <span className="font-semibold text-critical-ink">{confirmWord}</span> to confirm</span>}>
          <TextInput value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" spellCheck={false}
            aria-invalid={typed.length > 0 && !confirmed} />
        </Field>
      )}
    </Dialog>
  );
}
