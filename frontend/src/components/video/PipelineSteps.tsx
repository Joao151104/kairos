import { Check, Circle, X } from "lucide-react";
import { cn } from "@/lib/utils";
import type { Phase } from "../../lib/pipeline";
import { Spinner } from "../common";

const STEPS = ["Transcrição", "Seleção dos trechos", "Cortes"] as const;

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

export function PipelineSteps({ phase }: { phase: Phase }) {
  const current = activeIndex(phase);
  const running = phase === "processing" || phase === "selecting";
  return (
    <ol className="flex flex-wrap items-center gap-x-6 gap-y-2 border-y py-3 text-sm">
      {STEPS.map((label, i) => {
        const state = i < current ? "done" : i === current ? (phase === "failed" ? "failed" : "active") : "todo";
        return (
          <li
            key={label}
            className={cn("flex items-center gap-2", state === "todo" ? "text-muted-foreground" : "text-foreground")}
          >
            {state === "done" && <Check className="size-4 text-primary" />}
            {state === "failed" && <X className="size-4 text-destructive" />}
            {state === "active" && (running ? <Spinner className="text-primary" /> : <Circle className="size-4 text-primary" />)}
            {state === "todo" && <Circle className="size-4" />}
            {label}
          </li>
        );
      })}
    </ol>
  );
}
