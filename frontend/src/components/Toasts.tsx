import { Check, X } from "lucide-react";
import type { Toast } from "../hooks/useToasts";

// Bottom right, above the tray when it is open (--tray-h is set by the tray).
export function Toasts({ toasts, onDismiss }: { toasts: Toast[]; onDismiss: (id: number) => void }) {
  return (
    <div className="toasts" role="status" aria-live="polite">
      {toasts.map(t => (
        <div className="toast" key={t.id}>
          <Check size={16} aria-hidden="true" className="toast-ok" />
          <span>{t.text}</span>
          <button type="button" className="icon-btn icon-btn-sm" aria-label="Dismiss" onClick={() => onDismiss(t.id)}>
            <X size={14} aria-hidden="true" />
          </button>
        </div>
      ))}
    </div>
  );
}
