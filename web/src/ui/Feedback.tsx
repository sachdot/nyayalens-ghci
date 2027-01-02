import { useEffect, useState, type ReactNode } from "react";
import { Dialog } from "./shared";

const EVENT = "nyayalens:toast";
export const toast = (message: string) =>
  window.dispatchEvent(new CustomEvent(EVENT, { detail: message }));

export function Toaster() {
  const [items, set] = useState<{ id: number; message: string }[]>([]);
  useEffect(() => {
    let next = 0;
    const timers: number[] = [];
    function add(e: Event) {
      const item = { id: next++, message: (e as CustomEvent<string>).detail };
      set((old) => [...old.slice(-2), item]);
      timers.push(
        window.setTimeout(
          () => set((old) => old.filter((i) => i.id !== item.id)),
          3200,
        ),
      );
    }
    window.addEventListener(EVENT, add);
    return () => {
      window.removeEventListener(EVENT, add);
      timers.forEach(clearTimeout);
    };
  }, []);
  return (
    <div className="toasts">
      {items.map((i) => (
        <div key={i.id} className="toast" role="status">
          {i.message}
        </div>
      ))}
    </div>
  );
}

/** A button that asks before doing something that cannot be undone. */
export function ConfirmButton({
  children,
  question,
  confirm,
  onConfirm,
  disabled,
}: {
  children: ReactNode;
  question: string;
  confirm: string;
  onConfirm: () => void;
  disabled?: boolean;
}) {
  const [open, set] = useState(false);
  return (
    <>
      <button disabled={disabled} onClick={() => set(true)}>
        {children}
      </button>
      {open && (
        <Dialog title="Please confirm" close={() => set(false)}>
          <p>{question}</p>
          <div className="line">
            <button onClick={() => set(false)}>Keep running</button>
            <button
              className="primary"
              onClick={() => {
                set(false);
                onConfirm();
              }}
            >
              {confirm}
            </button>
          </div>
        </Dialog>
      )}
    </>
  );
}
