import { describe, expect, it } from "vitest";
import type { Job, Segment } from "../api/types";
import { derivePhase, ingestProgress, liveStageStates, paragraphsFromWords, RENDER_VARIANTS, renderJobFor } from "./pipeline";

function seg(overrides: Partial<Segment> = {}): Segment {
  return {
    id: "s1",
    video_id: "v1",
    start_time: 10,
    end_time: 70,
    text: "",
    local_score: null,
    local_score_breakdown: null,
    rejection_reason: null,
    claude_rank: null,
    claude_score: null,
    claude_reason: null,
    claude_title: null,
    status: "pending_scoring",
    created_at: "2026-01-01T00:00:00",
    ...overrides,
  };
}

function job(overrides: Partial<Job> = {}): Job {
  return {
    id: "j1",
    type: "render_clip",
    status: "succeeded",
    video_id: "v1",
    segment_id: "s1",
    params: { layout: "vertical", subtitles: "burned", start_time: 10, end_time: 70 },
    progress: 1,
    attempts: 1,
    error: null,
    result: null,
    created_at: "2026-01-01T00:00:01",
    started_at: null,
    finished_at: null,
    download_url: "/jobs/j1/download",
    ...overrides,
  };
}

describe("derivePhase", () => {
  it("transcrição em andamento", () => {
    expect(derivePhase({ status: "transcribing" }, [])).toBe("processing");
  });

  it("transcrito sem candidatos", () => {
    expect(derivePhase({ status: "transcribed" }, [])).toBe("ready");
  });

  it("job de seleção ativo tem prioridade", () => {
    expect(derivePhase({ status: "transcribed" }, [seg()], job({ type: "score", status: "running" }))).toBe("selecting");
  });

  it("candidatos todos pendentes e sem job ativo", () => {
    expect(derivePhase({ status: "transcribed" }, [seg()], job({ type: "score", status: "failed" }))).toBe("pending");
  });

  it("nada pendente = concluído", () => {
    expect(derivePhase({ status: "transcribed" }, [seg({ status: "selected" }), seg({ status: "filtered_out" })])).toBe(
      "done",
    );
  });
});

describe("liveStageStates", () => {
  it("começa pela primeira etapa", () => {
    expect(liveStageStates([seg()])).toEqual(["running", "pending", "pending", "pending"]);
  });

  it("finalistas marcados = esperando o Claude", () => {
    const segments = [seg({ status: "filtered_out" }), seg({ status: "sent_to_claude", local_score: 0.7 })];
    expect(liveStageStates(segments)).toEqual(["done", "done", "done", "running"]);
  });
});

describe("renderJobFor", () => {
  const reels = RENDER_VARIANTS[0];

  it("pega o render mais recente da variante", () => {
    const older = job({ id: "a", created_at: "2026-01-01T00:00:01" });
    const newer = job({ id: "b", created_at: "2026-01-01T00:00:02" });
    expect(renderJobFor([older, newer], seg(), reels)?.id).toBe("b");
  });

  it("ignora render de um recorte antigo", () => {
    expect(renderJobFor([job()], seg({ end_time: 75 }), reels)).toBeUndefined();
  });

  it("ignora outra variante", () => {
    expect(renderJobFor([job({ params: { layout: "original", subtitles: "burned", start_time: 10, end_time: 70 } })], seg(), reels)).toBeUndefined();
  });
});

describe("ingestProgress", () => {
  it("transcrição ocupa a maior parte da barra", () => {
    expect(ingestProgress({ status: "transcribing", transcription_progress: 0.5 })).toBeCloseTo(0.55);
  });
});

describe("paragraphsFromWords", () => {
  it("quebra a cada N frases e guarda o início", () => {
    const words = [
      { word: "Olá.", start: 0 },
      { word: "Tudo", start: 1 },
      { word: "bem?", start: 2 },
      { word: "Sim.", start: 3 },
    ];
    expect(paragraphsFromWords(words, 2)).toEqual([
      { start: 0, text: "Olá. Tudo bem?" },
      { start: 3, text: "Sim." },
    ]);
  });
});
