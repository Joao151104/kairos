import { CircleCheck, TriangleAlert, X } from "lucide-react";
import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import { cx } from "./ui";

interface Toast {
  id: number;
  tone: "error" | "success";
  message: string;
}

interface ToastApi {
  error: (message: string) => void;
  success: (message: string) => void;
}

const ToastContext = createContext<ToastApi | null>(null);

export function useToast(): ToastApi {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error("useToast fora do <Toaster>");
  return ctx;
}

let nextId = 1;

export function Toaster({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);

  const dismiss = useCallback((id: number) => setToasts((all) => all.filter((t) => t.id !== id)), []);
  const push = useCallback(
    (tone: Toast["tone"], message: string) => {
      const id = nextId++;
      setToasts((all) => [...all, { id, tone, message }]);
      setTimeout(() => dismiss(id), tone === "error" ? 7000 : 4000);
    },
    [dismiss],
  );
  const toastApi = useMemo<ToastApi>(
    () => ({ error: (m) => push("error", m), success: (m) => push("success", m) }),
    [push],
  );

  return (
    <ToastContext.Provider value={toastApi}>
      {children}
      <div className="pointer-events-none fixed bottom-4 right-4 z-50 flex w-full max-w-sm flex-col gap-2">
        {toasts.map((t) => (
          <div
            key={t.id}
            role="status"
            className={cx(
              "pointer-events-auto flex items-start gap-3 rounded-xl bg-zinc-900 p-3.5 text-sm shadow-2xl ring-1 animate-in",
              t.tone === "error" ? "ring-red-400/30" : "ring-emerald-400/30",
            )}
          >
            {t.tone === "error" ? (
              <TriangleAlert className="mt-0.5 size-4 shrink-0 text-red-400" />
            ) : (
              <CircleCheck className="mt-0.5 size-4 shrink-0 text-emerald-400" />
            )}
            <p className="flex-1 text-zinc-200">{t.message}</p>
            <button type="button" onClick={() => dismiss(t.id)} className="text-zinc-500 hover:text-zinc-300">
              <X className="size-4" />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}
