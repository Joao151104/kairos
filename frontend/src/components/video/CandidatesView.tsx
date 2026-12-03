import { Fragment, useMemo, useState } from "react";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { cn } from "@/lib/utils";
import type { Segment, SegmentStatus } from "../../api/types";
import { formatTime } from "../../lib/format";
import { rejectionLabel, SEGMENT_STATUS_LABEL } from "../../lib/labels";
import { isFinalist } from "../../lib/pipeline";
import { StatusBadge, type StatusTone } from "../common";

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

const STATUS_TONE: Partial<Record<SegmentStatus, StatusTone>> = {
  selected: "success",
  sent_to_claude: "running",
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
      <ToggleGroup
        type="single"
        variant="outline"
        size="sm"
        value={filter}
        onValueChange={(v) => v && setFilter(v as Filter)}
      >
        {FILTERS.map((f) => (
          <ToggleGroupItem key={f.id} value={f.id} className="px-3">
            {f.label} <span className="tabular-nums text-muted-foreground">{sorted.filter(f.match).length}</span>
          </ToggleGroupItem>
        ))}
      </ToggleGroup>

      <div className="rounded-lg border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="w-32 pl-3">Trecho</TableHead>
              <TableHead className="w-44">Status</TableHead>
              <TableHead className="hidden w-16 text-right sm:table-cell">Local</TableHead>
              <TableHead className="hidden w-16 text-right sm:table-cell">Claude</TableHead>
              <TableHead>Detalhe</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((s) => (
              <Fragment key={s.id}>
                <TableRow className="cursor-pointer" onClick={() => setExpanded(expanded === s.id ? null : s.id)}>
                  <TableCell className="pl-3 font-mono text-xs tabular-nums text-muted-foreground">
                    {formatTime(s.start_time)}–{formatTime(s.end_time)}
                  </TableCell>
                  <TableCell>
                    <StatusBadge tone={STATUS_TONE[s.status] ?? "neutral"}>
                      {s.status === "selected" && s.claude_rank ? `#${s.claude_rank} ` : ""}
                      {SEGMENT_STATUS_LABEL[s.status]}
                    </StatusBadge>
                  </TableCell>
                  <TableCell className="hidden text-right tabular-nums text-muted-foreground sm:table-cell">
                    {s.local_score?.toFixed(2) ?? "—"}
                  </TableCell>
                  <TableCell className="hidden text-right tabular-nums text-muted-foreground sm:table-cell">
                    {s.claude_score?.toFixed(1) ?? "—"}
                  </TableCell>
                  <TableCell className="max-w-0">
                    <p className={cn("truncate", s.claude_title ? "" : "text-muted-foreground")}>
                      {s.claude_title ? s.claude_title : s.rejection_reason ? rejectionLabel(s.rejection_reason) : s.text}
                    </p>
                  </TableCell>
                </TableRow>
                {expanded === s.id && (
                  <TableRow className="hover:bg-transparent">
                    <TableCell colSpan={5} className="whitespace-normal pl-3 text-xs leading-relaxed text-muted-foreground">
                      {s.text}
                    </TableCell>
                  </TableRow>
                )}
              </Fragment>
            ))}
          </TableBody>
        </Table>
        {rows.length === 0 && <p className="p-6 text-center text-sm text-muted-foreground">Nenhum trecho aqui.</p>}
      </div>
    </div>
  );
}
