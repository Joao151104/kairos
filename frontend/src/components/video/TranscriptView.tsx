import { Search } from "lucide-react";
import { useDeferredValue, useMemo, useState } from "react";
import { useTranscript } from "../../api/hooks";
import type { VideoDetail } from "../../api/types";
import { formatInt, formatTime } from "../../lib/format";
import { paragraphsFromWords } from "../../lib/pipeline";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";

export function TranscriptView({ video }: { video: VideoDetail }) {
  const transcript = useTranscript(video.id, true);
  const [query, setQuery] = useState("");
  const deferredQuery = useDeferredValue(query.trim().toLowerCase());

  const paragraphs = useMemo(
    () => (transcript.data ? paragraphsFromWords(transcript.data.words) : []),
    [transcript.data],
  );
  const visible = deferredQuery ? paragraphs.filter((p) => p.text.toLowerCase().includes(deferredQuery)) : paragraphs;

  if (transcript.isPending) return <Skeleton className="h-80 w-full" />;
  if (transcript.isError) return <p className="text-sm text-destructive">{transcript.error.message}</p>;

  return (
    <div className="grid gap-6 lg:grid-cols-[15rem_1fr]">
      <aside className="space-y-3 lg:sticky lg:top-20 lg:self-start">
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Buscar na pregação"
            className="pl-8"
          />
        </div>
        <Card size="sm" className="gap-1 px-3 text-xs text-muted-foreground">
          <p>
            <span className="text-foreground">{formatInt(transcript.data.words.length)}</span> palavras
          </p>
          <p>
            Modelo <span className="text-foreground">{transcript.data.model_used.split("/").pop()}</span>
          </p>
          <p>
            Idioma <span className="text-foreground">{transcript.data.language}</span>
          </p>
          {deferredQuery && (
            <p className="pt-1 text-primary">
              {visible.length} {visible.length === 1 ? "parágrafo encontrado" : "parágrafos encontrados"}
            </p>
          )}
        </Card>
      </aside>

      <div className="space-y-4">
        {visible.map((p) => (
          <div key={p.start} className="grid grid-cols-[3rem_1fr] gap-4">
            <span className="pt-0.5 font-mono text-xs tabular-nums text-muted-foreground">{formatTime(p.start)}</span>
            <p className="text-sm leading-relaxed">
              <Highlight text={p.text} query={deferredQuery} />
            </p>
          </div>
        ))}
        {visible.length === 0 && <p className="text-sm text-muted-foreground">Nada encontrado.</p>}
      </div>
    </div>
  );
}

function Highlight({ text, query }: { text: string; query: string }) {
  if (!query) return <>{text}</>;
  const parts: (string | { match: string })[] = [];
  const lower = text.toLowerCase();
  let from = 0;
  for (let i = lower.indexOf(query); i !== -1; i = lower.indexOf(query, i + query.length)) {
    parts.push(text.slice(from, i), { match: text.slice(i, i + query.length) });
    from = i + query.length;
  }
  parts.push(text.slice(from));
  return (
    <>
      {parts.map((part, i) =>
        typeof part === "string" ? (
          part
        ) : (
          <mark key={i} className="rounded-sm bg-primary/30 px-0.5 text-foreground">
            {part.match}
          </mark>
        ),
      )}
    </>
  );
}
