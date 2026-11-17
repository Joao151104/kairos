import { Check } from "lucide-react";
import type { VideoDetail } from "../../api/types";
import type { Phase } from "../../lib/pipeline";
import { cx } from "../ui";

const STEPS = ["Transcrição", "Seleção dos melhores trechos", "Cortes prontos"] as const;

function activeIndex(phase: Phase): number {
  switch (phase) {
    case "processing":
    case "failed":
      return 0;
    case "ready":
    case "pending":
    case "selecting":
      return 1;
    case "done":
      return 3;
  }
}

export function PipelineSteps({ phase }: { video: VideoDetail; phase: Phase }) {
  const current = activeIndex(phase);
  return (
    <ol className="grid grid-cols-3 gap-2">
      {STEPS.map((label, i) => {
        const state = i < current ? "done" : i === current ? (phase === "failed" ? "failed" : "active") : "todo";
        return (
          <li key={label} className="space-y-2">
            <div
              className={cx(
                "h-1 rounded-full",
                state === "done" && "bg-brand",
                state === "active" && "bg-gradient-to-r from-brand to-white/10",
                state === "failed" && "bg-red-400",
                state === "todo" && "bg-white/[.08]",
              )}
            />
            <div className="flex items-center gap-2 text-xs sm:text-sm">
              <span
                className={cx(
                  "grid size-5 shrink-0 place-items-center rounded-full text-[11px] font-semibold",
                  state === "done" && "bg-brand text-brand-ink",
                  state === "active" && "bg-white text-zinc-900",
                  state === "failed" && "bg-red-400 text-zinc-900",
                  state === "todo" && "bg-white/[.08] text-zinc-500",
                )}
              >
                {state === "done" ? <Check className="size-3" strokeWidth={3} /> : i + 1}
              </span>
              <span className={cx("truncate", state === "todo" ? "text-zinc-600" : "text-zinc-300")}>{label}</span>
            </div>
          </li>
        );
      })}
    </ol>
  );
}
