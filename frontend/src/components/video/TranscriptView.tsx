import { Search } from "lucide-react";
import { useDeferredValue, useMemo, useState } from "react";
import { useTranscript } from "../../api/hooks";
import type { VideoDetail } from "../../api/types";
import { formatInt, formatTime } from "../../lib/format";
import { paragraphsFromWords } from "../../lib/pipeline";
import { Card } from "../ui";

export function TranscriptView({ video }: { video: VideoDetail }) {
  const transcript = useTranscript(video.id, true);
  const [query, setQuery] = useState("");
  const deferredQuery = useDeferredValue(query.trim().toLowerCase());

  const paragraphs = useMemo(
    () => (transcript.data ? paragraphsFromWords(transcript.data.words) : []),
    [transcript.data],
  );
  const visible = deferredQuery ? paragraphs.filter((p) => p.text.toLowerCase().includes(deferredQuery)) : paragraphs;

  if (transcript.isPending) return <div className="h-80 animate-pulse rounded-2xl bg-white/[.04]" />;
  if (transcript.isError) return <p className="text-sm text-red-300">{transcript.error.message}</p>;

  return (
    <div className="grid gap-6 lg:grid-cols-[16rem_1fr]">
      <aside className="space-y-4 lg:sticky lg:top-24 lg:self-start">
        <label className="flex h-10 items-center gap-2 rounded-xl bg-white/[.04] px-3 ring-1 ring-white/[.08] focus-within:ring-brand/50">
          <Search className="size-4 text-zinc-500" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Buscar na pregação"
            className="w-full bg-transparent text-sm text-white outline-none placeholder:text-zinc-600"
          />
        </label>
        <Card className="space-y-1 p-4 text-xs text-zinc-500">
          <p>
            <span className="text-zinc-300">{formatInt(transcript.data.words.length)}</span> palavras com timestamp
          </p>
          <p>
            Modelo <span className="text-zinc-300">{transcript.data.model_used.split("/").pop()}</span>
          </p>
          <p>
            Idioma <span className="text-zinc-300">{transcript.data.language}</span>
          </p>
          {deferredQuery && (
            <p className="pt-2 text-brand">
              {visible.length} {visible.length === 1 ? "parágrafo encontrado" : "parágrafos encontrados"}
            </p>
          )}
        </Card>
      </aside>

      <div className="space-y-5">
        {visible.map((p) => (
          <div key={p.start} className="grid grid-cols-[3.5rem_1fr] gap-4">
            <span className="pt-0.5 font-mono text-xs tabular-nums text-zinc-600">{formatTime(p.start)}</span>
            <p className="leading-relaxed text-zinc-300">
              <Highlight text={p.text} query={deferredQuery} />
            </p>
          </div>
        ))}
        {visible.length === 0 && <p className="text-sm text-zinc-500">Nada encontrado.</p>}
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
          <mark key={i} className="rounded bg-brand/25 px-0.5 text-white">
            {part.match}
          </mark>
        ),
      )}
    </>
  );
}
