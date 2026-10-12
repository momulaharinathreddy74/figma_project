import { useCallback, useEffect, useRef, useState } from "react";

export interface Toast {
  id: number;
  text: string;
}

const LIFETIME_MS = 4500;

// Transient results ("Generated Healthcare Dashboard"): they say what just happened and go away by themselves.
// Anything that needs action stays inline where it happened.
export function useToasts() {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const next = useRef(1);
  const timers = useRef(new Map<number, ReturnType<typeof setTimeout>>());

  const dismiss = useCallback((id: number) => {
    clearTimeout(timers.current.get(id));
    timers.current.delete(id);
    setToasts(t => t.filter(x => x.id !== id));
  }, []);

  const push = useCallback((text: string) => {
    const id = next.current++;
    setToasts(t => [...t.slice(-3), { id, text }]); // at most four at once
    timers.current.set(id, setTimeout(() => dismiss(id), LIFETIME_MS));
  }, [dismiss]);

  useEffect(() => () => timers.current.forEach(clearTimeout), []);
  return { toasts, push, dismiss };
}
