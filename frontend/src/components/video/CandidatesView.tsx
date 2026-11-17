import { useMemo, useState } from "react";
import type { Segment, SegmentStatus } from "../../api/types";
import { formatTime } from "../../lib/format";
import { rejectionLabel, SEGMENT_STATUS_LABEL } from "../../lib/labels";
import { isFinalist } from "../../lib/pipeline";
import { Badge, cx } from "../ui";

type Filter = "all" | "selected" | "finalists" | "out";

const FILTERS: { id: Filter; label: string; match: (s: Segment) => boolean }[] = [
  { id: "all", label: "Todos", match: () => true },
  { id: "selected", label: "Escolhidos", match: (s) => s.status === "selected" },
  { id: "finalists", label: "Finalistas", match: isFinalist },
  {
    id: "out",
    label: "Descartados",
    match: (s) => !isFinalist(s) && ["filtered_out", "discarded", "scoring_failed"].includes(s.status),
  },
];

const STATUS_TONE: Partial<Record<SegmentStatus, "brand" | "info" | "danger" | "neutral">> = {
  selected: "brand",
  sent_to_claude: "info",
  scoring_failed: "danger",
};

export function CandidatesView({ segments }: { segments: Segment[] }) {
  const [filter, setFilter] = useState<Filter>("all");
  const [expanded, setExpanded] = useState<string | null>(null);

  const sorted = useMemo(() => [...segments].sort((a, b) => a.start_time - b.start_time), [segments]);
  const active = FILTERS.find((f) => f.id === filter)!;
  const rows = sorted.filter(active.match);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2">
        {FILTERS.map((f) => (
          <button
            key={f.id}
            type="button"
            onClick={() => setFilter(f.id)}
            className={cx(
              "rounded-full px-3 py-1 text-sm ring-1 transition",
              f.id === filter ? "bg-white text-zinc-900 ring-white" : "text-zinc-400 ring-white/10 hover:text-white",
            )}
          >
            {f.label} <span className="tabular-nums opacity-60">{sorted.filter(f.match).length}</span>
          </button>
        ))}
      </div>

      <div className="overflow-hidden rounded-2xl ring-1 ring-white/[.07]">
        <table className="w-full text-left text-sm">
          <thead className="bg-white/[.03] text-xs uppercase tracking-wider text-zinc-500">
            <tr>
              <th className="px-4 py-3 font-medium">Trecho</th>
              <th className="px-4 py-3 font-medium">Status</th>
              <th className="hidden px-4 py-3 text-right font-medium sm:table-cell">Local</th>
              <th className="hidden px-4 py-3 text-right font-medium sm:table-cell">Claude</th>
              <th className="px-4 py-3 font-medium">Detalhe</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-white/[.05]">
            {rows.map((s) => (
              <tr
                key={s.id}
                onClick={() => setExpanded(expanded === s.id ? null : s.id)}
                className="cursor-pointer align-top transition hover:bg-white/[.02]"
              >
                <td className="whitespace-nowrap px-4 py-3 font-mono text-xs tabular-nums text-zinc-400">
                  {formatTime(s.start_time)}–{formatTime(s.end_time)}
                </td>
                <td className="px-4 py-3">
                  <Badge tone={STATUS_TONE[s.status] ?? "neutral"}>
                    {s.status === "selected" && s.claude_rank ? `#${s.claude_rank} ` : ""}
                    {SEGMENT_STATUS_LABEL[s.status]}
                  </Badge>
                </td>
                <td className="hidden px-4 py-3 text-right tabular-nums text-zinc-400 sm:table-cell">
                  {s.local_score?.toFixed(2) ?? "—"}
                </td>
                <td className="hidden px-4 py-3 text-right tabular-nums text-zinc-400 sm:table-cell">
                  {s.claude_score?.toFixed(1) ?? "—"}
                </td>
                <td className="px-4 py-3 text-zinc-400">
                  <p className={cx(expanded !== s.id && "line-clamp-1")}>
                    {s.claude_title
                      ? s.claude_title
                      : s.rejection_reason
                        ? rejectionLabel(s.rejection_reason)
                        : s.text}
                  </p>
                  {expanded === s.id && <p className="mt-2 text-xs leading-relaxed text-zinc-500">{s.text}</p>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {rows.length === 0 && <p className="p-6 text-center text-sm text-zinc-500">Nenhum trecho aqui.</p>}
      </div>
    </div>
  );
}
