import type { Tone } from "../designState";
import { Spinner } from "./Spinner";

// A status chip: the only fully rounded element. `busy` shows a spinner in front of the label.
export function Chip({ tone, label, busy = false, title }: { tone: Tone; label: string; busy?: boolean; title?: string }) {
  return (
    <span className={`chip ${tone}`} title={title}>
      {busy && <Spinner />}
      {label}
    </span>
  );
}
